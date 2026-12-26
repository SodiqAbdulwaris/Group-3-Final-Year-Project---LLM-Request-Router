"""Fit suitability predictors and freeze a replay run before test scoring."""
from __future__ import annotations

import argparse
import hashlib
import math
import random
import statistics
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from routing_model import DIMENSIONS, MAX_INDEX, TASKS, Predictor, calibrated, classify, features, sigmoid
from scripts.datasets import Example, load_examples, sha256, write_json

_VARIANTS = ("predictor", "lightweight", "no-task", "no-embeddings")


@dataclass(frozen=True)
class TrainingExample:
    row: Example
    task: str
    values: dict[int, float]
    targets: dict[str, float]


def _fingerprint(prompt: str) -> str:
    text = " ".join(unicodedata.normalize("NFKC", prompt).casefold().split())
    return hashlib.sha256(text.encode()).hexdigest()


def grouped_split(rows: list[Example], seed: int) -> dict[str, list[list[Example]]]:
    """Union supplied leakage groups and matching prompt fingerprints before splitting."""
    parents = list(range(len(rows)))

    def root(index: int) -> int:
        while index != parents[index]:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    representatives: dict[tuple[str, str], int] = {}
    for index, row in enumerate(rows):
        for key in (("group", row.group), ("prompt", _fingerprint(row.prompt))):
            parent = root(representatives.setdefault(key, index))
            parents[root(index)] = parent
    groups: dict[int, list[Example]] = defaultdict(list)
    for index, row in enumerate(rows):
        groups[root(index)].append(row)
    ordered = sorted(groups.values(), key=lambda group: min(row.id for row in group))
    if len(ordered) < 15:
        raise ValueError("at least 15 independent prompt groups are required")
    random.Random(seed).shuffle(ordered)
    train_end = len(ordered) * 7 // 10
    validation_end = len(ordered) * 85 // 100
    return {
        "train": ordered[:train_end],
        "validation": ordered[train_end:validation_end],
        "test": ordered[validation_end:],
    }


def _prepare(groups: list[list[Example]], pass_score: float) -> list[TrainingExample]:
    inputs = []
    for group in groups:
        for row in group:
            task = classify(row.prompt)
            inputs.append(TrainingExample(
                row, task, features(row.prompt, task),
                {name: float(result.score >= pass_score) for name, result in row.outcomes.items()},
            ))
    return inputs


def _coordinates(row: TrainingExample, *, metadata: bool, lexical: bool) -> list[tuple[int, float]]:
    return [(key, value) for key, value in row.values.items() if lexical and key < DIMENSIONS or metadata and key >= DIMENSIONS]


def _fit(
    training: list[TrainingExample], pool: tuple[str, ...], seed: int, epochs: int,
    *, metadata: bool = True, lexical: bool = True,
) -> dict:
    """Small regularized logistic models with a reproducible example order."""
    dimensions = DIMENSIONS + (len(TASKS) + 1 if metadata else 0)
    rng = random.Random(seed)
    shuffled = list(range(len(training)))
    input_vectors = [_coordinates(row, metadata=metadata, lexical=lexical) for row in training]
    model_parameters: dict[str, dict] = {}
    for name in pool:
        labels = [row.targets[name] for row in training]
        prior = (sum(labels) + 1) / (len(labels) + 2)
        intercept = math.log(prior / (1 - prior))
        weights = [0.0] * dimensions
        task_counts = {task: [0, 0] for task in TASKS}
        for row, outcome in zip(training, labels):
            task_counts[row.task][0] += outcome
            task_counts[row.task][1] += 1
        task_scores = {
            task: (successes + prior * 5) / (count + 5)
            for task, (successes, count) in task_counts.items() if count
        }
        for epoch in range(epochs):
            rng.shuffle(shuffled)
            rate = 0.12 / math.sqrt(1 + epoch)
            for i in shuffled:
                terms = input_vectors[i]
                delta = labels[i] - sigmoid(intercept + sum(weights[key] * value for key, value in terms))
                intercept += rate * delta
                for key, value in terms:
                    weights[key] += rate * (delta * value - 0.003 * weights[key])
        model_parameters[name] = {
            "prior": prior,
            "task_scores": task_scores,
            "intercept": max(-30.0, min(intercept, 30.0)),
            "weights": [round(max(-30.0, min(weight, 30.0)), 9) for weight in weights],
            "scale": 1.0,
            "offset": 0.0,
        }
    return {
        "version": 1, "metadata": metadata, "lexical": lexical, "models": model_parameters,
        "retrieval": {"weight": 0.0, "threshold": 0.22, "k": 8, "entries": []},
    }


def _index(
    training: list[TrainingExample], size: int, seed: int,
) -> list[dict]:
    rng = random.Random(seed)
    grouped: dict[str, list[TrainingExample]] = defaultdict(list)
    for row in training:
        grouped[row.task].append(row)
    for examples in grouped.values():
        rng.shuffle(examples)
    pool = []
    seen: set[str] = set()
    while grouped and len(pool) < size:
        for name in sorted(grouped):
            if len(pool) >= size:
                break
            row = grouped[name].pop()
            if not grouped[name]:
                del grouped[name]
            fingerprint = _fingerprint(row.row.prompt)
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            vector = [[key, round(value, 8)] for key, value in row.values.items() if key < DIMENSIONS]
            if vector:
                pool.append({"vector": vector, "scores": row.targets})
    return pool


def _fit_validation(
    artifact: dict, validation: list[TrainingExample], weights: tuple[float, ...],
) -> list[dict[str, float]]:
    predictor = Predictor(artifact)
    candidates = [
        predictor.raw_scores(row.row.prompt, row.task, retrieve=any(weights))
        for row in validation
    ]
    models = artifact["models"]

    def brier(weight: float) -> float:
        return statistics.mean(
            (probability + weight * (neighbors.get(name, probability) - probability) - row.targets[name]) ** 2
            for (scores, neighbors), row in zip(candidates, validation)
            for name, probability in scores.items()
        )

    weight = min(weights, key=lambda candidate: (brier(candidate), candidate))
    artifact["retrieval"]["weight"] = weight
    for name, model in models.items():
        targets = [row.targets[name] for row in validation]
        probabilities = [scores[name] + weight * (neighbors.get(name, scores[name]) - scores[name])
                         for scores, neighbors in candidates]
        grid = [(1.0, 0.0)] + [
            (scale, offset) for scale in (0.5, 0.75, 1.0, 1.25, 1.5)
            for offset in (-0.75, -0.35, 0.0, 0.35, 0.75)
        ]
        _, scale, offset = min(
            (sum((calibrated(p, scale, offset) - actual) ** 2
                 for p, actual in zip(probabilities, targets)),
             scale, offset)
            for scale, offset in grid
        )
        model["scale"], model["offset"] = scale, offset
    return [
        {
            name: calibrated(
                probability + weight * (neighbors.get(name, probability) - probability),
                models[name]["scale"], models[name]["offset"],
            )
            for name, probability in scores.items()
        }
        for scores, neighbors in candidates
    ]


def _macro(rows: list[TrainingExample], name: str) -> float:
    families: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        families[row.row.family].append(row.row.outcomes[name].score)
    return statistics.mean(statistics.mean(scores) for scores in families.values())


def _validation_floor(
    args, validation: list[TrainingExample], probabilities: list[dict[str, float]],
    costs: dict[str, int], latencies: dict[str, int | None], reference: str,
) -> tuple[float, dict]:
    eligible = sorted(
        (name for name in costs if (args.cost_cap_usd_micros is None or costs[name] <= args.cost_cap_usd_micros)
         and (args.deadline_ms is None or latencies[name] is not None and latencies[name] <= args.deadline_ms)),
        key=lambda name: (costs[name], latencies[name] or 0, name),
    )
    if reference not in eligible:
        raise ValueError("validation-selected fixed reference is ineligible for the supplied cost or deadline")
    reference_quality = _macro(validation, reference)
    minimum = reference_quality - args.max_validation_quality_drop
    sweep = []
    for floor in sorted({*(i / 20 for i in range(21)), args.quality_floor}):
        families: dict[str, list[float]] = defaultdict(list)
        total_cost = completed = 0
        for sample, scores in zip(validation, probabilities):
            routed = next((name for name in eligible if scores[name] >= floor), None)
            score = 0.0
            if routed is not None:
                outcome = sample.row.outcomes[routed]
                score = outcome.score
                total_cost += outcome.cost_usd_micros
                completed += 1
            families[sample.row.family].append(score)
        macro = statistics.mean(statistics.mean(scores) for scores in families.values())
        sweep.append({
            "quality_floor": floor, "quality_macro": macro, "completed": completed,
            "cost_per_completed_usd_micros": total_cost / completed if completed else None,
        })
    feasible = [
        row for row in sweep
        if row["quality_macro"] >= minimum and row["cost_per_completed_usd_micros"] is not None
    ]
    if not feasible:
        raise ValueError(
            f"no validation threshold preserves macro-quality within {args.max_validation_quality_drop:.3f} "
            f"of the fixed reference ({reference_quality:.3f})"
        )
    best = min(feasible, key=lambda row: (
        row["cost_per_completed_usd_micros"], -row["quality_macro"], -row["completed"], row["quality_floor"],
    ))
    return best["quality_floor"], {
        "reference_quality_macro": reference_quality, "maximum_macro_quality_drop": args.max_validation_quality_drop,
        "selected": best, "sweep": sweep,
    }


def train(args) -> dict:
    rows, pool = load_examples(args.dataset)
    groups = grouped_split(rows, args.seed)
    training = _prepare(groups["train"], args.pass_score)
    validation = _prepare(groups["validation"], args.pass_score)
    if len(training) < 12 or len(validation) < 3:
        raise ValueError("insufficient independent training or validation examples")
    index = _index(training, args.index_size, args.seed)
    hybrid = _fit(training, pool, args.seed, args.epochs)
    lightweight = {**hybrid, "models": {name: model.copy() for name, model in hybrid["models"].items()},
                   "retrieval": hybrid["retrieval"].copy()}
    hybrid["retrieval"]["entries"] = index
    validation_scores = _fit_validation(hybrid, validation, (0.0, 0.2, 0.35, 0.5) if index else (0.0,))
    _fit_validation(lightweight, validation, (0.0,))
    no_task = _fit(training, pool, args.seed, args.epochs, metadata=False)
    no_task["retrieval"]["entries"] = index
    _fit_validation(no_task, validation, (hybrid["retrieval"]["weight"],))
    no_embeddings = _fit(training, pool, args.seed, args.epochs, lexical=False)
    _fit_validation(no_embeddings, validation, (0.0,))
    artifacts = dict(zip(_VARIANTS, (hybrid, lightweight, no_task, no_embeddings)))

    train_cost = {}
    train_latency = {}
    for name in pool:
        train_cost[name] = math.ceil(statistics.median(row.row.outcomes[name].cost_usd_micros for row in training))
        latency = [row.row.outcomes[name].latency_ms for row in training]
        train_latency[name] = math.ceil(statistics.median(latency)) if all(x is not None for x in latency) else None
    if args.deadline_ms is not None and any(value is None for value in train_latency.values()):
        raise ValueError("--deadline-ms requires complete historical model latency in training data")
    reference = max(pool, key=lambda name: (_macro(validation, name), -train_cost[name], name))
    if ((args.cost_cap_usd_micros is not None and train_cost[reference] > args.cost_cap_usd_micros)
            or (args.deadline_ms is not None and train_latency[reference] > args.deadline_ms)):
        # Replay compares against this model, so a baseline that could never run would inflate the gain.
        raise ValueError("validation-selected fixed reference is ineligible for the supplied cost or deadline")
    quality_floor = args.quality_floor
    tuning = None
    if args.tune_floor:
        quality_floor, tuning = _validation_floor(
            args, validation, validation_scores, train_cost, train_latency, reference,
        )
    digest = sha256(args.dataset)
    hashes = {}
    for name, artifact in artifacts.items():
        path = args.output_dir / f"{name}.json"
        artifact["provenance"] = {
            "dataset_sha256": digest, "seed": args.seed, "pass_score": args.pass_score, "variant": name,
        }
        write_json(path, artifact)
        Predictor.load(path)
        hashes[name] = sha256(path)
    manifest = {
        "version": 1,
        "dataset_sha256": digest,
        "seed": args.seed,
        "epochs": args.epochs,
        "pass_score": args.pass_score,
        "quality_floor": quality_floor,
        "validation_floor_tuning": tuning,
        "cost_cap_usd_micros": args.cost_cap_usd_micros,
        "deadline_ms": args.deadline_ms,
        "pool": pool,
        "fixed_reference": reference,
        "estimated_cost_usd_micros": train_cost,
        "estimated_latency_ms": train_latency,
        "artifacts": hashes,
        "splits": {name: [[row.id for row in group] for group in parts] for name, parts in groups.items()},
    }
    write_json(args.output_dir / "run.json", manifest)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/replay"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--index-size", type=int, default=MAX_INDEX)
    parser.add_argument("--pass-score", type=float, default=0.5)
    parser.add_argument("--quality-floor", type=float, default=0.6)
    parser.add_argument("--tune-floor", action="store_true", help="select a router floor using validation data only")
    parser.add_argument("--max-validation-quality-drop", type=float, default=0.02)
    parser.add_argument("--cost-cap-usd-micros", type=int)
    parser.add_argument("--deadline-ms", type=int)
    args = parser.parse_args()
    if not 1 <= args.epochs <= 50 or not 0 <= args.index_size <= MAX_INDEX:
        parser.error(f"epochs must be 1–50 and index size 0–{MAX_INDEX}")
    if not 0 < args.pass_score <= 1 or not 0 <= args.quality_floor <= 1:
        parser.error("pass score must be greater than zero through one and quality floor in [0, 1]")
    if not 0 <= args.max_validation_quality_drop <= 1:
        parser.error("maximum validation quality drop must be in [0, 1]")
    if args.cost_cap_usd_micros is not None and args.cost_cap_usd_micros < 0:
        parser.error("the cost cap must be a nonnegative integer")
    if args.deadline_ms is not None and args.deadline_ms < 1:
        parser.error("the deadline must be a positive integer")
    try:
        manifest = train(args)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print("Frozen", manifest["fixed_reference"], "as the validation-selected fixed reference")
    print("Frozen routing quality floor:", manifest["quality_floor"])
    print({name: sum(len(group) for group in parts) for name, parts in manifest["splits"].items()})
    print(f"Review and freeze {args.output_dir / 'run.json'} before replaying test outcomes.")


if __name__ == "__main__":
    main()
