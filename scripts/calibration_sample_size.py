"""How many labelled cases does calibration need? Answer every case once, then resample offline.

    ALIBABA_API_KEY=... uv run python -m scripts.calibration_sample_size \
        --models models.json --cases dev.json --answers artifacts/answers.jsonl --floor 0.8

Each trial draws n calibration cases and a disjoint held-out set per task, then applies the router's
floor rule: the cheapest model whose calibration fraction meets the floor, or a refusal.
"""
import argparse
import asyncio
import json
import os
import random
from pathlib import Path
from statistics import mean

import httpx

from app.calibration import matches
from routing_model import classify

TASKS = ("general", "math", "reasoning")


async def collect(models, cases, path):
    """Append any missing (model, case) answers, so an interrupted run resumes where it stopped."""
    done = set()
    if path.exists():
        done = {(r["model"], r["id"]) for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}
    path.parent.mkdir(parents=True, exist_ok=True)
    limit = asyncio.Semaphore(2)  # hosted endpoints answer 429 above this
    async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
        with path.open("a", encoding="utf-8") as out:
            async def one(model, case):
                headers = {"Authorization": "Bearer " + os.environ[model["key_env"]]} if "key_env" in model else {}
                async with limit:
                    response = await client.post(model["base_url"].rstrip("/") + "/chat/completions", headers=headers, json={
                        "model": model["model"], "max_tokens": 64, "temperature": 0,
                        "messages": [{"role": "user", "content": case["prompt"]}]})
                if response.status_code != 200:  # left out of the file, so a rerun retries it
                    return print(model["name"], case["id"], "HTTP", response.status_code, flush=True)
                choice = response.json()["choices"][0]
                correct = choice["finish_reason"] == "stop" and matches(choice["message"]["content"], case["gold"])
                out.write(json.dumps({"model": model["name"], "id": case["id"], "correct": correct}) + "\n")

            await asyncio.gather(*(one(m, c) for m in models for c in cases if (m["name"], c["id"]) not in done))


def simulate(models, pools, right, floor, size, held, trials, seed):
    """Average outcome of the floor rule and of always using the cheapest model.

    `cheapest_same` covers only the trials Auto answered, so it compares like with like.
    `price_ratio` is Auto's rate over the cheapest rate on those trials.
    """
    by_price = sorted(models, key=lambda m: float(m["input_rate"]) + float(m["output_rate"]))
    rng = random.Random(seed)
    price = {m["name"]: float(m["input_rate"]) + float(m["output_rate"]) for m in models}
    cheapest = by_price[0]["name"]
    rows = {"auto_correct": [], "auto_answered": [], "cheapest_same": [], "cheapest_all": [], "price_ratio": []}
    for _ in range(trials):
        for ids in pools.values():
            drawn = rng.sample(ids, size + held)
            calibration, heldout = drawn[:size], drawn[size:]
            chosen = next((m["name"] for m in by_price
                           if sum(right[m["name"], i] for i in calibration) / size >= floor), None)
            baseline = mean(right[cheapest, i] for i in heldout)
            rows["auto_answered"].append(chosen is not None)
            rows["cheapest_all"].append(baseline)
            if chosen is not None:
                rows["auto_correct"].append(mean(right[chosen, i] for i in heldout))
                rows["cheapest_same"].append(baseline)
                rows["price_ratio"].append(price[chosen] / price[cheapest])
    return {key: round(mean(values), 3) if values else None for key, values in rows.items()}


def main(args):
    models = json.loads(args.models.read_text(encoding="utf-8"))
    cases = [c for path in args.cases for c in json.loads(path.read_text(encoding="utf-8")) if classify(c["prompt"]) in TASKS]
    asyncio.run(collect(models, cases, args.answers))
    right = {(r["model"], r["id"]): r["correct"]
             for r in map(json.loads, args.answers.read_text(encoding="utf-8").splitlines())}
    pools = {task: [c["id"] for c in cases if classify(c["prompt"]) == task
                    and all((m["name"], c["id"]) in right for m in models)] for task in TASKS}
    print("cases per task:", {t: len(ids) for t, ids in pools.items()})
    for m in models:
        print(f"{m['name']:>12}", {t: round(mean(right[m['name'], i] for i in ids), 3) for t, ids in pools.items()})
    smallest = min(map(len, pools.values()))
    held = max(5, smallest // 3)
    for size in (n for n in (4, 11, 16, 24, 32, 48, 64) if n + held <= smallest):
        print(f"calibration n={size:<3}", simulate(models, pools, right, args.floor, size, held, args.trials, args.seed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", type=Path, nargs="+", required=True)
    for flag in ("--models", "--answers"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--floor", type=float, required=True)
    parser.add_argument("--trials", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=1)
    main(parser.parse_args())
