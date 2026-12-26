import json
from argparse import Namespace
from dataclasses import replace

import pytest

from routing_model import Predictor, classify
from scripts.datasets import fixture, load_examples, sha256
from scripts.replay import replay
from scripts.train import grouped_split, train


def test_training_and_replay_are_reproducible(tmp_path):
    inputs = tmp_path / "fixture.jsonl"
    output = tmp_path / "evidence"
    fixture(inputs, 120)
    options = Namespace(
        dataset=inputs, output_dir=output, seed=42, epochs=2, pass_score=0.5,
        index_size=24, quality_floor=0.6, cost_cap_usd_micros=180, deadline_ms=110,
        tune_floor=False, max_validation_quality_drop=0.02,
    )
    manifest = train(options)
    assert manifest == train(options)
    artifacts = output / "predictor.json"
    model = Predictor.load(artifacts)
    assert model.revision == sha256(artifacts)
    assert classify("Prove the result.") == "reasoning"
    scores = model.predict("Debug a Python function.")
    assert scores.keys() == set(manifest["pool"])
    assert all(0 <= probability <= 1 for probability in scores.values())
    assert "Debug the search function" not in artifacts.read_text()
    measured = replay(inputs, output, 100)
    assert measured == replay(inputs, output, 100)
    assert measured["eligible_model_estimates"] == ["local", "balanced"]
    assert measured["arms"]["predictor"]["offered"] == 18
    assert measured["calibration_all_aligned_candidates"]["predictor"]["brier"] >= 0
    with artifacts.open("a") as stream:
        stream.write("\n")
    with pytest.raises(ValueError, match="artifact changed"):
        replay(inputs, output, 100)


def test_grouping_prevents_prompt_duplicate_leakage(tmp_path):
    path = tmp_path / "fixture.jsonl"
    fixture(path, 120)
    rows, _ = load_examples(path)
    source = rows[0]
    duplicate = replace(rows[1], prompt=source.prompt.upper() + " ")
    rows[1] = duplicate
    splits = grouped_split(rows, 42)
    component = next(group for groups in splits.values() for group in groups if source in group)
    assert duplicate in component
    assert any(row.group == duplicate.group and row.id != duplicate.id for row in component)


def test_dataset_rejects_unaligned_outcomes(tmp_path):
    path = tmp_path / "fixture.jsonl"
    fixture(path, 60)
    lines = path.read_text().splitlines()
    partial = json.loads(lines[-1])
    partial["outcomes"].pop("premium")
    lines[-1] = json.dumps(partial)
    path.write_text("\n".join(lines))
    with pytest.raises(ValueError, match="aligned model pool"):
        load_examples(path)


def test_training_refuses_a_fixed_reference_that_the_caps_exclude(tmp_path):
    inputs = tmp_path / "fixture.jsonl"
    fixture(inputs, 120)
    options = Namespace(
        dataset=inputs, output_dir=tmp_path / "evidence", seed=42, epochs=2, pass_score=0.5,
        index_size=24, quality_floor=0.6, cost_cap_usd_micros=60, deadline_ms=None,
        tune_floor=False, max_validation_quality_drop=0.02,
    )
    with pytest.raises(ValueError, match="reference is ineligible"):
        train(options)
