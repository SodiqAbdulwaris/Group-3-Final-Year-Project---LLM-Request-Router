import asyncio
import json

import httpx
import pytest

from scripts.stress_gateway import run_stage

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_stress_stops_sending_after_a_timeout():
    attempts = 0

    def handler(request):
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("fixture timeout", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        report = await run_stage([client], ["http://127.0.0.1/chat"], {}, 5, 1, 1, 0, 2, set())

    assert attempts == report["attempted"] == 1
    assert report["responses"] == {"ReadTimeout": 1}
    assert report["stop_reason"] == "transport_failure"


async def test_stress_detects_duplicate_ids_across_stages():
    def handler(request):
        return httpx.Response(200, headers={"X-Request-ID": "fixture-id"}, json={
            "model": "fixture-model", "choices": [{"message": {"content": "ok"}}],
        })

    seen_ids = set()
    url = "http://127.0.0.1/chat"
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        first = await run_stage([client], [url], {}, 1, 1, 1, 0, 2, seen_ids)
        second = await run_stage([client], [url], {}, 1, 1, 1, 0, 2, seen_ids)

    assert first["duplicate_response_ids"] == 0
    assert second["duplicate_response_ids"] == 1
    assert second["responses_by_gateway"] == {url: {"200": 1}}


async def test_stress_cancels_other_lanes_after_an_unexpected_failure():
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def handler(request):
        if request.url.path == "/failure":
            await started.wait()
            raise RuntimeError("fixture failure")
        started.set()
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    urls = ["http://127.0.0.1/failure", "http://127.0.0.1/wait"]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ExceptionGroup):
            await run_stage([client], urls, {}, 2, 2, 2, 0, 2, set())

    assert stopped.is_set()


async def test_stress_uses_the_requested_workload_and_counts_known_token_usage():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, headers={"X-Request-ID": str(len(sent))}, json={
            "model": "local-fixture", "choices": [{"message": {"content": "answer"}}],
            "usage": {"completion_tokens": 48 if len(sent) == 1 else True},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        report = await run_stage([client], ["http://127.0.0.1/chat"], {}, 2, 1, 1, 0, 2, set(),
                                 prompts=("first task", "second task"), output_tokens=64, temperature=0)

    assert [(body["messages"][0]["content"], body["max_tokens"], body["temperature"]) for body in sent] == [
        ("first task", 64, 0), ("second task", 64, 0),
    ]
    assert report["successful_models"] == {"local-fixture": 2}
    assert report["completion_usage_samples"] == 1
    assert report["completion_tokens_per_second"] > 0


async def test_stress_keeps_fixture_defaults_and_counts_each_overload_response():
    replies = iter(((429, "router_busy"), (503, "deployment_unavailable"), (200, None)))

    def handler(request):
        assert json.loads(request.content) == {
            "model": "auto", "messages": [{"role": "user", "content": "load"}], "max_tokens": 16,
        }
        status, code = next(replies)
        body = {"error": {"code": code}} if code else {
            "model": "fixture-model", "choices": [{"message": {"content": "ok"}}],
        }
        return httpx.Response(status, headers={"X-Request-ID": str(status)}, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        report = await run_stage([client], ["http://127.0.0.1/chat"], {}, 3, 1, 1, 0, 2, set())

    assert report["responses"] == {"429 router_busy": 1, "503 deployment_unavailable": 1, "200": 1}
    assert report["successful_roundtrip"]["samples"] == 1
    assert report["overload_roundtrip"]["samples"] == 2
    assert report["stop_reason"] is None


async def test_stress_excludes_empty_and_filtered_completions_from_success_metrics():
    choices = iter(({}, {"message": {"content": "   "}},
                    {"message": {"content": None}, "finish_reason": "content_filter"},
                    {"message": {"content": "partial answer"}, "finish_reason": "content_filter"}))
    ids = iter(("missing", "blank", "filtered", "partial"))

    def handler(request):
        return httpx.Response(200, headers={"X-Request-ID": next(ids)}, json={
            "model": "fixture-model", "choices": [next(choices)], "usage": {"completion_tokens": 1},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        report = await run_stage([client], ["http://127.0.0.1/chat"], {}, 4, 1, 1, 0, 2, set())

    assert report["responses"] == {"200 empty_completion": 2, "200 content_filter": 2}
    assert report["successful_roundtrip"]["samples"] == 0
    assert report["completion_usage_samples"] == 0
    assert report["completion_tokens_per_second"] is None
