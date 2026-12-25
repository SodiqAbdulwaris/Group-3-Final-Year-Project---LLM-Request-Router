"""Isolated BYOK registries and generated gateway credentials."""
import hashlib
import json
import re
import secrets
from collections import OrderedDict
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
from pydantic import Field, field_validator

from app.calibration import WorkspaceCalibration
from app.config import MAX_BUDGET, Deployment, Identifier, Task
from app.contracts import Contract
from app.execution.service import RouteError, Router
from app.storage.ledger import PostgresLedger

Provider = Literal["openai", "deepseek", "zai", "gemini", "anthropic", "alibaba"]
ENDPOINTS = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "zai": "https://api.z.ai/api/paas/v4",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "anthropic": "https://api.anthropic.com/v1",
    "alibaba": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
}
MAX_PROVIDERS = 32
MAX_KEYS = 32


class WorkspaceCreate(Contract):
    name: str = Field(min_length=1, max_length=80)
    budget_usd_micros: int = Field(ge=0, le=MAX_BUDGET, strict=True)


class GatewayKeyCreate(Contract):
    label: str = Field(min_length=1, max_length=80)


class ProviderConnection(Contract):
    provider: Provider
    model: str = Field(min_length=1, max_length=200)
    api_key: str = Field(min_length=1, max_length=4096)
    context_tokens: int = Field(ge=128, le=2_000_000)
    max_output_tokens: int = Field(default=4096, ge=1, le=131072)
    input_micros_per_token: Decimal = Field(ge=0, le=100_000, decimal_places=6)
    output_micros_per_token: Decimal = Field(ge=0, le=100_000, decimal_places=6)
    latency_ms: int = Field(ge=1, le=120_000)
    quality: float | None = Field(default=None, ge=0, le=1)
    json_mode: bool = False
    task_quality: dict[Task, float] = Field(default_factory=dict)

    @field_validator("task_quality")
    @classmethod
    def valid_suitability(cls, values):
        if any(not 0 <= score <= 1 for score in values.values()):
            raise ValueError("task scores must be between zero and one")
        return values

    @field_validator("api_key")
    @classmethod
    def valid_header_value(cls, value):
        if any(not 33 <= ord(character) <= 126 for character in value):
            raise ValueError("provider keys must contain visible ASCII")
        return value

    def deployment(self, deployment_id: Identifier, endpoint: str) -> Deployment:
        if self.json_mode and self.provider == "anthropic":
            raise RouteError(422, "unsupported_provider_capability")
        if self.max_output_tokens >= self.context_tokens:
            raise RouteError(422, "invalid_request")
        scores = {"general": self.quality} if self.quality is not None else {}
        scores.update(self.task_quality)
        return Deployment(
            id=deployment_id, model=self.model, kind="hosted",
            protocol="anthropic" if self.provider == "anthropic" else "openai",
            base_url=endpoint, api_key_env="WORKSPACE", context_tokens=self.context_tokens,
            max_output_tokens=self.max_output_tokens, input_micros_per_token=self.input_micros_per_token,
            output_micros_per_token=self.output_micros_per_token, latency_ms=self.latency_ms,
            output_limit_field="max_completion_tokens" if self.provider == "openai" else "max_tokens",
            quality=scores,
            json_mode=self.json_mode,
        )


def digest_for(auth: str, prefix: str) -> bytes:
    if not re.fullmatch(rf"Bearer {prefix}[A-Za-z0-9_-]{{43}}", auth):
        raise RouteError(401, "unauthorized")
    return hashlib.sha256(auth[7:].encode("ascii")).digest()


def credential_scope(workspace_id: UUID, deployment_id: str) -> bytes:
    return workspace_id.bytes + deployment_id.encode("ascii") + b"\x00"


def issue(prefix: str) -> tuple[str, bytes]:
    raw = prefix + secrets.token_urlsafe(32)
    return raw, hashlib.sha256(raw.encode("ascii")).digest()


class Workspaces:
    def __init__(self, router: Router, cipher: Fernet, endpoints=None):
        self.base = router
        self.pool = router.ledger.pool
        self.cipher = cipher
        self.endpoints = ENDPOINTS if endpoints is None else endpoints
        self.cache: OrderedDict[UUID, tuple[int, Router]] = OrderedDict()
        self.calibration = WorkspaceCalibration(self)

    async def create(self, body: WorkspaceCreate) -> dict:
        if body.budget_usd_micros > self.base.settings.budget_usd_micros:
            raise RouteError(422, "workspace_budget_exceeds_global_limit")
        workspace_id = uuid4()
        key, digest = issue("g3m_")
        await self.pool.execute(
            "INSERT INTO router_workspace (id,name,management_digest,limit_micros) VALUES ($1,$2,$3,$4)",
            workspace_id, body.name, digest, body.budget_usd_micros,
        )
        return {"id": str(workspace_id), "name": body.name, "management_key": key}

    async def list(self, limit: int, offset: int) -> list[dict]:
        rows = await self.pool.fetch(
            """SELECT id::text, name, limit_micros AS limit_usd_micros, spent_micros AS spent_usd_micros,
                      reserved_micros AS reserved_usd_micros, frozen
               FROM router_workspace ORDER BY id LIMIT $1 OFFSET $2""", limit, offset,
        )
        return [dict(row) for row in rows]

    async def rotate_management_key(self, workspace_id: UUID) -> dict:
        key, digest = issue("g3m_")
        if await self.pool.execute("UPDATE router_workspace SET management_digest=$2 WHERE id=$1",
                                   workspace_id, digest) == "UPDATE 0":
            raise RouteError(404, "workspace_item_not_found")
        return {"id": str(workspace_id), "management_key": key}

    async def manager(self, auth: str) -> UUID:
        workspace_id = await self.pool.fetchval(
            "SELECT id FROM router_workspace WHERE management_digest=$1", digest_for(auth, "g3m_"),
        )
        if workspace_id is None:
            raise RouteError(401, "unauthorized")
        return workspace_id

    async def authenticate(self, auth: str) -> tuple[UUID, int]:
        row = await self.pool.fetchrow(
            """SELECT w.id, w.revision FROM router_workspace_key k
            JOIN router_workspace w ON w.id=k.workspace_id WHERE k.digest=$1""",
            digest_for(auth, "g3_"),
        )
        if row is None:
            raise RouteError(401, "unauthorized")
        return row["id"], row["revision"]

    async def router(self, workspace_id: UUID, revision: int) -> Router:
        existing = self.cache.get(workspace_id)
        if existing and existing[0] == revision:
            self.cache.move_to_end(workspace_id)
            return existing[1]
        async with self.pool.acquire() as db, db.transaction(isolation="repeatable_read", readonly=True):
            revision = await db.fetchval("SELECT revision FROM router_workspace WHERE id=$1", workspace_id)
            rows = await db.fetch(
                """SELECT id, configuration, credential, calibration FROM router_workspace_provider
                   WHERE workspace_id=$1 ORDER BY id""", workspace_id,
            )
        existing = self.cache.get(workspace_id)
        if existing and existing[0] == revision:
            return existing[1]
        deployments = tuple(Deployment.model_validate_json(row["configuration"]) for row in rows)
        try:
            keys = {}
            for row in rows:
                scope = credential_scope(workspace_id, row["id"])
                plaintext = self.cipher.decrypt(row["credential"])
                if not plaintext.startswith(scope):
                    raise InvalidToken
                keys[row["id"]] = plaintext[len(scope):].decode("ascii")
        except InvalidToken as exc:
            raise RouteError(503, "workspace_credentials_unavailable") from exc
        settings = self.base.settings.model_copy(update={"deployments": deployments, "quality_mode": "priors"})
        calibration = {row["id"]: measured for row in rows if (measured := json.loads(row["calibration"]))}
        router = Router(settings, PostgresLedger(self.pool, workspace_id), self.base.client, keys,
                        catalog=self.base.catalog, catalog_revision=self.base.catalog_revision, calibration=calibration)
        if existing is None or existing[0] < revision:
            self.cache[workspace_id] = (revision, router)
            self.cache.move_to_end(workspace_id)
            if len(self.cache) > 128:
                self.cache.popitem(last=False)
        return router

    async def overview(self, workspace_id: UUID) -> dict:
        async with self.pool.acquire() as db, db.transaction(isolation="repeatable_read", readonly=True):
            row = await db.fetchrow(
                """SELECT name, limit_micros AS limit_usd_micros, spent_micros AS spent_usd_micros,
                          reserved_micros AS reserved_usd_micros, frozen
                   FROM router_workspace WHERE id=$1""", workspace_id,
            )
            providers = await db.fetch(
                """SELECT id, provider, configuration, calibration FROM router_workspace_provider
                   WHERE workspace_id=$1 ORDER BY id""", workspace_id,
            )
            keys = await db.fetch(
                """SELECT id::text, label, prefix, created_at::text FROM router_workspace_key
                   WHERE workspace_id=$1 ORDER BY created_at DESC""", workspace_id,
            )
        budget = dict(row)
        name = budget.pop("name")
        fields = ("model", "context_tokens", "max_output_tokens", "latency_ms", "input_micros_per_token",
                  "output_micros_per_token", "json_mode")
        registry = []
        for item in providers:
            configuration = json.loads(item["configuration"])
            registry.append({"id": item["id"], "provider": item["provider"],
                             **{field: configuration[field] for field in fields},
                             "calibration": json.loads(item["calibration"]),
                             "quality": configuration["quality"].get("general"),
                             "task_quality": {k: v for k, v in configuration["quality"].items() if k != "general"}})
        return {"id": str(workspace_id), "name": name, "budget": budget, "providers": registry,
                "keys": [dict(record) for record in keys]}

    async def save_provider(self, workspace_id: UUID, id: str, body: ProviderConnection):
        deployment = body.deployment(id, self.endpoints[body.provider])
        ciphertext = self.cipher.encrypt(credential_scope(workspace_id, id) + body.api_key.encode("ascii"))
        async with self.pool.acquire() as db, db.transaction():
            await db.fetchval("SELECT id FROM router_workspace WHERE id=$1 FOR UPDATE", workspace_id)
            allowed = await db.fetchval(
                """SELECT count(*) < $3 OR coalesce(bool_or(id=$2),false)
                   FROM router_workspace_provider WHERE workspace_id=$1""", workspace_id, id, MAX_PROVIDERS,
            )
            if not allowed:
                raise RouteError(409, "workspace_limit_reached")
            await db.execute(
                """INSERT INTO router_workspace_provider (workspace_id,id,provider,configuration,credential)
                   VALUES ($1,$2,$3,$4::jsonb,$5)
                   ON CONFLICT (workspace_id,id) DO UPDATE SET provider=excluded.provider,
                   configuration=excluded.configuration, credential=excluded.credential,
                   connection_revision=gen_random_uuid(), calibration='{}'::jsonb""",
                workspace_id, id, body.provider, deployment.model_dump_json(), ciphertext,
            )
            await db.execute("UPDATE router_workspace SET revision=revision+1 WHERE id=$1", workspace_id)

    async def delete_provider(self, workspace_id: UUID, id: str):
        async with self.pool.acquire() as db, db.transaction():
            await db.fetchval("SELECT id FROM router_workspace WHERE id=$1 FOR UPDATE", workspace_id)
            if await db.execute("DELETE FROM router_workspace_provider WHERE workspace_id=$1 AND id=$2",
                                workspace_id, id) == "DELETE 0":
                raise RouteError(404, "workspace_item_not_found")
            await db.execute("UPDATE router_workspace SET revision=revision+1 WHERE id=$1", workspace_id)

    async def create_key(self, workspace_id: UUID, body: GatewayKeyCreate):
        key, digest = issue("g3_")
        key_id = uuid4()
        prefix = key[:12]
        async with self.pool.acquire() as db, db.transaction():
            await db.fetchval("SELECT id FROM router_workspace WHERE id=$1 FOR UPDATE", workspace_id)
            count = await db.fetchval("SELECT count(*) FROM router_workspace_key WHERE workspace_id=$1", workspace_id)
            if count >= MAX_KEYS:
                raise RouteError(409, "workspace_limit_reached")
            await db.execute(
                "INSERT INTO router_workspace_key (id,workspace_id,label,prefix,digest) VALUES ($1,$2,$3,$4,$5)",
                key_id, workspace_id, body.label, prefix, digest,
            )
        return {"id": str(key_id), "label": body.label, "key": key, "prefix": prefix}

    async def revoke_key(self, workspace_id: UUID, key_id: UUID):
        if await self.pool.execute("DELETE FROM router_workspace_key WHERE workspace_id=$1 AND id=$2",
                                   workspace_id, key_id) == "DELETE 0":
            raise RouteError(404, "workspace_item_not_found")
