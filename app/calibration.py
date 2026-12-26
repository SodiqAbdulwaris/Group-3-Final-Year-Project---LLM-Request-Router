"""Bounded, manager-initiated probes for one workspace connection."""
import hashlib
import json
from time import monotonic
from uuid import UUID, uuid4

from pydantic import Field, field_validator

from app.config import MAX_BUDGET, Deployment
from app.contracts import ChatRequest, Contract, Message
from app.execution.service import RouteError
from app.routing.selector import Policy, analyse, cost

RUN_SECONDS = 100
LEASE_SECONDS = 125
_WRAPPERS = (("**", "**"), ("*", "*"), ("`", "`"), ("$", "$"), ("(", ")"), ("[", "]"))


def _bare(text: str) -> str:
    """Drop presentation around an answer: final periods and matched pairs of emphasis or brackets.

    A marker is removed only when it closes what it opened, so `*args` and `**` stay as written.
    """
    text = text.strip()
    while True:
        before = text
        text = text.removesuffix(".").strip()
        for left, right in _WRAPPERS:
            if len(text) > len(left) + len(right) and text.startswith(left) and text.endswith(right):
                text = text[len(left):-len(right)].strip()
        if text == before:
            return text.casefold()


def matches(reply: str | None, answer: str) -> bool:
    return reply is not None and _bare(reply) == _bare(answer)


class CalibrationCase(Contract):
    prompt: str = Field(min_length=1, max_length=4096)
    answer: str = Field(min_length=1, max_length=256)

    @field_validator("prompt", "answer")
    @classmethod
    def valid_text(cls, value):
        value.encode("utf-8")
        if not value.strip():
            raise ValueError("calibration prompts and answers must contain text")
        return value.strip()


class CalibrationBatch(Contract):
    cases: tuple[CalibrationCase, ...] = Field(min_length=4, max_length=32)
    max_output_tokens: int = Field(default=32, ge=1, le=128, strict=True)
    max_cost_usd_micros: int = Field(ge=0, le=MAX_BUDGET, strict=True)


def prepare(body: CalibrationBatch):
    if len({" ".join(case.prompt.casefold().split()) for case in body.cases}) != len(body.cases):
        raise RouteError(422, "calibration_duplicate_prompt")
    requests = [ChatRequest(model="auto", messages=(Message(role="user", content=case.prompt),),
                            max_tokens=body.max_output_tokens) for case in body.cases]
    analyses = [analyse(request) for request in requests]
    if len({task for _, task, _ in analyses}) != 1:
        raise RouteError(422, "calibration_mixed_tasks")
    return requests, analyses[0][1], max(tokens for _, _, tokens in analyses)


class WorkspaceCalibration:
    def __init__(self, workspaces):
        self.workspaces = workspaces
        self.pool = workspaces.pool

    async def status(self, workspace_id: UUID, deployment_id: str, run_id: UUID) -> dict:
        row = await self.pool.fetchrow(
            """SELECT CASE WHEN status='running' AND expires_at <= clock_timestamp()
                       THEN 'interrupted' ELSE status END AS status, result
               FROM router_workspace_calibration WHERE workspace_id=$1 AND deployment=$2 AND id=$3""",
            workspace_id, deployment_id, run_id,
        )
        if row is None:
            raise RouteError(404, "workspace_item_not_found")
        return {**json.loads(row["result"]), "status": row["status"]}

    async def run(self, workspace_id: UUID, deployment_id: str, run_id: UUID, body: CalibrationBatch) -> dict:
        requests, task, estimated_input = prepare(body)
        digest = hashlib.sha256(body.model_dump_json().encode()).digest()
        async with self.pool.acquire() as db, db.transaction():
            revision = await db.fetchval("SELECT revision FROM router_workspace WHERE id=$1 FOR UPDATE", workspace_id)
            if revision is None:
                raise RouteError(404, "workspace_item_not_found")
            await db.execute(
                """UPDATE router_workspace_calibration SET status='interrupted'
                   WHERE workspace_id=$1 AND status='running' AND expires_at <= clock_timestamp()""", workspace_id,
            )
            prior = await db.fetchrow(
                """SELECT deployment, intent_digest, status, result FROM router_workspace_calibration
                   WHERE workspace_id=$1 AND id=$2""", workspace_id, run_id,
            )
            if prior is not None:
                if prior["deployment"] != deployment_id or prior["intent_digest"] != digest:
                    raise RouteError(409, "calibration_id_conflict")
                return {**json.loads(prior["result"]), "status": prior["status"]}
            if await db.fetchval(
                "SELECT EXISTS (SELECT 1 FROM router_workspace_calibration WHERE workspace_id=$1 AND status='running')",
                workspace_id,
            ):
                raise RouteError(409, "calibration_in_progress")
            connection = await db.fetchrow(
                """SELECT configuration, connection_revision FROM router_workspace_provider
                   WHERE workspace_id=$1 AND id=$2""", workspace_id, deployment_id,
            )
            if connection is None:
                raise RouteError(404, "workspace_item_not_found")
            deployment = Deployment.model_validate_json(connection["configuration"])
            if (estimated_input + body.max_output_tokens > deployment.context_tokens
                or body.max_output_tokens > deployment.max_output_tokens):
                raise RouteError(409, "calibration_context_limit")
            reserve = cost(deployment, deployment.context_tokens, body.max_output_tokens)
            if (reserve * len(requests) > body.max_cost_usd_micros
                or reserve > self.workspaces.base.settings.max_request_cost_usd_micros):
                raise RouteError(409, "calibration_cost_cap")
            result = {"id": str(run_id), "deployment": deployment_id, "model": deployment.model, "task": task,
                      "planned_samples": len(requests), "maximum_reservation_usd_micros": reserve * len(requests),
                      "max_cost_usd_micros": body.max_cost_usd_micros}
            await db.execute(
                """INSERT INTO router_workspace_calibration
                   (workspace_id,id,deployment,intent_digest,status,expires_at,result)
                   VALUES ($1,$2,$3,$4,'running',clock_timestamp()+make_interval(secs => $5::double precision),$6)""",
                workspace_id, run_id, deployment_id, digest, LEASE_SECONDS, json.dumps(result),
            )

        until = monotonic() + RUN_SECONDS
        version = connection["connection_revision"]
        result.update(correct=0, samples=0, known_cost_usd_micros=0, request_ids=[])
        failure = None
        try:
            router = await self.workspaces.router(workspace_id, revision)
            for request, case in zip(requests, body.cases, strict=True):
                current_version = await self.pool.fetchval(
                    "SELECT connection_revision FROM router_workspace_provider WHERE workspace_id=$1 AND id=$2",
                    workspace_id, deployment_id,
                )
                if current_version != version:
                    raise RouteError(409, "calibration_connection_changed")
                deadline = min(router.settings.max_deadline_ms, int((until - monotonic()) * 1000))
                if deadline < 100:
                    raise RouteError(504, "deadline_exceeded")
                request_id = uuid4()
                result["request_ids"].append(request_id.hex)
                completion = await router.run(request, request_id, Policy(False, deadline, reserve, 0), monotonic(),
                                              calibration_probe=(run_id, deployment_id))
                if completion.usage is None:
                    raise RouteError(502, "calibration_usage_unavailable")
                actual = cost(deployment, completion.usage.prompt_tokens, completion.usage.completion_tokens)
                result["known_cost_usd_micros"] += actual
                if actual > reserve:
                    raise RouteError(409, "calibration_reservation_breach")
                result["samples"] += 1
                result["correct"] += int(completion.finish_reason == "stop" and matches(completion.text, case.answer))
        except RouteError as exc:
            failure = exc.code
        return await self._finish(workspace_id, deployment_id, run_id, version, result, failure)

    async def _finish(self, workspace_id, deployment_id, run_id, version, result, failure):
        async with self.pool.acquire() as db, db.transaction():
            await db.fetchval("SELECT id FROM router_workspace WHERE id=$1 FOR UPDATE", workspace_id)
            active = await db.fetchval(
                """SELECT status='running' AND expires_at > clock_timestamp()
                   FROM router_workspace_calibration WHERE workspace_id=$1 AND id=$2""", workspace_id, run_id,
            )
            if active:
                if failure is None:
                    task = result["task"]
                    result["score"] = result["correct"] / result["samples"]
                    evidence = {task: {key: result[key] for key in ("samples", "correct", "score")} | {"run_id": str(run_id)}}
                    updated = await db.execute(
                        """UPDATE router_workspace_provider SET calibration=calibration || $4::jsonb
                           WHERE workspace_id=$1 AND id=$2 AND connection_revision=$3""",
                        workspace_id, deployment_id, version, json.dumps(evidence),
                    )
                    if updated == "UPDATE 1":
                        await db.execute("UPDATE router_workspace SET revision=revision+1 WHERE id=$1", workspace_id)
                    else:
                        failure = "calibration_connection_changed"
                        result.pop("score")
                if failure is not None:
                    result["error"] = failure
                status = "failed" if failure is not None else "completed"
                await db.execute(
                    "UPDATE router_workspace_calibration SET status=$3,result=$4 WHERE workspace_id=$1 AND id=$2",
                    workspace_id, run_id, status, json.dumps(result),
                )
        return await self.status(workspace_id, deployment_id, run_id)
