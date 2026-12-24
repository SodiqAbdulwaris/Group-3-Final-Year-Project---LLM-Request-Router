import os
import secrets
import time
from uuid import uuid4

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.contracts import ChatRequest, Handler
from app.execution.service import NoEligibleDeployment


def error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code}}, status_code=status)


def create_app(handler: Handler) -> FastAPI:
    api = FastAPI(title="Group 3 Router", version="0.1.0")

    @api.middleware("http")
    async def identify(request: Request, call_next):
        request.state.request_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @api.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        return error(422, "invalid_request")

    @api.get("/health")
    async def health():
        return {"status": "ok"}

    @api.post("/v1/chat/completions")
    async def chat(body: ChatRequest, request: Request, authorization: str = Header("")):
        key = os.getenv("ROUTER_API_KEY")
        if not key or not secrets.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
            return error(401, "unauthorized")
        rid = request.state.request_id
        try:
            result = await handler(body, rid)
        except NoEligibleDeployment:
            return error(409, "no_eligible_deployment")
        except TimeoutError:
            return error(504, "upstream_timeout")
        return {
            "id": f"chatcmpl-{rid}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": result.deployment,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": result.text}}],
        }

    return api
