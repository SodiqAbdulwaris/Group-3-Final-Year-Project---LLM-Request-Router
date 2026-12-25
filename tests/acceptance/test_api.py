from contextlib import asynccontextmanager

import httpx
import pytest

from app.api.gateway import create_app
from app.config import Deployment, Settings
from app.execution.service import Router
from app.storage.ledger import DemoLedger

pytestmark = pytest.mark.anyio

URL = "/v1/chat/completions"
BODY = {"model": "auto", "messages": [{"role": "user", "content": "private text"}]}
AUTH = {"Authorization": "Bearer test-only"}
OPS = {"Authorization": "Bearer test-operator"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    deployment = Deployment(
        id="fake-local", kind="demo", model="fixture", context_tokens=4096, latency_ms=1,
        input_micros_per_token=0, output_micros_per_token=0, quality={"general": .7},
    )
    settings = Settings(deployments=(deployment,), budget_usd_micros=0, max_body_bytes=2048)

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient() as upstream:
            app.state.router = Router(settings, DemoLedger(), upstream, {})
            app.state.api_key = b"Bearer test-only"
            app.state.operator_key = b"Bearer test-operator"
            yield

    app = create_app(lifespan)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as session:
            yield session


async def test_success_and_private_audit(client):
    assert (await client.get("/health")).json() == {"status": "ok"}
    assert (await client.get("/ready")).json() == {"status": "ready"}
    assert (await client.get("/v1/models", headers=AUTH)).json()["data"][0]["id"] == "auto"
    response = await client.post(URL, json=BODY, headers=AUTH)
    assert response.status_code == 200
    request_id = response.headers["X-Request-ID"]
    assert response.json()["id"] == "chatcmpl-" + request_id
    assert response.json()["model"] == "fake-local"
    assert response.json()["usage"]["total_tokens"] == 0
    assert "private text" not in response.text
    decision = await client.get(f"/ops/decisions/{request_id}", headers=OPS)
    assert decision.json()["status"] == "completed"
    assert "private text" not in decision.text
    assert (await client.get("/ops/summary", headers=OPS)).json()["requests"]["completed"] == 1


async def test_auth_precedes_body_and_operator_separation(client):
    assert (await client.post(URL, content=b"malformed")).status_code == 401
    assert (await client.post(URL, json=BODY, headers=OPS)).status_code == 401
    assert (await client.get("/ops/summary", headers=AUTH)).status_code == 401
    assert (await client.get("/ops")).headers["content-security-policy"].startswith("default-src 'none'")
    assert (await client.get("/ops/static/operator.js")).status_code == 200


@pytest.mark.parametrize("change", [
    {"messages": []}, {"stream": True}, {"url": "private text"},
    {"max_tokens": 12, "max_completion_tokens": 12}, {"tools": []},
])
async def test_invalid(client, change):
    response = await client.post(URL, json=BODY | change, headers=AUTH)
    assert response.status_code == 422
    assert "private text" not in response.text


async def test_chunked_limits(client):
    async def body():
        for _ in range(3):
            yield b"x" * 1024

    response = await client.post(URL, headers={**AUTH, "Content-Type": "application/json"}, content=body())
    assert response.status_code == 413


async def test_refusal_and_preview(client):
    body = BODY | {"response_format": {"type": "json_object"}}
    preview = await client.post("/v1/route", json=body, headers=AUTH)
    assert preview.json()["candidates"][0]["reject"] == "capability"
    assert preview.json()["selected"] is None
    assert (await client.post(URL, json=body, headers=AUTH)).status_code == 409
    assert (await client.post(URL, json=BODY, headers=AUTH | {"X-Router-Quality-Floor": "nan"})).status_code == 422
    assert (await client.post(URL, json=BODY, headers=AUTH | {"X-Router-Quality-Floor": ".8"})).status_code == 409
