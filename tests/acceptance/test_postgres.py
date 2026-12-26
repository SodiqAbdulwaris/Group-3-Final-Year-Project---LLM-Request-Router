import asyncio
import os
from types import SimpleNamespace
from uuid import UUID, uuid4

import asyncpg
import httpx
import pytest

from app.api.gateway import create_app
from app.config import Deployment, Settings
from app.contracts import ChatRequest
from app.execution.service import Router, RouteError
from app.routing.selector import Policy
from app.storage.ledger import PostgresLedger, WorkspaceBudgetUnavailable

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


@pytest.mark.parametrize("workspace_scoped", [False, True])
async def test_late_completion_preserves_manual_settlement(ledger, workspace_scoped):
    store, _ = ledger
    writer = store
    if workspace_scoped:
        workspace_id = uuid4()
        await store.pool.execute(
            "INSERT INTO router_workspace (id, name, management_digest, limit_micros) VALUES ($1, $2, $3, $4)",
            workspace_id, "Review workspace", b"fixture-management-digest", 1500,
        )
        writer = PostgresLedger(store.pool, workspace_id)

    pending, other = uuid4(), uuid4()
    deployment = dep("one")
    assert await writer.reserve(pending, uuid4(), deployment, 100)
    assert await writer.reserve(other, uuid4(), deployment, 300)
    await store.pool.execute("UPDATE router_attempt SET created_at=now()-interval '6 minutes' WHERE id=$1", pending)
    assert await store.reconcile(pending, 40)

    for state, actual in [("completed", 50), ("uncertain", None)]:
        await writer.finish(pending, state, "completed", actual, None, 30)
        budget = (await store.summary())["budget"]
        assert (budget["spent_usd_micros"], budget["reserved_usd_micros"]) == (40, 300)
        row = await store.pool.fetchrow("SELECT actual_micros, settled_at FROM router_attempt WHERE id=$1", pending)
        assert row["actual_micros"] == 40
        assert row["settled_at"] is not None
        if workspace_scoped:
            workspace = await store.pool.fetchrow(
                "SELECT spent_micros, reserved_micros FROM router_workspace WHERE id=$1", workspace_id,
            )
            assert tuple(workspace) == (40, 300)

    spent = 40
    for race in (False, True):
        attempt = uuid4()
        assert await writer.reserve(attempt, uuid4(), deployment, 100)
        await store.pool.execute("UPDATE router_attempt SET created_at=now()-interval '6 minutes' WHERE id=$1", attempt)
        if race:
            _, reconciled = await asyncio.gather(
                writer.finish(attempt, "completed", "completed", 50, None, 30), store.reconcile(attempt, 60),
            )
        else:
            await writer.finish(attempt, "completed", "completed", 50, None, 30)
            reconciled = await store.reconcile(attempt, 60)
            assert not reconciled
        charged = 60 if reconciled else 50
        assert await store.pool.fetchval("SELECT actual_micros FROM router_attempt WHERE id=$1", attempt) == charged
        spent += charged
        expected = (spent, 300)
        budget = (await store.summary())["budget"]
        assert (budget["spent_usd_micros"], budget["reserved_usd_micros"]) == expected
        if workspace_scoped:
            workspace = await store.pool.fetchrow(
                "SELECT spent_micros, reserved_micros FROM router_workspace WHERE id=$1", workspace_id,
            )
            assert tuple(workspace) == expected


async def test_readiness_returns_503_during_db_stall_and_recovers(ledger):
    store, dsn = ledger
    app = create_app(None)
    async with (
        asyncpg.create_pool(dsn, min_size=1, max_size=1, command_timeout=5, timeout=5) as probe_pool,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app") as client,
    ):
        app.state.router = SimpleNamespace(ledger=PostgresLedger(probe_pool))
        assert (await client.get("/ready")).status_code == 200
        async with store.pool.acquire() as db, db.transaction():
            await db.execute("LOCK TABLE router_budget IN ACCESS EXCLUSIVE MODE")
            response = await asyncio.wait_for(client.get("/ready"), timeout=2)
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "storage_unavailable"
            assert (await client.get("/health")).status_code == 200
        assert (await client.get("/ready")).status_code == 200
        assert probe_pool.get_idle_size() == 1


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


async def test_workspace_updates_roll_back_and_a_breach_freezes_only_its_budget(ledger):
    store, _ = ledger
    workspace_id = uuid4()
    await store.pool.execute(
        "INSERT INTO router_workspace (id, name, management_digest, limit_micros) VALUES ($1,$2,$3,300)",
        workspace_id, "Budget fixture", b"budget-fixture-digest",
    )
    workspace = PostgresLedger(store.pool, workspace_id)
    deployment = dep("one")
    attempt = uuid4()
    assert await workspace.reserve(attempt, uuid4(), deployment, 100)
    with pytest.raises(asyncpg.UniqueViolationError):
        await workspace.reserve(attempt, uuid4(), deployment, 50)
    with pytest.raises(WorkspaceBudgetUnavailable):
        await workspace.reserve(uuid4(), uuid4(), deployment, 201)
    budget = (await store.summary())["budget"]
    assert budget["reserved_usd_micros"] == 100
    assert await store.pool.fetchval("SELECT reserved_micros FROM router_workspace WHERE id=$1", workspace_id) == 100
    assert await store.pool.fetchval("SELECT count(*) FROM router_attempt") == 1

    await workspace.finish(attempt, "completed", "completed", 101, None, 10)
    budget = (await store.summary())["budget"]
    assert (budget["spent_usd_micros"], budget["reserved_usd_micros"], budget["breaches"], budget["frozen"]) == (
        101, 0, 1, False,
    )
    row = await store.pool.fetchrow("SELECT spent_micros, reserved_micros, frozen FROM router_workspace WHERE id=$1",
                                    workspace_id)
    assert tuple(row) == (101, 0, True)
    with pytest.raises(WorkspaceBudgetUnavailable):
        await workspace.reserve(uuid4(), uuid4(), deployment, 1)
    assert await store.reserve(uuid4(), uuid4(), deployment, 1)


async def test_byok_workspace_lifecycle_and_isolation(ledger):
    import json
    from contextlib import asynccontextmanager

    from cryptography.fernet import Fernet

    from app.workspaces import Workspaces, credential_scope

    store, _ = ledger
    calls = []

    def provider(request):
        assert request.url.host == "mock-provider"
        calls.append((request.url.path, request.headers.get("authorization") or request.headers.get("x-api-key")))
        body = json.loads(request.content)
        if request.url.path.endswith("/messages"):
            assert request.headers["anthropic-version"] == "2023-06-01"
            assert body["system"] == "Respond briefly."
            assert "system" not in [message["role"] for message in body["messages"]]
            return httpx.Response(200, json={
                "content": [{"type": "text", "text": "Claude response"}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 8, "cache_read_input_tokens": 3, "output_tokens": 4},
            })
        if body["model"] == "b-disabled":
            return httpx.Response(429)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": body["model"]}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 8, "completion_tokens": 4},
        })

    cipher = Fernet(Fernet.generate_key())
    settings = Settings(deployments=(), budget_usd_micros=1500)

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as upstream:
            base = Router(settings, store, upstream, {})
            app.state.router = base
            app.state.api_key = b"Bearer static-key"
            app.state.operator_key = b"Bearer administrator-key"
            app.state.workspaces = Workspaces(base, cipher, {
                "openai": "https://mock-provider/v1", "anthropic": "https://mock-provider/v1",
                "deepseek": "https://mock-provider/v1",
            })
            yield

    def auth(token):
        return {"Authorization": f"Bearer {token}"}

    app = create_app(lifespan)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app") as client:
            async def new_workspace(name, limit):
                created = await client.post("/ops/workspaces", json={"name": name, "budget_usd_micros": limit},
                                            headers=auth("administrator-key"))
                assert created.status_code == 201
                owner = auth(created.json()["management_key"])
                issued = await client.post("/manage/keys", json={"label": "server"}, headers=owner)
                assert issued.status_code == 201
                return owner, issued.json()

            alpha, alpha_key = await new_workspace("Alpha", 400)
            beta, beta_key = await new_workspace("Beta", 650)
            valid_provider = {"model": "alpha-model", "provider": "openai", "api_key": "alpha-provider-secret",
                              "context_tokens": 256, "max_output_tokens": 64, "latency_ms": 100,
                              "quality": .5, "task_quality": {"code": .92},
                              "input_micros_per_token": "1", "output_micros_per_token": "1"}
            assert (await client.put("/manage/providers/same-id", headers=alpha, json=valid_provider)).status_code == 200
            assert (await client.put("/manage/providers/same-id", headers=beta, json={
                **valid_provider, "provider": "anthropic", "model": "claude-test",
                "api_key": "beta-provider-secret",
            })).status_code == 200
            assert (await client.put("/manage/providers/broken", headers=beta, json={
                **valid_provider, "provider": "deepseek", "model": "b-disabled",
                "api_key": "beta-secondary-secret", "output_micros_per_token": "0",
            })).status_code == 200
            alpha_client = auth(alpha_key["key"])
            beta_client = auth(beta_key["key"])
            assert (await client.get("/manage/workspace", headers=alpha_client)).status_code == 401
            assert (await client.get("/ops/summary", headers=beta)).status_code == 401
            assert (await client.delete(f"/manage/keys/{alpha_key['id']}", headers=beta)).status_code == 404
            assert (await client.put("/manage/providers/proxy", headers=alpha,
                                    json={**valid_provider, "base_url": "http://127.0.0.1"})).status_code == 422
            chat = {"model": "auto", "max_tokens": 32, "messages": [
                {"role": "system", "content": "Respond briefly."}, {"role": "user", "content": "What is routing?"},
            ]}
            preview = await client.post("/v1/route", headers=alpha_client, json=chat)
            assert [item["id"] for item in preview.json()["candidates"]] == ["same-id"]
            code_request = {**chat, "messages": [{"role": "user", "content": "Debug this Python function."}]}
            code_preview = await client.post("/v1/route", headers={
                **alpha_client, "X-Router-Quality-Floor": ".8",
            }, json=code_request)
            assert code_preview.json()["selected"] == "same-id"
            assert code_preview.json()["candidates"][0]["quality"] == .92
            response = await client.post("/v1/chat/completions", headers=alpha_client, json=chat)
            assert response.json()["choices"][0]["message"]["content"] == "alpha-model"
            response = await client.post("/v1/chat/completions", headers=beta_client, json=chat)
            assert response.status_code == 200, response.json()
            assert response.json()["choices"][0]["message"]["content"] == "Claude response"
            assert response.json()["usage"]["prompt_tokens"] == 11
            assert calls == [("/v1/chat/completions", "Bearer alpha-provider-secret"),
                             ("/v1/chat/completions", "Bearer beta-secondary-secret"),
                             ("/v1/messages", "beta-provider-secret")]
            alpha_info = await client.get("/manage/workspace", headers=alpha)
            assert alpha_info.json()["budget"]["spent_usd_micros"] == 12
            assert "alpha-provider-secret" not in alpha_info.text
            assert alpha_key["key"] not in alpha_info.text
            stored = await store.pool.fetchval("SELECT credential FROM router_workspace_provider WHERE id='broken'")
            assert b"beta-secondary-secret" not in stored
            beta_info = (await client.get("/manage/workspace", headers=beta)).json()
            assert cipher.decrypt(stored) == credential_scope(UUID(beta_info["id"]), "broken") + b"beta-secondary-secret"
            assert beta_info["budget"]["spent_usd_micros"] == 15
            assert beta_info["budget"]["reserved_usd_micros"] == 256
            assert (await client.post("/v1/chat/completions", headers=beta | {"X-Router-Privacy": "local-only"},
                                      json=chat)).status_code == 401
            assert (await client.post("/v1/chat/completions", headers=beta_client | {"X-Router-Privacy": "local-only"},
                                      json=chat)).status_code == 409
            await store.pool.execute("UPDATE router_workspace SET limit_micros=271 WHERE id=$1", UUID(beta_info["id"]))
            before = (await store.summary())["budget"]
            denied = await client.post("/v1/chat/completions", headers=beta_client, json=chat)
            assert denied.status_code == 429
            assert denied.json()["error"]["code"] == "workspace_budget_exhausted"
            assert (await store.summary())["budget"] == before
            rotated = await client.post(f"/ops/workspaces/{beta_info['id']}/rotate-management-key",
                                        headers=auth("administrator-key"))
            assert rotated.status_code == 200
            assert (await client.get("/manage/workspace", headers=beta)).status_code == 401
            assert (await client.get("/manage/workspace", headers=auth(rotated.json()["management_key"]))).status_code == 200
            assert (await client.get("/v1/models", headers=beta_client)).status_code == 200
            assert (await client.delete("/manage/providers/same-id", headers=alpha)).status_code == 204
            assert (await client.post("/v1/route", headers=alpha_client, json=chat)).json()["candidates"] == []
            assert (await client.delete(f"/manage/keys/{alpha_key['id']}", headers=alpha)).status_code == 204
            assert (await client.get("/v1/models", headers=alpha_client)).status_code == 401


async def test_workspace_calibration_selects_cheapest_adequate_connection(ledger):
    import json
    from contextlib import asynccontextmanager

    from cryptography.fernet import Fernet

    from app.workspaces import Workspaces

    store, _ = ledger
    calls = []
    started, release = asyncio.Event(), asyncio.Event()

    async def provider(request):
        payload = json.loads(request.content)
        number = int(payload["messages"][0]["content"].split()[1])
        model = payload["model"]
        calls.append(model)
        if number == 91:
            started.set()
            await release.wait()
        correct = model == "premium" or (model == "adequate" and number != 4) or number == 1
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "A" if correct else "B"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 8, "completion_tokens": 2},
        })

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as upstream:
            settings = Settings(deployments=(), budget_usd_micros=1500)
            base = Router(settings, store, upstream, {})
            app.state.router = base
            app.state.api_key = b"Bearer bootstrap"
            app.state.operator_key = b"Bearer administrator"
            app.state.workspaces = Workspaces(base, Fernet(Fernet.generate_key()), {"openai": "https://fixture/v1"})
            yield

    app = create_app(lifespan)
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://app",
    ) as client:
        async def create_workspace(name):
            response = await client.post("/ops/workspaces", headers={"Authorization": "Bearer administrator"},
                                         json={"name": name, "budget_usd_micros": 1500})
            return {"Authorization": "Bearer " + response.json()["management_key"]}

        manager = await create_workspace("Calibration owner")
        other = await create_workspace("Independent workspace")
        key = (await client.post("/manage/keys", headers=manager, json={"label": "test"})).json()["key"]
        auth = {"Authorization": "Bearer " + key}
        prices = {"cheap": ".1", "adequate": ".2", "premium": ".3"}

        async def save_provider(id, headers=manager):
            response = await client.put(f"/manage/providers/{id}", headers=headers, json={
                "model": id, "provider": "openai", "api_key": "fixture-private-provider-key", "context_tokens": 256,
                "max_output_tokens": 64, "latency_ms": 100, "quality": 0.99,
                "input_micros_per_token": prices[id], "output_micros_per_token": prices[id],
            })
            assert response.status_code == 200

        for id in prices:
            await save_provider(id)
        await save_provider("adequate", other)

        def batch(numbers):
            return {"cases": [{"prompt": f"Calculate {n} and check the edge cases. Reply with A.", "answer": "A"}
                              for n in numbers], "max_cost_usd_micros": 400}

        cases = batch(range(1, 5))
        before = f"/manage/providers/adequate/calibrations/{uuid4()}"
        assert (await client.put(before, headers=auth, json=cases)).status_code == 401
        denied = await client.put(before, headers=manager, json=cases | {"max_cost_usd_micros": 1})
        assert denied.status_code == 409 and denied.json()["error"]["code"] == "calibration_cost_cap"
        assert not calls
        for id, correct in zip(prices, (1, 3, 4), strict=True):
            url = f"/manage/providers/{id}/calibrations/{uuid4()}"
            response = await client.put(url, headers=manager, json=cases)
            assert response.status_code == 200, response.text
            record = response.json()
            assert (record["status"], record["correct"], record["samples"]) == ("completed", correct, 4)
            assert len(record["request_ids"]) == 4
            assert "check the edge cases" not in response.text and "fixture-private-provider-key" not in response.text
            assert (await client.put(url, headers=manager, json=cases)).json() == record
            assert (await client.get(url, headers=manager)).json() == record
            assert (await client.get(url, headers=other)).status_code == 404
            assert (await client.put(url, headers=manager, json=cases | {"max_cost_usd_micros": 401})).status_code == 409

        prompt = {"model": "auto", "max_tokens": 16, "messages": [
            {"role": "user", "content": "Calculate 5 and check the edge cases. Reply with A."},
        ]}
        assert calls == ["cheap"] * 4 + ["adequate"] * 4 + ["premium"] * 4
        floor = auth | {"X-Router-Mode": "auto", "X-Router-Quality-Floor": ".75"}
        preview = (await client.post("/v1/route", headers=floor, json=prompt)).json()
        assert preview["target_quality"] == .8 and preview["selected"] == "adequate"
        assert {c["id"]: (c["evidence"], c["reject"]) for c in preview["candidates"]} == {
            "cheap": ("workspace_calibration", "quality"),
            "adequate": ("workspace_calibration", None), "premium": ("workspace_calibration", None),
        }
        assert (await client.post("/v1/chat/completions", headers=floor, json=prompt)).json()["model"] == "adequate"
        budget = auth | {"X-Router-Mode": "budget"}
        assert (await client.post("/v1/chat/completions", headers=budget, json=prompt)).json()["model"] == "cheap"
        assert (await client.get("/manage/workspace", headers=other)).json()["providers"][0]["calibration"] == {}

        stale_url = f"/manage/providers/adequate/calibrations/{uuid4()}"
        stale_batch = batch(range(91, 95))
        in_flight = asyncio.create_task(client.put(stale_url, headers=manager, json=stale_batch))
        try:
            await asyncio.wait_for(started.wait(), 3)
            assert (await client.put(stale_url, headers=manager, json=stale_batch)).json()["status"] == "running"
            assert (await client.put(before, headers=manager, json=cases)).status_code == 409
            await save_provider("adequate")
        finally:
            release.set()
            stale = (await in_flight).json()
        assert (stale["status"], stale["error"], stale["samples"]) == ("failed", "calibration_connection_changed", 1)
        assert calls[-1] == "adequate" and len(calls) == 15
        workspace = (await client.get("/manage/workspace", headers=manager)).json()
        profiles = {p["id"]: p["calibration"] for p in workspace["providers"]}
        assert profiles["adequate"] == {} and profiles["premium"]["math"]["correct"] == 4
        assert workspace["budget"]["spent_usd_micros"] == 29
        assert workspace["budget"]["reserved_usd_micros"] == 0
