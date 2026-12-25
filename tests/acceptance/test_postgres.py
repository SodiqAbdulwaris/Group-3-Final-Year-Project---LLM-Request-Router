import asyncio
import os
from uuid import uuid4

import asyncpg
import httpx
import pytest

from app.config import Deployment, Settings
from app.contracts import ChatRequest
from app.execution.service import Router, RouteError
from app.routing.selector import Policy
from app.storage.ledger import PostgresLedger

pytestmark = pytest.mark.anyio
DSN = os.getenv("TEST_POSTGRES_URL")


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def ledger():
    if not DSN:
        pytest.skip("set TEST_POSTGRES_URL to a disposable PostgreSQL instance")
    admin = await asyncpg.connect(DSN)
    schema = f"test_{uuid4().hex}"
    await admin.execute(f"CREATE SCHEMA {schema}")
    separator = "&" if "?" in DSN else "?"
    scoped_dsn = f"{DSN}{separator}search_path={schema}"
    store = await PostgresLedger.open(scoped_dsn, 1500)
    try:
        yield store, scoped_dsn
    finally:
        await store.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()


def dep(id, **changes):
    fields = dict(kind="local", base_url=f"http://{id}/v1", model=id, context_tokens=256,
                  input_micros_per_token="1", output_micros_per_token="1",
                  latency_ms=100, max_output_tokens=64)
    return Deployment(id=id, **(fields | changes))


@pytest.fixture
def body():
    return ChatRequest.model_validate({"model": "auto", "messages": [{"role": "user", "content": "test"}],
                                       "max_tokens": 32})


async def test_concurrent_workers_reserve_atomically_and_reconcile_once(ledger):
    store, dsn = ledger
    other = await PostgresLedger.open(dsn, 1500)
    d = dep("one")
    ids = [uuid4() for _ in range(14)]
    try:
        grants = await asyncio.gather(*(
            (store if i % 2 else other).reserve(id, uuid4(), d, 250) for i, id in enumerate(ids)
        ))
        assert sum(grants) == 6
        assert (await store.summary())["budget"]["reserved_usd_micros"] == 1500
        attempt = ids[grants.index(True)]
        assert not await store.reconcile(attempt, 20)
        await store.pool.execute("UPDATE router_attempt SET created_at=now()-interval '10 minutes' WHERE id=$1",
                                 attempt)
        assert (await store.unresolved())[0]["attempt_id"] == str(attempt)
        settlements = await asyncio.gather(store.reconcile(attempt, 20), other.reconcile(attempt, 20))
        assert sum(settlements) == 1
        budget = (await store.summary())["budget"]
        assert budget["reserved_usd_micros"] == 1250
        assert budget["spent_usd_micros"] == 20
    finally:
        await other.close()


async def test_fallback_and_unknown_charge_are_cumulative(ledger, body):
    store, _ = ledger
    calls = []

    def provider(request):
        calls.append(request.url.host)
        assert request.url.path == "/v1/chat/completions"
        assert len(request.headers["x-client-request-id"]) == 32
        if request.url.host == "first":
            return httpx.Response(503, text="private upstream error")
        return httpx.Response(200, headers={"X-Request-ID": "provider-123"}, json={
            "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 8, "completion_tokens": 4},
        })

    first, second = dep("first"), dep("second", latency_ms=150)
    settings = Settings(deployments=(first, second), budget_usd_micros=1500, breaker_failures=1)
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
        router = Router(settings, store, client, {})
        start = asyncio.get_running_loop().time
        rid = uuid4()
        with pytest.raises(RouteError) as exc:
            await router.run(body, rid, Policy(False, 1000, 500, 0), start())
        assert exc.value.status == 502
        assert calls == ["first"]
        assert router.health["first"].state == "open"
        assert (await store.summary())["budget"]["reserved_usd_micros"] == 288
        assert "private upstream" not in str(await store.decision(rid))
        router = Router(settings, store, client, {})
        rid = uuid4()
        result = await router.run(body, rid, Policy(False, 1000, 600, 0), start())
        assert result.deployment == "second"
        assert calls == ["first", "first", "second"]
        states = [a["state"] for a in (await store.decision(rid))["attempts"]]
        assert states == ["uncertain", "completed"]
        assert (await store.decision(rid))["attempts"][1]["upstream_request_id"] == "provider-123"
        budget = (await store.summary())["budget"]
        assert budget["reserved_usd_micros"] == 576
        assert budget["spent_usd_micros"] == 12


async def test_underestimation_records_breach_and_blocks_dispatch(ledger):
    store, _ = ledger
    attempt = uuid4()
    assert await store.reserve(attempt, uuid4(), dep("one"), 10)
    await store.finish(attempt, "completed", "completed", 11, None, 10)
    assert (await store.summary())["budget"]["breaches"] == 1
    assert not await store.reserve(uuid4(), uuid4(), dep("one"), 0)
