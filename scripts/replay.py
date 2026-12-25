"""Score frozen routing policies on the matched, held-out test partition."""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from routing_model import Predictor, classify, prompt_demand, rank_automatic
from scripts.datasets import Example, Outcome, load_examples, sha256, write_json
from scripts.train import grouped_split

_VARIANTS = ("predictor", "lightweight", "no-task", "no-embeddings")


@dataclass(frozen=True)
class Selection:
    model: str | None
    outcome: Outcome | None


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)]


def _summary(
    rows: list[Example], selections: list[Selection], pass_score: float,
    cap: int | None, deadline: int | None,
) -> dict:
    families: dict[str, list[float]] = defaultdict(list)
    models: Counter[str] = Counter()
    latencies = []
    cost = completed = passing = cost_violations = deadline_violations = 0
    for row, selection in zip(rows, selections):
        score = 0.0
        outcome = selection.outcome
        if outcome is not None and selection.model is not None:
            models[selection.model] += 1
            completed += 1
            score = outcome.score
            cost += outcome.cost_usd_micros
            passing += score >= pass_score
            cost_violations += cap is not None and outcome.cost_usd_micros > cap
            if outcome.latency_ms is not None:
                latencies.append(outcome.latency_ms)
                deadline_violations += deadline is not None and outcome.latency_ms > deadline
        families[row.family].append(score)
    means = {family: statistics.mean(scores) for family, scores in families.items()}
    return {
        "offered": len(rows), "completed": completed, "refused": len(rows) - completed, "passing": passing,
        "quality_macro": statistics.mean(means.values()), "quality_by_family": means,
        "pass_per_offered": passing / len(rows),
        "quality_micro": sum(sum(scores) for scores in families.values()) / len(rows),
        "recorded_generation_spend_usd_micros": cost,
        "cost_per_offered_usd_micros": cost / len(rows),
        "cost_per_completed_usd_micros": cost / completed if completed else None,
        "cost_per_passing_usd_micros": cost / passing if passing else None,
        "recorded_latency_count": len(latencies),
        "recorded_latency_p50_ms": _percentile(latencies, 0.5),
        "recorded_latency_p95_ms": _percentile(latencies, 0.95),
        "actual_recorded_cost_cap_exceedances": cost_violations if cap is not None else None,
        "actual_recorded_deadline_exceedances": deadline_violations if deadline is not None else None,
        "unknown_actual_latencies": completed - len(latencies),
        "model_counts": dict(models),
    }


class Calibration:
    def __init__(self) -> None:
        self.bins = [[0.0, 0.0, 0.0, 0.0] for _ in range(10)]

    def add(self, probability: float, actual: bool) -> None:
        bucket = self.bins[min(int(probability * 10), 9)]
        bucket[0] += 1
        bucket[1] += probability
        bucket[2] += actual
        bucket[3] += (probability - actual) ** 2

    def summary(self) -> dict:
        counts = sum(row[0] for row in self.bins)
        return {
            "brier": sum(row[3] for row in self.bins) / counts,
            "bins": [
                {"lower_inclusive": index / 10, "upper": (index + 1) / 10, "count": int(count),
                 "mean_prediction": prediction / count if count else None,
                 "observed_pass_rate": observed / count if count else None}
                for index, (count, prediction, observed, _) in enumerate(self.bins)
            ],
        }


def _paired(
    groups: list[list[Example]], arm: list[Selection], fixed: list[Selection],
    samples: int, seed: int,
) -> dict:
    counts: dict[str, int] = Counter(row.family for group in groups for row in group)
    per_group = []
    i = 0
    macro = sum(
        ((a.outcome.score if a.outcome else 0) - (b.outcome.score if b.outcome else 0))
        / counts[row.family] / len(counts)
        for row, a, b in zip((r for group in groups for r in group), arm, fixed)
    )
    for group in groups:
        aggregate: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for row in group:
            a, b = arm[i], fixed[i]
            aggregate[row.family][0] += (a.outcome.score if a.outcome else 0) - (b.outcome.score if b.outcome else 0)
            aggregate[row.family][1] += 1
            i += 1
        per_group.append(aggregate)
    rng = random.Random(seed)
    estimates = []
    for _ in range(samples):
        aggregate = defaultdict(lambda: [0.0, 0.0])
        for picked in rng.choices(per_group, k=len(per_group)):
            for family, (delta, count) in picked.items():
                aggregate[family][0] += delta
                aggregate[family][1] += count
        if len(aggregate) == len(counts):
            estimates.append(statistics.mean(delta / count for delta, count in aggregate.values()))
    # Dropping draws that omit a rare family changes the sampling distribution.
    # Report coverage and withhold the bound when too many draws omit a family.
    lower = _percentile(estimates, 0.05) if len(estimates) >= 0.9 * samples and samples >= 100 else None
    return {
        "macro_quality_delta": macro, "one_sided_95_lower": lower,
        "bootstrap_iterations": samples, "family_complete_iterations": len(estimates),
        "resampling_unit": "prompt_group",
    }


def replay(dataset: Path, run_dir: Path, bootstrap: int) -> dict:
    manifest_path = run_dir / "run.json"
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("version") != 1 or manifest.get("dataset_sha256") != sha256(dataset):
        raise ValueError("dataset or manifest does not match the frozen run")
    rows, pool = load_examples(dataset)
    splits = grouped_split(rows, manifest["seed"])
    split_ids = {name: [[row.id for row in group] for group in groups] for name, groups in splits.items()}
    if tuple(manifest["pool"]) != pool or split_ids != manifest["splits"]:
        raise ValueError("model pool or prompt groups changed since fitting")
    variants = {}
    for name in _VARIANTS:
        path = run_dir / f"{name}.json"
        if sha256(path) != manifest["artifacts"][name]:
            raise ValueError(f"{name} artifact changed since fitting")
        variants[name] = Predictor.load(path)
    test = [row for group in splits["test"] for row in group]
    costs = manifest["estimated_cost_usd_micros"]
    latencies = manifest["estimated_latency_ms"]
    cap, deadline = manifest["cost_cap_usd_micros"], manifest["deadline_ms"]
    quality_floor, pass_score = manifest["quality_floor"], manifest["pass_score"]
    eligible = sorted(
        (name for name in pool if (cap is None or costs[name] <= cap)
         and (deadline is None or latencies[name] is not None and latencies[name] <= deadline)),
        key=lambda name: (costs[name], latencies[name] or 0, name),
    )
    reference = "fixed:" + manifest["fixed_reference"]
    names = ("cheapest", "rule", *variants, "auto-learned", "auto-task", "utility", *(f"fixed:{name}" for name in pool))
    selections: dict[str, list[Selection]] = {name: [] for name in names}
    calibration = {name: Calibration() for name in (*variants, "constant_prior")}
    normalization = max(1, max(costs.values()))

    for row in test:
        task = classify(row.prompt)
        predictions = {name: model.predict(row.prompt, task) for name, model in variants.items()}
        rules = variants["predictor"].rule_scores(task)
        chosen: dict[str, str | None] = {"cheapest": eligible[0] if eligible else None}
        for policy, probabilities in {"rule": rules, **predictions}.items():
            chosen[policy] = next((name for name in eligible if probabilities[name] >= quality_floor), None)
        scores = predictions["predictor"]
        _, target = prompt_demand(row.prompt, task, 24 + len(row.prompt.encode("utf-8")))
        for arm, probabilities in (("auto-learned", scores), ("auto-task", rules)):
            qualified = [name for name in eligible if probabilities[name] >= quality_floor]
            ranked = rank_automatic(qualified, probabilities, dict.fromkeys(qualified, arm), target)
            chosen[arm] = next(iter(ranked), None)
        chosen["utility"] = max(
            (name for name in eligible if scores[name] >= quality_floor),
            key=lambda name: (scores[name] - 0.25 * costs[name] / normalization, -costs[name], name),
            default=None,
        )
        chosen.update({f"fixed:{name}": name if name in eligible else None for name in pool})
        for name, model in chosen.items():
            selections[name].append(Selection(model, row.outcomes[model] if model is not None else None))
        for model, outcome in row.outcomes.items():
            passing = outcome.score >= pass_score
            for variant, probabilities in predictions.items():
                calibration[variant].add(probabilities[model], passing)
            calibration["constant_prior"].add(variants["predictor"].models[model]["prior"], passing)

    arms = {name: _summary(test, values, pass_score, cap, deadline) for name, values in selections.items()}
    fixed_cost = arms[reference]["cost_per_completed_usd_micros"]
    hybrid_cost = arms["predictor"]["cost_per_completed_usd_micros"]
    for name in (*_VARIANTS, "auto-learned", "auto-task"):
        arms[name]["paired_quality_vs_fixed"] = _paired(
            splits["test"], selections[name], selections[reference], bootstrap, manifest["seed"],
        )
    return {
        "version": 1,
        "dataset_sha256": manifest["dataset_sha256"],
        "run_sha256": sha256(manifest_path),
        "fixed_reference": reference,
        "eligible_model_estimates": eligible,
        "estimate_basis": "training partition medians",
        "replay_cost_basis": "dataset-recorded USD cost for the selected model",
        "quality_basis": "native score, equal weight per family, refusals count as zero",
        "test_groups": len(splits["test"]),
        "test_families": dict(Counter(row.family for row in test)),
        "hybrid_cost_reduction_per_completed": 1.0 - hybrid_cost / fixed_cost if fixed_cost and hybrid_cost is not None else None,
        "calibration_all_aligned_candidates": {name: result.summary() for name, result in calibration.items()},
        "arms": arms,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, default=Path("artifacts/replay"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--bootstrap", type=int, default=1000)
    args = parser.parse_args()
    if not 100 <= args.bootstrap <= 10000:
        parser.error("--bootstrap must be 100–10000")
    try:
        result = replay(args.dataset, args.run_dir, args.bootstrap)
        out = args.output or args.run_dir / "report.json"
        write_json(out, result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print("Macro quality by arm:", {name: round(arm["quality_macro"], 4) for name, arm in result["arms"].items()})
    print(f"Replay report at {out}")


if __name__ == "__main__":
    main()
