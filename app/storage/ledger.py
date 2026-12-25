"""Durable shared budget and redacted attempt records."""
import json
from pathlib import Path
from uuid import UUID

import asyncpg

from app.config import Deployment
from app.contracts import Usage

RECENT_LIMIT = 10_000


class ReservationDenied(Exception):
    """Abort a transaction when a workspace limit rejects its reservation."""


class PostgresLedger:
    def __init__(self, pool: asyncpg.Pool, workspace_id: UUID | None = None):
        self.pool = pool
        self.workspace_id = workspace_id

    @classmethod
    async def open(cls, dsn: str, limit: int):
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=10, command_timeout=5, timeout=5)
        try:
            async with pool.acquire() as db, db.transaction():
                await db.execute("SELECT pg_advisory_xact_lock(394592613)")
                await db.execute(Path(__file__).with_name("schema.sql").read_text())
                await db.execute(
                    "INSERT INTO router_budget (singleton, limit_micros) VALUES (true, $1) "
                    "ON CONFLICT DO NOTHING", limit,
                )
                saved = await db.fetchval("SELECT limit_micros FROM router_budget WHERE singleton")
                if saved != limit:
                    raise ValueError("configured budget differs from the existing PostgreSQL budget")
        except BaseException:
            await pool.close()
            raise
        return cls(pool)

    async def close(self):
        await self.pool.close()

    async def reserve(self, attempt_id: UUID, request_id: UUID, deployment: Deployment, amount: int) -> bool:
        try:
            async with self.pool.acquire() as db, db.transaction():
                granted = await db.fetchval(
                    """UPDATE router_budget SET reserved_micros = reserved_micros + $1
                    WHERE singleton AND NOT frozen AND spent_micros + reserved_micros + $1 <= limit_micros
                    RETURNING true""", amount,
                )
                if not granted:
                    return False
                if self.workspace_id and not await db.fetchval(
                    """UPDATE router_workspace SET reserved_micros = reserved_micros + $2
                    WHERE id=$1 AND NOT frozen AND spent_micros + reserved_micros + $2 <= limit_micros
                    RETURNING true""", self.workspace_id, amount,
                ):
                    raise ReservationDenied
                await db.execute(
                    """INSERT INTO router_attempt
                    (id, request_id, deployment, provider_model, input_rate, output_rate,
                     reserved_micros, state, workspace_id)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,'pending',$8)""",
                    attempt_id, request_id, deployment.id, deployment.model, deployment.input_micros_per_token,
                    deployment.output_micros_per_token, amount, self.workspace_id,
                )
        except ReservationDenied:
            return False
        return True

    async def finish(self, attempt_id: UUID, state: str, outcome: str, actual: int | None,
                     usage: Usage | None, elapsed_ms: int, upstream_request_id: str | None = None):
        async with self.pool.acquire() as db, db.transaction():
            attempt = await db.fetchrow(
                """UPDATE router_attempt
                SET state=$2, outcome=$3, actual_micros=$4, prompt_tokens=$5, completion_tokens=$6,
                    elapsed_ms=$7, upstream_request_id=$8, settled_at=CASE WHEN $4::bigint IS NULL THEN NULL ELSE now() END
                WHERE id=$1 AND state='pending' RETURNING reserved_micros, workspace_id""",
                attempt_id, state, outcome, actual, usage.prompt_tokens if usage else None,
                usage.completion_tokens if usage else None, elapsed_ms, upstream_request_id,
            )
            if attempt is not None and actual is not None:
                await self._settle(db, attempt["reserved_micros"], actual, attempt["workspace_id"])

    @staticmethod
    async def _settle(db, reserved: int, actual: int, workspace_id: UUID | None):
        await db.execute(
            """UPDATE router_budget
            SET reserved_micros=reserved_micros-$1, spent_micros=spent_micros+$2,
                breaches=breaches+CASE WHEN $2::bigint > $1::bigint THEN 1 ELSE 0 END,
                frozen=frozen OR ($3::boolean AND $2::bigint > $1::bigint)
            WHERE singleton""", reserved, actual, workspace_id is None,
        )
        if workspace_id:
            await db.execute(
                """UPDATE router_workspace
                SET reserved_micros=reserved_micros-$2, spent_micros=spent_micros+$3,
                    frozen=frozen OR $3::bigint > $2::bigint
                WHERE id=$1""", workspace_id, reserved, actual,
            )

    async def reconcile(self, attempt_id: UUID, actual: int) -> bool:
        async with self.pool.acquire() as db, db.transaction():
            attempt = await db.fetchrow(
                """UPDATE router_attempt SET settled_at=now(), actual_micros=$2
                WHERE id=$1 AND settled_at IS NULL AND state IN ('pending','uncertain')
                AND created_at < now() - interval '5 minutes'
                RETURNING reserved_micros, workspace_id""", attempt_id, actual,
            )
            if attempt is None:
                return False
            await self._settle(db, attempt["reserved_micros"], actual, attempt["workspace_id"])
        return True

    async def unresolved(self) -> list[dict]:
        rows = await self.pool.fetch(
            """SELECT id::text AS attempt_id, request_id::text, deployment, reserved_micros, state,
               outcome, upstream_request_id, workspace_id::text, created_at::text FROM router_attempt
            WHERE settled_at IS NULL AND state IN ('pending','uncertain')
            AND created_at < now() - interval '5 minutes' ORDER BY created_at LIMIT 100""",
        )
        return [dict(row) for row in rows]

    async def record(self, request_id: UUID, status: str, code: str, task: str, elapsed_ms: int,
                     decision: dict):
        await self.pool.execute(
            """INSERT INTO router_request (id,status,code,task,elapsed_ms,decision,workspace_id)
               VALUES ($1,$2,$3,$4,$5,$6::jsonb,$7)""",
            request_id, status, code, task, elapsed_ms, json.dumps(decision, separators=(",", ":")),
            self.workspace_id,
        )

    async def decision(self, request_id: UUID) -> dict | None:
        row = await self.pool.fetchrow(
            "SELECT status, code, task, elapsed_ms, decision, workspace_id::text FROM router_request WHERE id=$1", request_id,
        )
        if row is None:
            return None
        attempts = await self.pool.fetch(
            """SELECT id::text AS attempt_id, deployment, provider_model, state, outcome, elapsed_ms,
                   reserved_micros, actual_micros, prompt_tokens, completion_tokens, upstream_request_id, created_at::text
               FROM router_attempt WHERE request_id=$1 ORDER BY created_at""", request_id,
        )
        return {**dict(row), "decision": json.loads(row["decision"]),
                "attempts": [dict(attempt) for attempt in attempts]}

    async def ready(self):
        if await self.pool.fetchval("SELECT 1 FROM router_budget WHERE singleton") != 1:
            raise asyncpg.InterfaceError("budget ledger is missing")

    async def summary(self) -> dict:
        async with self.pool.acquire() as db, db.transaction(isolation="repeatable_read", readonly=True):
            budget = await db.fetchrow(
                """SELECT limit_micros AS limit_usd_micros, spent_micros AS spent_usd_micros,
                   reserved_micros AS reserved_usd_micros, breaches, frozen FROM router_budget WHERE singleton""",
            )
            requests = await db.fetchrow(
                """WITH recent AS (
                    SELECT status, elapsed_ms FROM router_request ORDER BY created_at DESC LIMIT $1
                )
                SELECT count(*) FILTER (WHERE status='completed') AS completed,
                    count(*) FILTER (WHERE status='refused') AS refused,
                    count(*) FILTER (WHERE status='failed') AS failed,
                    percentile_disc(0.50) WITHIN GROUP (ORDER BY elapsed_ms) AS p50_ms,
                    percentile_disc(0.95) WITHIN GROUP (ORDER BY elapsed_ms) AS p95_ms
                FROM recent""", RECENT_LIMIT,
            )
            attempts = await db.fetchrow(
                """WITH recent AS (
                    SELECT state, settled_at, outcome FROM router_attempt ORDER BY created_at DESC LIMIT $1
                )
                SELECT count(*) FILTER (WHERE state='completed'
                        OR (state='uncertain' AND settled_at IS NOT NULL AND outcome='completed')) AS completed,
                    count(*) FILTER (WHERE state='failed'
                        OR (state IN ('uncertain','pending') AND settled_at IS NOT NULL
                            AND outcome IS DISTINCT FROM 'completed')) AS failed,
                    count(*) FILTER (WHERE state IN ('uncertain','pending') AND settled_at IS NULL) AS uncertain
                FROM recent""", RECENT_LIMIT,
            )
        return {
            "budget": dict(budget),
            "requests": {key: requests[key] for key in ("completed", "refused", "failed")},
            "attempts": dict(attempts),
            "latency": {key: requests[key] for key in ("p50_ms", "p95_ms")},
            "recent_limit": RECENT_LIMIT,
        }


class DemoLedger:
    """Single-worker ephemeral metrics for the zero-cost fixture."""
    def __init__(self, limit: int = 0):
        self.limit = limit
        from collections import deque
        self.events = deque(maxlen=128)

    async def reserve(self, attempt_id, request_id, deployment, amount):
        return amount <= self.limit

    async def finish(self, attempt_id, state, outcome, actual, usage, elapsed_ms, upstream_request_id=None):
        return None

    async def record(self, request_id, status, code, task, elapsed_ms, decision):
        self.events.append((request_id, {
            "status": status, "code": code, "task": task, "elapsed_ms": elapsed_ms, "decision": decision,
        }))

    async def decision(self, request_id):
        return next((event for rid, event in self.events if rid == request_id), None)

    async def close(self):
        return None

    async def ready(self):
        return None

    async def unresolved(self):
        return []

    async def reconcile(self, attempt_id, actual):
        return False

    async def summary(self):
        statuses = [entry["status"] for _, entry in self.events]
        times = sorted(entry["elapsed_ms"] for _, entry in self.events)

        def percentile(percent):
            return times[(len(times) * percent + 99) // 100 - 1] if times else None

        return {
            "budget": {"limit_usd_micros": self.limit, "spent_usd_micros": 0, "reserved_usd_micros": 0, "breaches": 0, "frozen": False},
            "requests": {key: statuses.count(key) for key in ("completed", "refused", "failed")},
            "attempts": {"completed": statuses.count("completed"), "failed": statuses.count("failed"), "uncertain": 0},
            "latency": {"p50_ms": percentile(50), "p95_ms": percentile(95)},
            "recent_limit": self.events.maxlen,
        }
