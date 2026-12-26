"""Calibrate real models, then compare calibrated Auto with Budget and each fixed model.

Runs the gateway in-process against a disposable PostgreSQL database. Workspace provider
endpoints are fixed by design, so upstream calls are forwarded here by model name.

    TEST_POSTGRES_URL=... uv run python -m scripts.eval_calibration \
        --models models.json --calibration dev.json --holdout held.json --floor 0.8 --out artifacts/run

models.json: [{"name", "model", "base_url", "key_env" (optional), "input_rate", "output_rate"}]
Case files:  [{"id", "prompt", "gold"}], calibration and holdout drawn from different files.
"""
import argparse
import asyncio
import json
import math
import os
import random
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import asyncpg
import httpx
from cryptography.fernet import Fernet

from app.api.gateway import create_app
from app.calibration import matches
from app.config import Settings
from app.execution.service import Router
from app.storage.ledger import PostgresLedger
from app.workspaces import Workspaces
from routing_model import classify

TASKS = ("general", "math", "reasoning")
BUDGET = 50_000_000
OPERATOR = "Bearer disposable-operator-credential"


def pick(cases, task, count, rng, excluded):
    pool = [c for c in cases if classify(c["prompt"]) == task and c["id"] not in excluded]
    if len(pool) < count:
        raise SystemExit(f"only {len(pool)} unused {task} cases, need {count}")
    return rng.sample(pool, count)


def summarize(rows):
    ms = sorted(r["ms"] for r in rows)
    cost = sum(r["cost"] for r in rows)
    return {"offered": len(rows), "correct": sum(r["correct"] for r in rows),
            "accuracy": round(sum(r["correct"] for r in rows) / len(rows), 3),
            "cost_usd_micros": cost, "p95_ms": round(ms[math.ceil(len(ms) * .95) - 1], 1),
            "statuses": dict(Counter(str(r["status"]) for r in rows)),
            "served": dict(Counter(r["model"] for r in rows if r["model"]))}


@asynccontextmanager
async def gateway(models, dsn):
    """The real app over a throwaway schema, with upstream traffic sent to each model's server."""
    schema = "eval_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    store = None
    try:
        store = await PostgresLedger.open(f"{dsn}?search_path={schema}", BUDGET)
        by_model = {m["model"]: m for m in models}
        async with httpx.AsyncClient(trust_env=False, timeout=60) as network:
            async def forward(request):
                target = by_model[json.loads(request.content)["model"]]
                response = await network.post(target["base_url"].rstrip("/") + "/chat/completions",
                                              content=request.content,
                                              headers={"Authorization": request.headers["authorization"],
                                                       "Content-Type": "application/json"})
                return httpx.Response(response.status_code, content=response.content)

            async with httpx.AsyncClient(transport=httpx.MockTransport(forward)) as upstream:
                @asynccontextmanager
                async def lifespan(app):
                    base = Router(Settings(deployments=(), budget_usd_micros=BUDGET), store, upstream, {})
                    app.state.router = base
                    app.state.api_key = b"Bearer unused-bootstrap-credential"
                    app.state.operator_key = OPERATOR.encode()
                    app.state.workspaces = Workspaces(base, Fernet(Fernet.generate_key()),
                                                      {"deepseek": "https://forwarded.invalid/v1"})
                    yield

                app = create_app(lifespan)
                async with app.router.lifespan_context(app), httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://gateway", timeout=90,
                ) as client:
                    yield client
    finally:
        if store:
            await store.close()
        await admin.execute(f"DROP SCHEMA {schema} CASCADE")
        await admin.close()


async def workspace(client, name, models):
    """One isolated workspace holding the given models; returns its two credentials."""
    created = await client.post("/ops/workspaces", headers={"Authorization": OPERATOR},
                                json={"name": name, "budget_usd_micros": BUDGET})
    created.raise_for_status()
    manager = {"Authorization": "Bearer " + created.json()["management_key"]}
    for m in models:
        # "deepseek" is the preset that sends max_tokens, which llama.cpp and DashScope honour.
        saved = await client.put(f"/manage/providers/{m['name']}", headers=manager, json={
            "provider": "deepseek", "model": m["model"],
            "api_key": os.environ[m["key_env"]] if "key_env" in m else "local-server-needs-no-key",
            "context_tokens": 1024, "max_output_tokens": 128, "latency_ms": m.get("latency_ms", 3000),
            "input_micros_per_token": m["input_rate"], "output_micros_per_token": m["output_rate"],
        })
        saved.raise_for_status()
    issued = await client.post("/manage/keys", headers=manager, json={"label": "evaluation"})
    issued.raise_for_status()
    return manager, {"Authorization": "Bearer " + issued.json()["key"]}


async def ask(client, key, case, headers, max_tokens):
    body = {"model": "auto", "max_tokens": max_tokens, "temperature": 0,
            "messages": [{"role": "user", "content": case["prompt"]}]}
    start = perf_counter()
    response = await client.post("/v1/chat/completions", headers=key | headers, json=body)
    ms = (perf_counter() - start) * 1000
    audit = await client.get("/ops/decisions/" + response.headers["x-request-id"],
                             headers={"Authorization": OPERATOR})
    audit.raise_for_status()
    cost = sum(a["actual_micros"] or 0 for a in audit.json()["attempts"])
    row = {"id": case["id"], "status": response.status_code, "ms": ms, "cost": cost,
           "model": None, "text": None, "correct": False, "gold": case["gold"]}
    if response.status_code == 200:
        choice = response.json()["choices"][0]
        row["model"] = response.json()["model"]
        row["text"] = choice["message"]["content"]
        row["correct"] = choice["finish_reason"] == "stop" and matches(row["text"], case["gold"])
    return row


async def main(args):
    models = json.loads(args.models.read_text(encoding="utf-8"))
    dev = json.loads(args.calibration.read_text(encoding="utf-8"))
    held = json.loads(args.holdout.read_text(encoding="utf-8"))
    excluded = set(json.loads(args.exclude.read_text(encoding="utf-8"))) if args.exclude else set()
    rng = random.Random(args.seed)
    calibration = {task: pick(dev, task, args.samples, rng, excluded) for task in TASKS}
    used = {c["prompt"] for batch in calibration.values() for c in batch}
    holdout = [c for task in TASKS
               for c in pick([c for c in held if c["prompt"] not in used], task, args.samples, rng, excluded)]
    rng.shuffle(holdout)
    args.out.mkdir(parents=True, exist_ok=True)

    async with gateway(models, os.environ["TEST_POSTGRES_URL"]) as client:
        manager, pooled = await workspace(client, "pool", models)
        profiles = {}
        for task in TASKS:
            for m in models:
                response = await client.put(
                    f"/manage/providers/{m['name']}/calibrations/{uuid4()}", headers=manager,
                    json={"max_cost_usd_micros": 2_000_000, "max_output_tokens": args.max_tokens,
                          "cases": [{"prompt": c["prompt"], "answer": c["gold"]} for c in calibration[task]]})
                response.raise_for_status()
                result = response.json()
                if result["status"] != "completed" or result["task"] != task:
                    raise SystemExit(f"calibration failed: {result}")
                profiles.setdefault(task, {})[m["name"]] = result
                print(f"calibrated {m['name']:>14} {task:<10} {result['correct']}/{result['samples']}", flush=True)

        arms = {"auto": (pooled, {"X-Router-Mode": "auto", "X-Router-Quality-Floor": str(args.floor)}),
                "budget": (pooled, {"X-Router-Mode": "budget"})}
        for m in models:
            _, key = await workspace(client, "fixed-" + m["name"], [m])
            arms["fixed_" + m["name"]] = (key, {"X-Router-Mode": "budget"})

        rows = []
        for index, case in enumerate(holdout):
            names = list(arms)
            for name in names[index % len(names):] + names[:index % len(names)]:  # rotate call order
                key, headers = arms[name]
                rows.append(await ask(client, key, case, headers, args.max_tokens)
                            | {"arm": name, "task": classify(case["prompt"])})
            if (index + 1) % 12 == 0:
                print(f"held-out {index + 1}/{len(holdout)}", flush=True)

    summary = {
        "floor": args.floor, "seed": args.seed, "samples_per_task": args.samples,
        "models": [{k: m[k] for k in ("name", "model", "input_rate", "output_rate")} for m in models],
        "calibration_scores": {t: {n: p["score"] for n, p in by.items()} for t, by in profiles.items()},
        "calibration_cost_usd_micros": sum(p["known_cost_usd_micros"] for by in profiles.values() for p in by.values()),
        "arms": {name: summarize([r for r in rows if r["arm"] == name]) for name in arms},
        "tasks": {t: {name: summarize([r for r in rows if r["arm"] == name and r["task"] == t]) for name in arms}
                  for t in TASKS},
    }
    for filename, data in (("summary.json", summary), ("requests.json", rows),
                           ("cases.json", {"calibration": calibration, "holdout": holdout})):
        (args.out / filename).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary["arms"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ("--models", "--calibration", "--holdout", "--out"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--exclude", type=Path, help="JSON list of case ids already used elsewhere")
    parser.add_argument("--floor", type=float, required=True)
    parser.add_argument("--samples", type=int, default=12, help="per task, 4 to 16 for calibration")
    parser.add_argument("--max-tokens", type=int, default=64)
    parser.add_argument("--seed", type=int, default=20261225)
    asyncio.run(main(parser.parse_args()))
