"""Build task-level routing priors from exact benchmarked model identities."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import statistics
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

from routing_model import TASKS
from scripts.datasets import PINNED, load_examples, sha256, write_json

HF_REPO = "open-llm-leaderboard/contents"
HF_REVISION = "9c09a7cae43334062a82cb164f2ef255013dafa2"
HF_SHA256 = "f13a7061e63133bc8745d89f8c7a56148584940ede22d3b27e21cad1e078dca5"
HF_SIZE = 1_109_997
HF_SOURCE = f"https://huggingface.co/datasets/{HF_REPO}/tree/{HF_REVISION}"
HF_FILE = f"https://huggingface.co/datasets/{HF_REPO}/resolve/{HF_REVISION}/data/train-00000-of-00001.parquet"
HF_TASKS = {"general": "MMLU-PRO Raw", "math": "MATH Lvl 5 Raw", "reasoning": "BBH Raw"}
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,199}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
CSV_REQUIRED = {"model_id", "task", "score", "source", "benchmark", "revision", "metric"}


def _label(value: object, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f"invalid {field}")
    return value


def _add(models: dict, model_id: str, task: str, score: float, **evidence) -> None:
    if not MODEL_ID.fullmatch(model_id):
        raise ValueError(f"invalid exact model ID: {model_id!r}")
    if task not in TASKS or type(score) not in (float, int) or not math.isfinite(score) or not 0 <= score <= 1:
        raise ValueError(f"invalid score or task for {model_id}: {task!r}")
    if not evidence.keys() <= {"source", "benchmark", "revision", "metric", "sample_count"}:
        raise ValueError("unrecognized benchmark evidence fields")
    _label(evidence.get("source"), "source", 300)
    for field in ("benchmark", "revision", "metric"):
        _label(evidence.get(field), field, 120)
    if "sample_count" in evidence:
        count = evidence["sample_count"]
        if type(count) is not int or count < 1:
            raise ValueError(f"invalid sample count for {model_id}/{task}")
    tasks = models.setdefault(model_id, {"tasks": {}})["tasks"]
    if task in tasks:
        raise ValueError(f"duplicate benchmark evidence for {model_id}/{task}")
    tasks[task] = {"score": score, **evidence}


def from_csv(path: Path) -> dict:
    models: dict = {}
    with path.open(newline="", encoding="utf-8-sig") as file:
        csv_rows = csv.DictReader(file)
        fields = csv_rows.fieldnames or []
        if not CSV_REQUIRED <= set(fields) or len(set(fields)) != len(fields):
            raise ValueError(f"CSV requires distinct columns including {', '.join(sorted(CSV_REQUIRED))}")
        for row in csv_rows:
            try:
                if None in row or any(row.get(field) is None for field in CSV_REQUIRED):
                    raise ValueError("CSV record has the wrong number of fields")
                values = {field: row[field].strip() for field in ("source", "benchmark", "revision", "metric")}
                if row.get("sample_count"):
                    values["sample_count"] = int(row["sample_count"])
                _add(models, row["model_id"].strip(), row["task"].strip(), float(row["score"]), **values)
            except ValueError as exc:
                raise ValueError(f"{path}:{csv_rows.line_num}: {exc}") from exc
    return models


def from_routerbench(path: Path) -> dict:
    repo, revision, _, digest, _ = PINNED["routerbench"]
    manifest_path = path.with_suffix(path.suffix + ".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected = {
        "benchmark": "routerbench", "source_repository": repo, "source_revision": revision,
        "source_sha256": digest, "normalized_sha256": sha256(path),
    }
    if any(manifest.get(key) != value for key, value in expected.items()):
        raise ValueError("RouterBench normalization manifest does not match the pinned release and JSONL")
    rows, pool = load_examples(path)
    mapping = manifest.get("model_mapping")
    if not isinstance(mapping, dict) or set(mapping.values()) != set(pool) or len(mapping) != len(pool):
        raise ValueError("RouterBench normalization manifest has incomplete model identities")
    scores: dict[tuple[str, str], list[float]] = defaultdict(list)
    families = {"grade-school-math": "GSM8K", "mbpp": "MBPP"}
    for row in rows:
        benchmark = "MMLU" if row.family.startswith("mmlu-") else families.get(row.family)
        if benchmark:
            for model, outcome in row.outcomes.items():
                scores[model, benchmark].append(outcome.score)
    models: dict = {}
    tasks = {"MMLU": "general", "GSM8K": "math", "MBPP": "code"}
    for model, alias in mapping.items():
        for benchmark, task in tasks.items():
            if values := scores.get((alias, benchmark)):
                _add(models, model, task, round(statistics.fmean(values), 6),
                     source=f"https://huggingface.co/datasets/{repo}/tree/{revision}",
                     benchmark=f"RouterBench 0-shot {benchmark}", revision=revision,
                     metric="sample-weighted mean native score", sample_count=len(values))
    return models


def _hf_rows(path: Path | None) -> list[dict]:
    if path:
        with path.open("rb") as file:
            raw = file.read(HF_SIZE + 1)
    else:
        with urlopen(HF_FILE, timeout=30) as response:
            raw = response.read(HF_SIZE + 1)
    if len(raw) != HF_SIZE or hashlib.sha256(raw).hexdigest() != HF_SHA256:
        raise ValueError("Hugging Face leaderboard table does not match the pinned file")
    try:
        import pyarrow.parquet as parquet
    except ImportError as exc:
        raise ValueError("run with 'uv run --with pyarrow==19.0.1 python -m scripts.benchmarks …'") from exc
    columns = ["fullname", "Model sha", "Precision", "Flagged", *HF_TASKS.values()]
    return parquet.ParquetFile(io.BytesIO(raw)).read(columns=columns, use_threads=False).to_pylist()


def from_hf(rows: list[dict], selections: list[str], precision: str) -> tuple[dict, dict]:
    models: dict = {}
    identities: dict = {}
    for selection in selections:
        source, separator, provider = selection.partition("=")
        model, at_sign, revision = source.rpartition("@")
        if not at_sign or not MODEL_ID.fullmatch(model) or not COMMIT.fullmatch(revision):
            raise ValueError("use --model 'HF_OWNER/NAME@MODEL_SHA' or 'HF_OWNER/NAME@MODEL_SHA=EXACT_PROVIDER_ID'")
        matches = [
            row for row in rows
            if not row["Flagged"] and (row["fullname"], row["Model sha"], row["Precision"]) == (model, revision, precision)
        ]
        if len(matches) != 1:
            raise ValueError(f"expected one unflagged leaderboard row for {source} at {precision}, got {len(matches)}")
        row = matches[0]
        provider_id = provider if separator else model
        if provider_id in identities:
            raise ValueError(f"duplicate leaderboard model mapping for {provider_id}")
        identities[provider_id] = {"hugging_face_id": model, "model_sha": revision, "precision": precision}
        for task, column in HF_TASKS.items():
            result = row[column]
            if type(result) in (int, float) and math.isfinite(result) and 0 <= result <= 1:
                _add(models, provider_id, task, round(result, 6),
                     source=HF_SOURCE, benchmark=f"HF Open LLM Leaderboard v2 {column.removesuffix(' Raw')}",
                     revision=HF_REVISION, metric=column)
        if provider_id not in models:
            raise ValueError(f"no supported benchmark scores for {source} at {precision}")
    return models, identities


def merge(paths: list[Path]) -> dict:
    models: dict = {}
    for path in paths:
        catalog = json.loads(path.read_text(encoding="utf-8"))
        if catalog.get("version") != 1 or not isinstance(catalog.get("models"), dict):
            raise ValueError(f"invalid version 1 catalog: {path}")
        for model, record in catalog["models"].items():
            for task, raw in record["tasks"].items():
                score = raw["score"]
                _add(models, model, task, score, **{field: value for field, value in raw.items() if field != "score"})
    return models


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    custom = commands.add_parser("csv", help="validate and import a normalized 0–1 CSV")
    custom.add_argument("--input", type=Path, required=True)
    router = commands.add_parser("routerbench", help="aggregate task-specific priors from normalized RouterBench")
    router.add_argument("--dataset", type=Path, required=True)
    hf = commands.add_parser("hf", help="build from the pinned Hugging Face leaderboard parquet")
    inventory = commands.add_parser("hf-inventory", help="list exact Hugging Face model revisions and precisions")
    for command in (hf, inventory):
        command.add_argument("--input", type=Path, help="use a predownloaded copy of the exact pinned parquet")
    hf.add_argument("--precision", default="bfloat16")
    hf.add_argument("--model", action="append", required=True)
    inventory.add_argument("--contains", required=True, help="filter model names for inspection")
    combine = commands.add_parser("merge", help="combine catalogs with disjoint model/task pairs")
    combine.add_argument("--input", type=Path, action="append", required=True)
    for command in (custom, router, hf, combine):
        command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        inventory_manifest = None
        if args.command == "csv":
            models = from_csv(args.input)
        elif args.command == "routerbench":
            models = from_routerbench(args.dataset)
        elif args.command == "merge":
            models = merge(args.input)
        else:
            rows = _hf_rows(args.input)
            if args.command == "hf-inventory":
                entries = {
                    (row["fullname"], row["Model sha"], row["Precision"]) for row in rows
                    if row["fullname"] and row["Model sha"] and row["Precision"] and not row["Flagged"]
                    and args.contains.casefold() in row["fullname"].casefold()
                }
                print(json.dumps([{"model": name, "model_sha": sha, "precision": precision}
                                  for name, sha, precision in sorted(entries)], indent=2))
                return
            models, identities = from_hf(rows, args.model, args.precision)
            inventory_manifest = {"source": HF_SOURCE, "revision": HF_REVISION, "source_sha256": HF_SHA256,
                                  "runtime_model_identities": identities}
        if not models:
            raise ValueError("no usable benchmark evidence")
        write_json(args.output, {"version": 1, "models": models})
        if inventory_manifest is not None:
            inventory_manifest["catalog_sha256"] = sha256(args.output)
            write_json(args.output.with_suffix(args.output.suffix + ".manifest.json"), inventory_manifest)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(f"Wrote priors for {len(models)} exact model IDs to {args.output}")


if __name__ == "__main__":
    main()
