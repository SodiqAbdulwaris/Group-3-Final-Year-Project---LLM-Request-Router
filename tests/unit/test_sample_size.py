from scripts.calibration_sample_size import simulate

MODELS = [{"name": "dear", "input_rate": "3", "output_rate": "3"}, {"name": "cheap", "input_rate": "1", "output_rate": "1"}]
POOLS = {"math": list(range(10))}


def answers(cheap, dear):
    return {(name, i): value for name, value in (("cheap", cheap), ("dear", dear)) for i in range(10)}


def test_floor_picks_the_cheapest_adequate_model_and_compares_on_the_same_requests():
    out = simulate(MODELS, POOLS, answers(cheap=False, dear=True), floor=0.5, size=4, held=4, trials=5, seed=1)
    assert out == {"auto_correct": 1, "auto_answered": 1, "cheapest_same": 0, "cheapest_all": 0, "price_ratio": 3}


def test_nothing_adequate_is_a_refusal_not_a_fallback():
    out = simulate(MODELS, POOLS, answers(cheap=False, dear=False), floor=0.5, size=4, held=4, trials=5, seed=1)
    assert out["auto_answered"] == 0 and out["auto_correct"] is None and out["cheapest_all"] == 0
