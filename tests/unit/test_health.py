from app.execution import health
from app.execution.health import Health


def test_one_slow_answer_cannot_exclude_a_model_for_good(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(health, "monotonic", lambda: now[0])
    state = Health(threshold=3, cooldown=30, capacity=1)

    state.release(state.acquire(), True, 45_000)  # a cold start
    assert state.latency_ms == 45_000
    now[0] += 31
    assert state.latency_ms is None  # stale, so the configured latency applies again

    state.release(state.acquire(), True, 500)
    assert state.latency_ms == 500  # not averaged with the stale sample
