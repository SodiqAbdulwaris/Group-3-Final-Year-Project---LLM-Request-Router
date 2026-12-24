import pytest
from httpx import ASGITransport, AsyncClient

pytestmark = pytest.mark.anyio

from app.main import app
from app.execution.service import ADAPTERS

URL = "/v1/chat/completions"
BODY = {"model": "auto", "messages": [{"role": "user", "content": "private text"}]}
AUTH = {"Authorization": "Bearer test-only"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setenv("ROUTER_API_KEY", "test-only")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as session:
        yield session


async def test_success(client):
    assert (await client.get("/health")).json() == {"status": "ok"}
    r = await client.post(URL, json=BODY, headers=AUTH)
    assert r.status_code == 200
    assert r.json()["id"] == "chatcmpl-" + r.headers["X-Request-ID"]
    assert r.json()["model"] == "fake-local"
    assert "private text" not in r.text


async def test_auth(client, monkeypatch):
    assert (await client.post(URL, json=BODY)).status_code == 401
    monkeypatch.delenv("ROUTER_API_KEY")
    assert (await client.post(URL, json=BODY, headers=AUTH)).status_code == 401


@pytest.mark.parametrize("change", [{"messages": []}, {"stream": True}, {"url": "private text"}])
async def test_invalid(client, change):
    r = await client.post(URL, json=BODY | change, headers=AUTH)
    assert r.status_code == 422
    assert "private text" not in r.text


async def test_refusal(client, monkeypatch):
    monkeypatch.delitem(ADAPTERS, "fake-local")
    assert (await client.post(URL, json=BODY, headers=AUTH)).status_code == 409


async def test_timeout(client, monkeypatch):
    async def timeout(request):
        raise TimeoutError

    monkeypatch.setitem(ADAPTERS, "fake-local", timeout)
    assert (await client.post(URL, json=BODY, headers=AUTH)).status_code == 504
