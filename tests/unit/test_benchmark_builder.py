import json
from pathlib import Path

import pytest

from app.routing.benchmarks import BenchmarkCatalog
from scripts.benchmarks import from_csv, from_hf
from scripts.datasets import sha256, write_json


def test_published_catalog_matches_exact_manifest():
    path = Path("app/routing/benchmark_catalog.json")
    manifest = json.loads(Path("docs/benchmark-example-manifest.json").read_text())
    catalog, revision = BenchmarkCatalog.load(path)
    assert revision == manifest["catalog_sha256"] == sha256(path)
    assert catalog.models.keys() == manifest["runtime_model_identities"].keys()
    assert catalog.lookup("Qwen/Qwen2.5-3B-Instruct", "general").score == 0.325465
    assert catalog.lookup("qwen2.5:3b", "general") is None


def test_csv_catalog_requires_real_numeric_scores_and_unique_pairs(tmp_path):
    source = tmp_path / "metrics.csv"
    header = "model_id,task,score,source,benchmark,revision,metric,sample_count\n"
    example = "example-a,code,0.8,Team report,Evaluation,run-1,Exact match,20\n"
    source.write_text(header + example)
    converted = tmp_path / "catalog.json"
    write_json(converted, {"version": 1, "models": from_csv(source)})
    assert b"\r\n" not in converted.read_bytes()
    catalog, _ = BenchmarkCatalog.load(converted)
    assert catalog.lookup("example-a", "code").sample_count == 20
    source.write_text(header + example * 2)
    with pytest.raises(ValueError, match="duplicate benchmark evidence"):
        from_csv(source)
    source.write_text(header + example.replace("0.8", "NaN"))
    with pytest.raises(ValueError, match="invalid score"):
        from_csv(source)


def test_hf_matches_identity_revision_precision_and_available_tasks():
    checkpoint = "1" * 40
    row = {
        "fullname": "owner/model", "Model sha": checkpoint, "Precision": "bfloat16", "Flagged": False,
        "MMLU-PRO Raw": 0.3, "MATH Lvl 5 Raw": None, "BBH Raw": 0.4,
    }
    catalog, manifest = from_hf([row], [f"owner/model@{checkpoint}=example-a"], "bfloat16")
    assert set(catalog["example-a"]["tasks"]) == {"general", "reasoning"}
    assert manifest["example-a"]["model_sha"] == checkpoint
    with pytest.raises(ValueError, match="expected one unflagged leaderboard row"):
        from_hf([row], [f"owner/model@{checkpoint}"], "float16")
