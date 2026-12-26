import asyncio
from uuid import uuid4

import httpx
import pytest

from app.adapters.client import ProviderPools
from app.adapters.openai import ProviderFailure, anthropic_result, complete
from app.config import Deployment, Settings
from app.contracts import ChatRequest
from app.routing.selector import Policy, rank


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def deployment():
    return Deployment(id="test", kind="hosted", base_url="https://example.test/v1", api_key_env="KEY",
                      model="pinned-model", context_tokens=2048, input_micros_per_token="0.2",
                      output_micros_per_token="0.6", latency_ms=100, json_mode=True)


@pytest.fixture
def body():
    return ChatRequest(model="auto", messages=[{"role": "user", "content": "Use JSON."}],
                       response_format={"type": "json_object"})


@pytest.mark.anyio
async def test_malformed_json_is_an_uncertain_provider_failure(deployment, body):
    def response(request):
        assert request.headers["authorization"] == "Bearer provider-secret"
        assert request.headers["x-client-request-id"]
        return httpx.Response(200, headers={"X-Request-ID": "provider-id"}, json={
            "choices": [{"message": {"content": "[]"}, "finish_reason": "stop"}],
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
        with pytest.raises(ProviderFailure) as exc:
            await complete(client, deployment, "provider-secret", body, uuid4())
    assert exc.value.code == "invalid_provider_response"
    assert exc.value.charged and exc.value.retry
    assert exc.value.upstream_request_id == "provider-id"


@pytest.mark.anyio
async def test_provider_rejection_does_not_retry(deployment, body):
    transport = httpx.MockTransport(lambda request: httpx.Response(400, text="private"))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(ProviderFailure) as exc:
            await complete(client, deployment, "key", body, uuid4())
    assert exc.value.code == "provider_rejected"
    assert not exc.value.retry
    assert not exc.value.charged
    assert "private" not in str(exc.value)


@pytest.mark.anyio
async def test_cancelled_provider_stream_returns_its_pool_slot():
    entered = asyncio.Event()

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as client:
        pools = ProviderPools([(client, 1)])

        async def hold_stream():
            async with pools.stream("GET", "https://example.test"):
                entered.set()
                await asyncio.Future()

        task = asyncio.create_task(hold_stream())
        try:
            await asyncio.wait_for(entered.wait(), timeout=2)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

        async with asyncio.timeout(2):
            async with pools.stream("GET", "https://example.test") as response:
                assert response.status_code == 200


@pytest.mark.anyio
async def test_deeply_nested_provider_json_is_a_provider_failure(deployment, body):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"[" * 200_000))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(ProviderFailure) as exc:
            await complete(client, deployment, "key", body, uuid4())
    assert exc.value.code == "invalid_provider_response" and exc.value.charged


def test_anthropic_context_window_stop_is_a_length_stop():
    result = anthropic_result({"stop_reason": "model_context_window_exceeded",
                               "content": [{"type": "text", "text": "partial"}]})
    assert result["choices"][0]["finish_reason"] == "length"


def test_anthropic_is_not_offered_a_system_only_conversation(deployment):
    claude = deployment.model_copy(update={"protocol": "anthropic", "json_mode": False})
    request = ChatRequest(model="auto", messages=[{"role": "system", "content": "Be brief."}])
    candidates, eligible = rank(Settings(deployments=(claude,), budget_usd_micros=10_000), request,
                                Policy(False, 1000, 10_000, 0), "general", 20, {}, {"test": (True, 100)},
                                1000, 10_000, set())
    assert candidates[0].reject == "capability" and not eligible
