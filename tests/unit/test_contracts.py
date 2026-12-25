from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.config import Deployment, Settings
from app.contracts import ChatRequest
from app.execution.health import Health
from app.routing.selector import Policy, analyse, cost, rank

DEFAULTS = dict(kind="local", base_url="http://localhost:11434/v1", model="alpha",
                context_tokens=4096, latency_ms=300, input_micros_per_token=Decimal("0.05"),
                output_micros_per_token=Decimal("0.5"), quality={"reasoning": 0.75})


def deployment(name, **kwargs):
    return Deployment(id=name, **(DEFAULTS | kwargs))


def test_gateway_rejects_untrusted_url_and_hosted_http():
    with pytest.raises(ValidationError):
        deployment("hosted", kind="hosted", api_key_env="KEY")
    with pytest.raises(ValidationError):
        deployment("local", base_url="http://user:password@localhost:11434/v1")
    with pytest.raises(ValidationError):
        Settings(budget_usd_micros=0, deployments=(deployment("local"), deployment("local")))


def test_rank_filters_then_ranks():
    local = deployment("local")
    hosted = deployment("hosted", kind="hosted", base_url="https://example.net/v1", api_key_env="KEY")
    fast = deployment("fast", input_micros_per_token=0, output_micros_per_token=0, latency_ms=20, quality={})
    settings = Settings(budget_usd_micros=10_000, deployments=(fast, local, hosted))
    request = ChatRequest(model="auto", messages=({"role": "user", "content": "Compare the results."},))
    _, task, tokens = analyse(request)
    assert task == "reasoning"
    decision, eligible = rank(settings, request, Policy(True, 1000, 1000, .7), task, tokens, {},
                              {"local": (True, 300), "hosted": (True, 10), "fast": (True, 20)}, 1000, 1000, set())
    assert [c.reject for c in decision] == ["insufficient_evidence", None, "privacy"]
    assert [c.id for c in eligible] == ["local"]
    assert cost(local, 1, 1) == 1
    assert eligible[0].reserve_usd_micros > eligible[0].estimated_cost_usd_micros


def test_breaker_half_open_single_probe_and_stale_completions(monkeypatch):
    monkeypatch.setattr("app.execution.health.monotonic", lambda: 1)
    health = Health(1, 5, 3)
    failed, stale = health.acquire(), health.acquire()
    health.release(failed, False)
    assert health.state == "open"
    assert health.acquire() is None
    health.release(stale, True)
    assert health.state == "open"
    monkeypatch.setattr("app.execution.health.monotonic", lambda: 7)
    assert health.state == "half-open"
    probe = health.acquire()
    assert health.acquire() is None
    health.release(probe, True, elapsed_ms=300)
    assert health.state == "closed"
    assert health.latency_ms == 300
