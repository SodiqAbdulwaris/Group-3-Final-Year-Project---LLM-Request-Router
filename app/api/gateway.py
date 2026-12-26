"""Authenticated, bounded OpenAI-compatible chat gateway and operator API."""
import asyncio
import logging
import math
import secrets
import time
from contextlib import contextmanager
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4

import asyncpg
from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field, ValidationError
from starlette.requests import ClientDisconnect

from app.calibration import CalibrationBatch
from app.config import MAX_BUDGET, Identifier
from app.contracts import ChatRequest, Contract
from app.execution.service import RouteError
from app.routing.selector import Policy
from app.workspaces import GatewayKeyCreate, ProviderConnection, WorkspaceCreate

log = logging.getLogger(__name__)
ERRORS = {
    "workspaces_disabled": "Workspace management is disabled on this gateway.",
    "workspace_item_not_found": "The requested item was not found in this workspace.",
    "workspace_limit_reached": "This workspace has reached the configured item limit.",
    "workspace_budget_exceeds_global_limit": "Workspace budget cannot exceed the gateway budget.",
    "workspace_credentials_unavailable": "Workspace provider credentials could not be loaded.",
    "unsupported_provider_capability": "The selected provider adapter does not support this capability.",
    "calibration_duplicate_prompt": "Each calibration case must have a distinct prompt.",
    "calibration_mixed_tasks": "Use one task type per calibration run.",
    "calibration_id_conflict": "This calibration ID was already used with different inputs.",
    "calibration_in_progress": "This workspace already has a calibration running.",
    "calibration_context_limit": "The selected provider cannot fit the calibration input and output.",
    "calibration_cost_cap": "The worst-case calibration reservation exceeds the supplied cap or the per-request limit.",
    "unauthorized": "A valid bearer credential is required.",
    "invalid_request": "The body or routing headers do not match the supported API.",
    "body_too_large": "The request exceeds the configured body limit.",
    "body_timeout": "The request body arrived too slowly.",
    "no_eligible_deployment": "No deployment satisfies the supplied routing constraints.",
    "global_budget_exhausted": "The shared budget cannot reserve this attempt.",
    "workspace_budget_exhausted": "The workspace budget cannot reserve this attempt.",
    "deployment_unavailable": "A deployment is busy or temporarily unavailable.",
    "deadline_exceeded": "The dispatch deadline expired.",
    "upstream_timeout": "The upstream model did not respond within its time allowance.",
    "upstream_unavailable": "No upstream model completed the request.",
    "provider_rejected": "The upstream model rejected the request.",
    "router_busy": "This gateway has reached its concurrency limit.",
    "storage_unavailable": "The durable accounting store is temporarily unavailable.",
    "decision_not_found": "No decision was found with this request ID.",
    "attempt_not_reconcilable": "The attempt is missing, already settled, or too recent.",
    "internal_error": "The gateway could not complete the request.",
}


class Settlement(Contract):
    actual_usd_micros: int = Field(ge=0, le=1_000_000_000_000, strict=True)


def error(status: int, code: str):
    error_type = "server_error" if status >= 500 else "invalid_request_error"
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else {}
    return JSONResponse({"error": {"message": ERRORS.get(code, "The request could not be completed."),
                                  "type": error_type, "param": None, "code": code}},
                        status_code=status, headers=headers)


def authorised(request: Request, key: bytes | None):
    received = request.headers.get("authorization", "").encode("utf-8")
    if key is None or not secrets.compare_digest(received, key):
        raise RouteError(401, "unauthorized")


async def operator(request: Request):
    authorised(request, request.app.state.operator_key)


def get_workspaces(request: Request):
    workspaces = getattr(request.app.state, "workspaces", None)
    if workspaces is None:
        raise RouteError(503, "workspaces_disabled")
    return workspaces


async def manager(request: Request):
    return await get_workspaces(request).manager(request.headers.get("authorization", ""))


async def authenticate(request: Request):
    auth = request.headers.get("authorization", "")
    if secrets.compare_digest(auth.encode("utf-8"), request.app.state.api_key):
        return None
    if auth.startswith("Bearer g3_"):
        workspaces = getattr(request.app.state, "workspaces", None)
        if workspaces is not None:
            return await workspaces.authenticate(auth)
    raise RouteError(401, "unauthorized")


async def read_body(request: Request, schema, limit: int):
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            announced = int(content_length)
        except ValueError as exc:
            raise RouteError(422, "invalid_request") from exc
        if announced < 0:
            raise RouteError(422, "invalid_request")
        if announced > limit:
            raise RouteError(413, "body_too_large")
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise RouteError(422, "invalid_request")
    raw = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(raw) + len(chunk) > limit:
                    raise RouteError(413, "body_too_large")
                raw.extend(chunk)
        return schema.model_validate_json(raw)
    except TimeoutError as exc:
        raise RouteError(408, "body_timeout") from exc
    except (ValidationError, ClientDisconnect) as exc:
        raise RouteError(422, "invalid_request") from exc


def request_policy(request: Request, settings) -> Policy:
    try:
        privacy = request.headers.get("x-router-privacy", "default")
        mode = request.headers.get("x-router-mode", settings.default_routing_mode)
        deadline = int(request.headers.get("x-router-deadline-ms", str(settings.default_deadline_ms)))
        cap = int(request.headers.get("x-router-max-cost-micros", str(settings.max_request_cost_usd_micros)))
        floor = float(request.headers.get("x-router-quality-floor", str(settings.quality_floor)))
    except ValueError as exc:
        raise RouteError(422, "invalid_request") from exc
    if (mode not in {"auto", "budget"} or privacy not in {"default", "local-only"} or not 100 <= deadline <= settings.max_deadline_ms
            or not 0 <= cap <= min(MAX_BUDGET, settings.max_request_cost_usd_micros)
            or not math.isfinite(floor) or not settings.quality_floor <= floor <= 1):
        raise RouteError(422, "invalid_request")
    return Policy(privacy == "local-only", deadline, cap, floor, mode)


def create_app(lifespan) -> FastAPI:
    api = FastAPI(title="Group 3 Router", version="1.0.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    api.state.inflight = 0

    @api.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.id = uuid4()
        try:
            response = await call_next(request)
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError):
            log.warning("request_storage_or_io_failure request_id=%s", request.state.id)
            response = error(503, "storage_unavailable")
        except Exception:
            log.error("unexpected_request_failure request_id=%s", request.state.id)
            response = error(500, "internal_error")
        response.headers["X-Request-ID"] = request.state.id.hex
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith("/console"):
            # Scripts, styles and requests stay same-origin, and no other page may frame the console.
            response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @api.exception_handler(RouteError)
    async def route_error(request: Request, exc: RouteError):
        return error(exc.status, exc.code)

    @api.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return error(422, "invalid_request")

    api.mount("/console", StaticFiles(directory=Path(__file__).resolve().parents[1] / "console", html=True))

    @api.get("/health")
    async def health():
        return {"status": "ok"}

    @api.get("/ready")
    async def ready(request: Request):
        await request.app.state.router.ledger.ready()
        return {"status": "ready"}

    @api.get("/v1/models")
    async def models(request: Request):
        await authenticate(request)
        return {"object": "list", "data": [{"id": "auto", "object": "model", "created": 0,
                                            "owned_by": "group3-router"}]}

    @contextmanager
    def admission(request: Request):
        state = request.app.state
        if state.inflight >= state.router.settings.max_inflight:
            raise RouteError(429, "router_busy")
        state.inflight += 1
        try:
            yield
        finally:
            state.inflight -= 1

    async def route(request: Request, preview: bool):
        state = request.app.state
        with admission(request):
            workspace = await authenticate(request)
            router = await state.workspaces.router(*workspace) if workspace else state.router
            policy = request_policy(request, router.settings)
            body = await read_body(request, ChatRequest, router.settings.max_body_bytes)
            if preview:
                return await router.preview(body, policy)
            completion = await router.run(body, request.state.id, policy, monotonic())
        result = {
            "id": f"chatcmpl-{request.state.id.hex}", "object": "chat.completion",
            "created": int(time.time()), "model": completion.deployment,
            "choices": [{"index": 0, "finish_reason": completion.finish_reason,
                         "message": {"role": "assistant", "content": completion.text}}],
        }
        if completion.usage is not None:
            usage = completion.usage
            result["usage"] = {**usage.model_dump(), "total_tokens": usage.prompt_tokens + usage.completion_tokens}
        return result

    @api.post("/v1/chat/completions")
    async def chat(request: Request):
        return await route(request, False)

    @api.post("/v1/route")
    async def preview(request: Request):
        return await route(request, True)

    @api.post("/ops/workspaces", status_code=201, dependencies=[Depends(operator)])
    async def create_workspace(request: Request):
        return await get_workspaces(request).create(await read_body(request, WorkspaceCreate, 4096))

    @api.get("/ops/workspaces", dependencies=[Depends(operator)])
    async def list_workspaces(request: Request, limit: int = Query(50, ge=1, le=100),
                              offset: int = Query(0, ge=0, le=100000)):
        return {"workspaces": await get_workspaces(request).list(limit, offset)}

    @api.post("/ops/workspaces/{workspace_id}/rotate-management-key", dependencies=[Depends(operator)])
    async def rotate_management_key(request: Request, workspace_id: UUID):
        return await get_workspaces(request).rotate_management_key(workspace_id)

    @api.get("/manage/workspace")
    async def workspace_details(request: Request, workspace_id: UUID = Depends(manager)):
        return await get_workspaces(request).overview(workspace_id)

    @api.put("/manage/providers/{id}")
    async def save_provider(request: Request, id: Identifier, workspace_id: UUID = Depends(manager)):
        body = await read_body(request, ProviderConnection, 8192)
        await get_workspaces(request).save_provider(workspace_id, id, body)
        return {"id": id}

    @api.delete("/manage/providers/{id}", status_code=204)
    async def remove_provider(request: Request, id: Identifier, workspace_id: UUID = Depends(manager)):
        await get_workspaces(request).delete_provider(workspace_id, id)
        return Response(status_code=204)

    @api.put("/manage/providers/{id}/calibrations/{run_id}")
    async def calibrate(request: Request, id: Identifier, run_id: UUID, workspace_id: UUID = Depends(manager)):
        with admission(request):
            cap = min(request.app.state.router.settings.max_body_bytes, 65536)
            body = await read_body(request, CalibrationBatch, cap)
            return await get_workspaces(request).calibration.run(workspace_id, id, run_id, body)

    @api.get("/manage/providers/{id}/calibrations/{run_id}")
    async def calibration_status(request: Request, id: Identifier, run_id: UUID, workspace_id: UUID = Depends(manager)):
        return await get_workspaces(request).calibration.status(workspace_id, id, run_id)

    @api.post("/manage/keys", status_code=201)
    async def create_key(request: Request, workspace_id: UUID = Depends(manager)):
        return await get_workspaces(request).create_key(workspace_id, await read_body(request, GatewayKeyCreate, 4096))

    @api.delete("/manage/keys/{id}", status_code=204)
    async def remove_key(request: Request, id: UUID, workspace_id: UUID = Depends(manager)):
        await get_workspaces(request).revoke_key(workspace_id, id)
        return Response(status_code=204)

    @api.get("/ops/summary", dependencies=[Depends(operator)])
    async def summary(request: Request):
        router = request.app.state.router
        return {
            **await router.ledger.summary(),
            "deployments": [{"id": key, "state": h.state, "available": h.available}
                            for key, h in router.health.items()],
        }

    @api.get("/ops/decisions/{request_id}", dependencies=[Depends(operator)])
    async def decision(request: Request, request_id: UUID):
        record = await request.app.state.router.ledger.decision(request_id)
        if record is None:
            raise RouteError(404, "decision_not_found")
        return record

    @api.get("/ops/unresolved", dependencies=[Depends(operator)])
    async def unresolved(request: Request):
        return {"attempts": await request.app.state.router.ledger.unresolved()}

    @api.post("/ops/unresolved/{attempt_id}/reconcile", dependencies=[Depends(operator)])
    async def reconcile(request: Request, attempt_id: UUID):
        body = await read_body(request, Settlement, 1024)
        if not await request.app.state.router.ledger.reconcile(attempt_id, body.actual_usd_micros):
            raise RouteError(409, "attempt_not_reconcilable")
        return {"status": "settled"}

    return api
