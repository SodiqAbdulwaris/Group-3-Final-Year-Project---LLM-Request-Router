"""Acquire pinned benchmarks and convert aligned ground truth to JSONL."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import tarfile
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from pathlib import Path
from urllib.request import urlopen

PINNED = {
    "routerbench": (
        "withmartian/routerbench",
        "784021482c3f320c6619ed4b3bb3b41a21424fcb",
        "routerbench_0shot.pkl",
        "ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d",
        99_567_659,
    ),
    "llmrouterbench": (
        "NPULH/LLMRouterBench",
        "b95870f9e60c589e82f7972c91ffa8de9ca89f85",
        "bench-release.tar.gz",
        "b79f8cde1a6f029c2efa663a3a3b6f7748defb22341fe59f328cebef6648c8f1",
        1_283_503_080,
    ),
}
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,79}\Z")


@dataclass(frozen=True)
class Outcome:
    score: float
    cost_usd_micros: int
    latency_ms: int | None


@dataclass(frozen=True)
class Example:
    id: str
    group: str
    family: str
    prompt: str
    outcomes: dict[str, Outcome]


def sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_json(path: Path, value: object) -> None:
    _write(path, [json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"])


def write_jsonl(path: Path, rows) -> None:
    _write(path, (json.dumps(row, sort_keys=True, allow_nan=False) + "\n" for row in rows))


def _write(path: Path, lines) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", newline="\n", delete=False) as output:
            temp = Path(output.name)
            output.writelines(lines)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def download(benchmark: str, directory: Path) -> Path:
    repo, revision, filename, expected, size = PINNED[benchmark]
    directory.mkdir(parents=True, exist_ok=True)
    url = f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{filename}"
    destination = directory / filename
    if not destination.exists():
        temp = None
        try:
            print(f"Downloading {filename} ({size:,} bytes) to {destination}", flush=True)
            with tempfile.NamedTemporaryFile("wb", dir=directory, delete=False) as output:
                temp = Path(output.name)
                digest = hashlib.sha256()
                written = 0
                with urlopen(url, timeout=60) as response:
                    while chunk := response.read(1_048_576):
                        written += len(chunk)
                        if written > size:
                            raise ValueError(f"download exceeds the pinned size for {filename}")
                        output.write(chunk)
                        digest.update(chunk)
                if written != size or digest.hexdigest() != expected:
                    raise ValueError(f"incomplete download or checksum mismatch for {filename}")
            temp.replace(destination)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    elif destination.stat().st_size != size or sha256(destination) != expected:
        raise ValueError(f"{destination} does not match the release. Move it aside and retry.")
    write_json(directory / f"{filename}.manifest.json", {
        "benchmark": benchmark, "source_url": url, "revision": revision, "sha256": expected, "bytes": size,
    })
    return destination


def _text(value: object, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"invalid {field}")
    return value


def _integer(value: object, field: str) -> int:
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ValueError(f"invalid {field}")
    return value


def _quality(value: object) -> float:
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError("score must be finite and between 0 and 1")
    return float(value)


def _parse_outcome(value: object) -> Outcome:
    if not isinstance(value, dict):
        raise ValueError("invalid outcome")
    latency = value.get("latency_ms")
    return Outcome(
        _quality(value.get("score")),
        _integer(value.get("cost_usd_micros"), "cost in USD micros"),
        _integer(latency, "latency_ms") if latency is not None else None,
    )


def load_examples(path: Path) -> tuple[list[Example], tuple[str, ...]]:
    rows: list[Example] = []
    seen: set[str] = set()
    pool: tuple[str, ...] | None = None
    with path.open(encoding="utf-8") as source:
        for line_no, line in enumerate(source, start=1):
            try:
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ValueError("expected a JSON object")
                row_id = _text(item.get("id"), "id", 256)
                if row_id in seen:
                    raise ValueError("duplicate id")
                outcomes = item.get("outcomes")
                if not isinstance(outcomes, dict) or not 2 <= len(outcomes) <= 64:
                    raise ValueError("expected between 2 and 64 aligned outcomes")
                if any(not _ID.fullmatch(key) for key in outcomes):
                    raise ValueError("invalid deployment ID")
                model_ids = tuple(sorted(outcomes))
                if pool is None:
                    pool = model_ids
                if pool != model_ids:
                    raise ValueError("outcomes do not cover the selected aligned model pool")
                rows.append(Example(
                    row_id,
                    _text(item.get("group", row_id), "group", 256),
                    _text(item.get("family"), "family", 128),
                    _text(item.get("prompt"), "prompt", 131_072),
                    {name: _parse_outcome(outcomes[name]) for name in model_ids},
                ))
                seen.add(row_id)
            except ValueError as exc:
                raise ValueError(f"{path}:{line_no}: {exc}") from exc
    if not rows or pool is None:
        raise ValueError("the dataset contains no aligned prompts")
    return sorted(rows, key=lambda row: row.id), pool


def _prompt(value: object) -> str:
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return _text(value, "prompt", 131_072)


def _micros(value: object) -> int:
    try:
        decimal = Decimal(str(value))
        if decimal.is_finite() and 0 <= decimal <= 10**6:
            return int((decimal * 1_000_000).to_integral_value(rounding=ROUND_CEILING))
    except (InvalidOperation, ValueError):
        pass
    raise ValueError("missing or invalid USD cost")


def _latency(value: object) -> int | None:
    if type(value) in (float, int) and 0 <= value <= 10**12:
        return math.ceil(value)
    return None


def _routerbench(path: Path, trusted: bool):
    if not trusted:
        raise ValueError("RouterBench uses pickle. Review the source and use --allow-pinned-pickle to load the verified release.")
    if sha256(path) != PINNED["routerbench"][3]:
        raise ValueError("pickle is not the exact pinned RouterBench release")
    try:
        import pandas as pd
    except ImportError as exc:
        raise ValueError("install pandas==2.2.3 in your offline data environment for RouterBench") from exc
    data = pd.read_pickle(path)
    source_ids = sorted(
        column.removesuffix("|model_response")
        for column in data.columns
        if isinstance(column, str) and column.endswith("|model_response")
    )
    source_ids = [name for name in source_ids if name in data.columns and f"{name}|total_cost" in data.columns]
    return data, source_ids


def _archives(path: Path):
    """Read regular JSON members from a pinned archive without extracting files."""
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            if member.isfile() and member.name.endswith(".json") and member.size <= 64 * 1024 * 1024:
                stream = archive.extractfile(member)
                if stream is None:
                    continue
                try:
                    value = json.load(stream)
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if (
                    isinstance(value, dict) and not value.get("demo")
                    and isinstance(value.get("records"), list)
                    and all(isinstance(value.get(field), str) for field in ("dataset_name", "split", "model_name"))
                ):
                    yield member.name, value


def _routerbench_rows(data, mapping: dict[str, str]):
    for raw in data.to_dict("records"):
        family = str(raw["eval_name"])
        key = f"routerbench:{family}:{raw['sample_id']}"
        try:
            prompt = _prompt(raw["prompt"])
        except ValueError:
            continue
        for source, target in mapping.items():
            try:
                score = _quality(float(raw[source]))
                cost = _micros(raw[f"{source}|total_cost"])
            except (ValueError, TypeError):
                continue
            yield key, family, prompt, target, {"score": score, "cost_usd_micros": cost, "latency_ms": None}


def _llmrouterbench_rows(path: Path, mapping: dict[str, str], chosen: set[str]):
    for member, data in _archives(path):
        if chosen and member not in chosen:
            continue
        model_id = mapping.get(data["model_name"])
        if model_id is None:
            continue
        family, split = data["dataset_name"], data["split"]
        for row in data["records"]:
            if not isinstance(row, dict) or "index" not in row:
                continue
            try:
                prompt = _prompt(row.get("origin_query") or row.get("prompt"))
                score = _quality(row.get("score"))
                cost = _micros(row.get("cost"))
            except ValueError:
                continue
            key = f"llmrouterbench:{family}:{split}:{row['index']}"
            yield key, family, prompt, model_id, {
                "score": score, "cost_usd_micros": cost, "latency_ms": _latency(row.get("latency_ms")),
            }


def _mapping(values: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for entry in values:
        source, _, target = entry.partition("=")
        if not source or not _ID.fullmatch(target) or source in result or target in result.values():
            raise ValueError("--model must be distinct SOURCE_ID=DEPLOYMENT_ID mappings")
        result[source] = target
    if not 2 <= len(result) <= 64:
        raise ValueError("supply two to 64 aligned model mappings")
    return result


def normalize(args) -> None:
    mapping = _mapping(args.model)
    repo, revision, _, expected, _ = PINNED[args.benchmark]
    if sha256(args.input) != expected:
        raise ValueError("input does not match the pinned benchmark. Use the documented JSONL format for custom exports.")
    if args.benchmark == "routerbench":
        data, inventory = _routerbench(args.input, args.allow_pinned_pickle)
        if missing := set(mapping) - set(inventory):
            raise ValueError(f"unknown RouterBench model IDs: {sorted(missing)}")
        source_rows = _routerbench_rows(data, mapping)
    else:
        source_rows = _llmrouterbench_rows(args.input, mapping, set(args.member))
    aligned: dict[str, dict] = {}
    conflicted: set[str] = set()
    model_counts: Counter[str] = Counter()
    for key, family, prompt, model, outcome in source_rows:
        item = aligned.setdefault(key, {"id": key, "family": family, "prompt": prompt, "outcomes": {}})
        if item["prompt"] != prompt or model in item["outcomes"]:
            conflicted.add(key)
        else:
            item["outcomes"][model] = outcome
            model_counts[model] += 1
    pool = set(mapping.values())
    complete = [item for key, item in sorted(aligned.items()) if key not in conflicted and item["outcomes"].keys() == pool]
    if not complete:
        raise ValueError(
            f"no aligned, conflict-free prompts. Valid rows by model: {dict(model_counts)}. "
            "Use inspect and select compatible models and explicit --member paths for alternate runs."
        )
    write_jsonl(args.output, complete)
    load_examples(args.output)
    manifest = {
        "benchmark": args.benchmark, "source_repository": repo, "source_revision": revision,
        "source_sha256": expected, "normalized_sha256": sha256(args.output),
        "model_mapping": mapping, "archive_members": args.member, "model_valid_outcomes": dict(model_counts),
        "unique_candidate_prompts": len(aligned), "conflicting_prompts_excluded": len(conflicted),
        "incomplete_nonconflicting_prompts_excluded": len(aligned) - len(conflicted) - len(complete),
        "aligned_prompts": len(complete),
    }
    write_json(args.output.with_suffix(args.output.suffix + ".manifest.json"), manifest)
    print(f"Wrote {len(complete)} aligned prompts to {args.output}")


def inspect(args) -> None:
    if args.benchmark == "routerbench":
        data, models = _routerbench(args.input, args.allow_pinned_pickle)
        print(json.dumps({"models": models, "rows": len(data), "families": sorted(map(str, data["eval_name"].unique()))},
                         indent=2))
    else:
        if sha256(args.input) != PINNED[args.benchmark][3]:
            raise ValueError("archive does not match the pinned release")
        files: dict[str, list] = defaultdict(list)
        for member, data in _archives(args.input):
            files[data["model_name"]].append({
                "dataset": data["dataset_name"], "split": data["split"],
                "member": member, "rows": len(data["records"]),
            })
        print(json.dumps(files, sort_keys=True, indent=2))


def fixture(path: Path, count: int) -> None:
    if count < 60:
        raise ValueError("use at least 60 fixture prompts for a meaningful split")
    templates = (
        ("math", "Calculate the ratio in inventory example {}", 4),
        ("code", "Debug the search function in module {}", 6),
        ("summarization", "Summarize the weekly greenhouse report {}", 8),
        ("writing", "Write a workshop email about the registration period {}", 7),
        ("extraction", "Extract the names from product record {}", 9),
    )
    records = []
    for index in range(count):
        family, template, small_pass = templates[index % len(templates)]
        records.append({
            "id": f"synthetic:{index}", "family": family, "prompt": template.format(index),
            "group": f"synthetic:{index // 2}",
            "outcomes": {
                "local": {"score": float((index * 7 + index // 7) % 10 < small_pass),
                          "cost_usd_micros": 34 + index % 14, "latency_ms": 38 + index % 20},
                "balanced": {"score": float((index * 3 + index // 3) % 10 < 8),
                             "cost_usd_micros": 90 + index % 24, "latency_ms": 66 + index % 31},
                "premium": {"score": float((index * 9 + index // 17) % 20 < 19),
                            "cost_usd_micros": 210 + index % 32, "latency_ms": 94 + index % 38},
            },
        })
    write_jsonl(path, records)
    write_json(path.with_suffix(path.suffix + ".manifest.json"), {
        "benchmark": "synthetic", "recipe_version": 1, "rows": count, "normalized_sha256": sha256(path),
    })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("download")
    fetch.add_argument("benchmark", choices=PINNED)
    fetch.add_argument("--directory", type=Path, default=Path("data"))
    for name in ("inspect", "normalize"):
        command = commands.add_parser(name)
        command.add_argument("benchmark", choices=PINNED)
        command.add_argument("--input", type=Path, required=True)
        command.add_argument("--allow-pinned-pickle", action="store_true")
        if name == "normalize":
            command.add_argument("--model", action="append", default=[], metavar="SOURCE_ID=DEPLOYMENT_ID")
            command.add_argument("--member", action="append", default=[])
            command.add_argument("--output", type=Path, required=True)
    synthetic = commands.add_parser("fixture")
    synthetic.add_argument("--output", type=Path, default=Path("data/demo.jsonl"))
    synthetic.add_argument("--count", type=int, default=600)
    args = parser.parse_args()
    try:
        if args.command == "download":
            print(download(args.benchmark, args.directory))
        elif args.command == "inspect":
            inspect(args)
        elif args.command == "normalize":
            normalize(args)
        else:
            fixture(args.output, args.count)
    except (OSError, ValueError, tarfile.TarError, KeyError) as exc:
        parser.exit(2, f"error: {exc}\n")


if __name__ == "__main__":
    main()
