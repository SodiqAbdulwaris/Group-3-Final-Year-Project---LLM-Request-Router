from app.config import Deployment, Settings
from app.contracts import ChatRequest
from app.routing.benchmarks import BenchmarkCatalog
from app.routing.selector import Candidate, Policy, analyse, choose_order, demand, rank


def deployment(id, rate):
    return Deployment(
        id=id, model=f"benchmark-{id}", kind="local", base_url="http://localhost:8000/v1",
        context_tokens=2048, max_output_tokens=256, latency_ms=100,
        input_micros_per_token=rate, output_micros_per_token=rate,
    )


def test_auto_conserves_budget_on_quick_requests_and_escalates_complex_work():
    small, large = deployment("small", "0.1"), deployment("large", "1")
    settings = Settings(deployments=(small, large), budget_usd_micros=20_000)
    catalog = BenchmarkCatalog.model_validate({
        "version": 1, "models": {
            d.model: {"tasks": {task: {"score": .78 if task == "general" and d == small else score, "source": "fixture paper", "benchmark": "fixture", "metric": "acc"}
                                for task in ("general", "code", "math")}}
            for d, score in ((small, .6), (large, .9))
        },
    })

    def ordering(prompt, mode, cap=10_000):
        body = ChatRequest(model="auto", messages=({"role": "user", "content": prompt},), max_tokens=64)
        _, task, tokens = analyse(body)
        difficulty, target = demand(body, task, tokens)
        availability = {key: (True, 100) for key in (small.id, large.id)}
        _, eligible = rank(settings, body, Policy(False, 1_000, cap, 0, mode), task, tokens, {}, availability,
                           1_000, cap, set(), catalog, target)
        return difficulty, eligible

    assert ordering("Hello", "auto")[1][0].id == "small"
    assert ordering("Calculate 2+2", "auto")[0] == "quick"
    difficulty, eligible = ordering("Debug this Python function and explain the edge cases", "auto")
    assert difficulty == "complex"
    assert eligible[0].id == "large"
    assert eligible[0].evidence == "benchmark"
    assert ordering("Debug this Python function", "budget")[1][0].id == "small"
    assert ordering("Debug this Python function", "auto", cap=300)[1][0].id == "small"
    assert catalog.lookup("benchmark-large-unpinned", "code") is None
    assert catalog.lookup("benchmark-large", "extraction") is None


def test_difficulty_uses_the_same_user_message_as_task_classification():
    request = ChatRequest(model="auto", messages=(
        {"role": "user", "content": "Debug this Python function."},
        {"role": "assistant", "content": "Sure."},
    ))
    _, task, tokens = analyse(request)
    assert task == "code"
    assert demand(request, task, tokens) == ("complex", .80)


def test_equal_cost_and_latency_use_stable_id_across_benchmark_scales():
    candidates = [
        Candidate("z-model", None, .95, "benchmark", 10, 20, 100, quality_scale="benchmark:easy"),
        Candidate("a-model", None, .40, "benchmark", 10, 20, 100, quality_scale="benchmark:hard"),
    ]
    for mode in ("auto", "budget"):
        ordered = choose_order(candidates, Policy(False, 1_000, 100, 0, mode), .65)
        assert [candidate.id for candidate in ordered] == ["a-model", "z-model"]


def test_equal_cost_and_latency_prefer_higher_quality_on_same_scale():
    candidates = [
        Candidate("a-model", None, .80, "benchmark", 10, 20, 100, quality_scale="benchmark:same"),
        Candidate("z-model", None, .85, "benchmark", 10, 20, 100, quality_scale="benchmark:same"),
    ]
    for mode in ("auto", "budget"):
        ordered = choose_order(candidates, Policy(False, 1_000, 100, 0, mode), .65)
        assert [candidate.id for candidate in ordered] == ["z-model", "a-model"]
