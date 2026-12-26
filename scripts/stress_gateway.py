"""Stress a disposable loopback gateway with bounded HTTP client pools."""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from contextlib import AsyncExitStack
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import httpx

from scripts.bench_gateway import _distribution, _endpoint, _key
from scripts.datasets import write_json

DEFAULT_STAGES = ((2048, 16), (2048, 40), (512, 256))
OVERLOAD = {"429 router_busy", "503 deployment_unavailable"}
# Leave room below Uvicorn's default five-second idle timeout.
CLIENT_KEEPALIVE_SECONDS = 2.0


@dataclass(frozen=True, slots=True)
class Sample:
    code: str
    elapsed_ms: float
    before_write_ms: float | None
    request_id: str | None = None
    stop_reason: str | None = None
    model: str | None = None
    completion_tokens: int | None = None


def parse_stage(value: str) -> tuple[int, int]:
    try:
        requests, concurrency = map(int, value.split(":"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("use REQUESTS:CONCURRENCY") from exc
    if not 1 <= concurrency <= requests:
        raise argparse.ArgumentTypeError("require 1 <= concurrency <= requests")
    return requests, concurrency


async def sample(client, url, headers, index, json_every, timeout, prompts, output_tokens, temperature):
    prompt = prompts[index % len(prompts)]
    body = {"model": "auto", "messages": [{"role": "user", "content": prompt}], "max_tokens": output_tokens}
    if temperature is not None:
        body["temperature"] = temperature
    if json_every and index % json_every == 0:
        body["response_format"] = {"type": "json_object"}

    before_write = None

    async def trace(event, _details):
        nonlocal before_write
        if event == "http11.send_request_headers.started" and before_write is None:
            before_write = (perf_counter() - start) * 1000

    start = perf_counter()
    try:
        async with asyncio.timeout(timeout):
            response = await client.post(url, headers=headers, json=body, extensions={"trace": trace})
    except (httpx.HTTPError, TimeoutError) as exc:
        return Sample(type(exc).__name__, (perf_counter() - start) * 1000, before_write, stop_reason="transport_failure")

    elapsed = (perf_counter() - start) * 1000
    request_id = response.headers.get("X-Request-ID") or None
    stop_reason = None if request_id else "missing_request_id"
    try:
        result = response.json()
    except ValueError:
        result = None
    if not isinstance(result, dict):
        return Sample(f"{response.status_code} invalid_response", elapsed, before_write, request_id, stop_reason)
    if response.status_code == 200:
        choices = result.get("choices")
        model = result.get("model")
        if not request_id or not isinstance(choices, list) or not choices or not isinstance(model, str) or not model:
            return Sample("200 invalid_response", elapsed, before_write, request_id, stop_reason)
        choice = choices[0]
        if isinstance(choice, dict) and choice.get("finish_reason") == "content_filter":
            return Sample("200 content_filter", elapsed, before_write, request_id)
        message = choice.get("message") if isinstance(choice, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            return Sample("200 empty_completion", elapsed, before_write, request_id)
        usage = result.get("usage")
        count = usage.get("completion_tokens") if isinstance(usage, dict) else None
        tokens = count if type(count) is int and count >= 0 else None
        return Sample("200", elapsed, before_write, request_id, model=model, completion_tokens=tokens)

    error = result.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    status = f"{response.status_code} {code}" if isinstance(code, str) else str(response.status_code)
    return Sample(status, elapsed, before_write, request_id, stop_reason)


async def run_stage(clients, urls, headers, requests, concurrency, pool_size, json_every, timeout, seen_ids,
                    *, prompts=("load",), output_tokens=16, temperature=None):
    indices = iter(range(requests))
    stop_reason = None

    async def lane(client):
        nonlocal stop_reason
        rows = []
        while stop_reason is None:
            index = next(indices, None)
            if index is None:
                break
            url = urls[index % len(urls)]
            reply = await sample(
                client, url, headers, index, json_every, timeout, prompts, output_tokens, temperature,
            )
            rows.append((url, reply))
            stop_reason = stop_reason or reply.stop_reason
        return rows

    start = perf_counter()
    async with asyncio.TaskGroup() as group:
        lanes = [group.create_task(lane(clients[index // pool_size])) for index in range(concurrency)]
    rows = [row for completed in lanes for row in completed.result()]
    elapsed = perf_counter() - start
    counts = Counter(reply.code for _, reply in rows)
    by_gateway = {url: Counter() for url in urls}
    duplicates = 0
    for url, reply in rows:
        by_gateway[url][reply.code] += 1
        if reply.request_id is not None:
            duplicates += reply.request_id in seen_ids
            seen_ids.add(reply.request_id)
    before_write = [reply.before_write_ms for _, reply in rows if reply.before_write_ms is not None]
    successful = [reply for _, reply in rows if reply.code == "200"]
    completion_tokens = [reply.completion_tokens for reply in successful if reply.completion_tokens is not None]
    return {
        "requests": requests,
        "concurrency": concurrency,
        "attempted": len(rows),
        "stop_reason": stop_reason,
        "seconds": round(elapsed, 3),
        "responses": dict(counts),
        "responses_by_gateway": {url: dict(responses) for url, responses in by_gateway.items()},
        "successful_requests_per_second": round(counts["200"] / elapsed, 2),
        "successful_models": dict(Counter(reply.model for reply in successful)),
        "completion_usage_samples": len(completion_tokens),
        "completion_tokens_per_second": round(sum(completion_tokens) / elapsed, 2) if completion_tokens else None,
        "all_roundtrip": _distribution([reply.elapsed_ms for _, reply in rows]),
        "successful_roundtrip": _distribution([reply.elapsed_ms for reply in successful]),
        "overload_roundtrip": _distribution([reply.elapsed_ms for _, reply in rows if reply.code in OVERLOAD]),
        "client_before_write": _distribution(before_write),
        "client_before_write_missing": len(rows) - len(before_write),
        "duplicate_response_ids": duplicates,
    }


async def stress(args):
    targets = [_endpoint(gateway, allow_remote=False) for gateway in args.gateway]
    urls = [target + "/v1/chat/completions" for target in targets]
    headers = _key("ROUTER_API_KEY") | {
        "X-Router-Privacy": "local-only",
        "X-Router-Max-Cost-Micros": str(args.request_cap_micros),
    }
    max_concurrency = max(concurrency for _, concurrency in args.stage)
    report = {
        "gateways": targets, "pool_size": args.pool_size, "requested_stages": args.stage,
        "request_cap_micros": args.request_cap_micros, "timeout_seconds": args.timeout_seconds,
        "declared_request_caps_usd_micros": sum(requests for requests, _ in args.stage) * args.request_cap_micros,
        "json_every": args.json_every, "httpx": httpx.__version__, "httpcore": version("httpcore"),
        "client_keepalive_expiry_seconds": CLIENT_KEEPALIVE_SECONDS,
        "prompt_count": len(args.prompt), "output_tokens": args.output_tokens, "temperature": args.temperature,
        "stages": [],
    }
    seen_ids = set()
    async with AsyncExitStack() as stack:
        clients = []
        for start in range(0, max_concurrency, args.pool_size):
            width = min(args.pool_size, max_concurrency - start)
            limits = httpx.Limits(max_connections=width, max_keepalive_connections=width,
                                  keepalive_expiry=CLIENT_KEEPALIVE_SECONDS)
            clients.append(await stack.enter_async_context(httpx.AsyncClient(
                limits=limits, timeout=args.timeout_seconds, follow_redirects=False, trust_env=False,
            )))
        for requests, concurrency in args.stage:
            stage = await run_stage(clients, urls, headers, requests, concurrency, args.pool_size,
                                    args.json_every, args.timeout_seconds, seen_ids, prompts=args.prompt,
                                    output_tokens=args.output_tokens, temperature=args.temperature)
            report["stages"].append(stage)
            write_json(args.output, report)
            if stage["stop_reason"]:
                break
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", action="append", required=True, help="Loopback gateway origin. Repeat for replicas.")
    parser.add_argument("--stage", action="append", type=parse_stage, metavar="REQUESTS:CONCURRENCY")
    parser.add_argument("--pool-size", type=int, default=8, help="Concurrent request lanes per HTTP pool")
    parser.add_argument("--request-cap-micros", type=int, required=True)
    parser.add_argument("--timeout-seconds", type=float, default=30)
    parser.add_argument("--json-every", type=int, default=0, help="Request JSON mode every N prompts, or 0 for text only")
    parser.add_argument("--prompt", action="append", help="Repeat to cycle through a workload of synthetic prompts")
    parser.add_argument("--output-tokens", type=int, default=16)
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--output", type=Path, default=Path("artifacts/gateway-stress.json"))
    args = parser.parse_args()
    args.stage = args.stage or DEFAULT_STAGES
    args.prompt = args.prompt or ["load"]
    if args.pool_size < 1 or min(args.request_cap_micros, args.json_every) < 0 or not 0 < args.timeout_seconds <= 120:
        parser.error("use a positive pool size, nonnegative cap and JSON frequency, and timeout between 0 and 120 s")
    if not 1 <= args.output_tokens <= 131072 or any(not prompt.strip() for prompt in args.prompt):
        parser.error("use nonempty prompts and an output cap from 1 to 131072 tokens")
    if args.temperature is not None and not 0 <= args.temperature <= 2:
        parser.error("temperature must be between 0 and 2")
    try:
        report = asyncio.run(stress(args))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")
    for stage in report["stages"]:
        print(f"Concurrency {stage['concurrency']}  {stage['responses']}  "
              f"all p95 {stage['all_roundtrip']['p95_ms']} ms  "
              f"successful p95 {stage['successful_roundtrip']['p95_ms']} ms")
    print(f"Report at {args.output}")
    if any((set(stage["responses"]) - ({"200"} | OVERLOAD) or not stage["responses"].get("200")
            or stage["duplicate_response_ids"] or stage["stop_reason"])
           for stage in report["stages"]):
        parser.exit(1, "unexpected responses, invalid request IDs, or a stage with no successful requests\n")


if __name__ == "__main__":
    main()
