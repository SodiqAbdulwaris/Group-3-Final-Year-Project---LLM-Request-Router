"""Measure paired, non-streaming direct and gateway requests to one deployment."""
from __future__ import annotations

import argparse
import ipaddress
import math
import os
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

import httpx

from scripts.datasets import write_json

_PROMPTS = (
    "Reply with one sentence thanking a colleague for helping with a workshop.",
    "Calculate the sum of eight and twelve. Respond with just the number.",
    "Summarize this in one sentence: The library will close at four on Friday for maintenance.",
    "Extract the fruit names from this list: apple, metal, orange, glass.",
    "Explain one trade-off between saving water and maintaining a garden.",
)


def _endpoint(url: str, allow_remote: bool) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
        raise ValueError("use an HTTP(S) endpoint without embedded credentials")
    if parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("endpoint URL must not contain userinfo, a query, or a fragment")
    try:
        loopback = ipaddress.ip_address(parsed.hostname).is_loopback
    except ValueError:
        loopback = parsed.hostname.lower() == "localhost"
    if not loopback and (not allow_remote or parsed.scheme != "https"):
        raise ValueError("a non-loopback endpoint requires HTTPS and explicit --allow-remote")
    return url.rstrip("/")


def _key(name: str, *, required: bool = True) -> dict[str, str]:
    value = os.getenv(name)
    if not value and required:
        raise ValueError(f"set the {name} environment variable")
    return {"Authorization": f"Bearer {value}"} if value else {}


def _post(client, url: str, payload: dict, headers: dict[str, str]) -> tuple[dict, dict, str | None]:
    started = perf_counter()
    try:
        response = client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        return {"status": type(exc).__name__, "elapsed_ms": (perf_counter() - started) * 1000}, {}, None
    measurement = {"status": response.status_code, "elapsed_ms": (perf_counter() - started) * 1000}
    if response.status_code != 200:
        return measurement, {}, None
    try:
        document = response.json()
    except ValueError:
        return measurement | {"status": "invalid_response"}, {}, None
    if not isinstance(document, dict):
        return measurement | {"status": "invalid_response"}, {}, None
    usage = document.get("usage")
    if isinstance(usage, dict):
        for field in ("prompt_tokens", "completion_tokens"):
            if type(usage.get(field)) is int and usage[field] >= 0:
                measurement[field] = usage[field]
    return measurement, document, response.headers.get("x-request-id")


def _distribution(values: list[float]) -> dict:
    values = sorted(values)
    return {
        "samples": len(values),
        "p50_ms": round(values[math.ceil(0.50 * len(values)) - 1], 3) if values else None,
        "p95_ms": round(values[math.ceil(0.95 * len(values)) - 1], 3) if values else None,
    }


def benchmark(args) -> dict:
    gateway = _endpoint(args.gateway, args.allow_remote)
    direct = _endpoint(args.direct, args.allow_remote)
    offered = args.pairs + args.warmup
    declared_reservation = offered * (args.router_cap_micros + args.direct_cap_micros)
    if declared_reservation > args.total_cap_micros:
        raise ValueError("declared gateway and direct ceilings exceed the run cap including warmups")
    if not 1 <= args.pairs <= 200 or not 0 <= args.warmup <= 20 or not 1 <= args.output_tokens <= 512:
        raise ValueError("pairs must be 1–200, warmups 0–20, and output tokens 1–512")

    gateway_headers = _key("ROUTER_API_KEY") | {
        "X-Router-Max-Cost-Micros": str(args.router_cap_micros),
    }
    if args.local_only:
        gateway_headers["X-Router-Privacy"] = "local-only"
    direct_headers = _key(args.direct_key_env, required=False)
    diagnostics = []
    previews = []
    with httpx.Client(timeout=args.timeout_seconds, follow_redirects=False, trust_env=False) as client:
        for index in range(offered):
            message = [{"role": "user", "content": _PROMPTS[index % len(_PROMPTS)]}]
            router_body = {"model": "auto", "messages": message, "max_tokens": args.output_tokens}
            direct_body = {"model": args.provider_model, "messages": message,
                           args.direct_output_limit_field: args.output_tokens}
            preview, planned, _ = _post(client, gateway + "/v1/route", router_body, gateway_headers)
            if preview["status"] != 200 or planned.get("selected") != args.deployment:
                if index < args.warmup:
                    raise ValueError(f"gateway preview during warmup did not select {args.deployment!r}")
                diagnostics.append({"pair": index - args.warmup, "preview": preview, "matched": False,
                                    "reason": "preview did not select the target deployment"})
                continue
            if index >= args.warmup:
                previews.append(preview["elapsed_ms"])
            calls = [
                ("direct", direct + "/v1/chat/completions", direct_body, direct_headers),
                ("gateway", gateway + "/v1/chat/completions", router_body, gateway_headers),
            ]
            if index % 2:
                calls.reverse()
            results = {
                name: _post(client, url, body, headers)
                for name, url, body, headers in calls
            }
            d_measure, d_result, _ = results["direct"]
            g_measure, g_result, request_id = results["gateway"]
            provider_model = d_result.get("model")
            matches = (
                d_measure["status"] == g_measure["status"] == 200
                and isinstance(d_result.get("choices"), list) and bool(d_result["choices"])
                and isinstance(g_result.get("choices"), list) and bool(g_result["choices"])
                and isinstance(provider_model, str) and provider_model in {args.provider_model, args.direct_reported_model}
                and g_result.get("model") == args.deployment
            )
            if index < args.warmup:
                if not matches:
                    raise ValueError(f"warmup pair was not matched (direct {d_measure['status']}, gateway {g_measure['status']})")
                continue
            diagnostics.append({"pair": index - args.warmup, "direct": d_measure, "gateway": g_measure,
                                "gateway_request_id": request_id, "matched": matches})

    direct_times = [item["direct"]["elapsed_ms"] for item in diagnostics if item["matched"]]
    gateway_times = [item["gateway"]["elapsed_ms"] for item in diagnostics if item["matched"]]
    return {
        "deployment": args.deployment, "requested_provider_model": args.provider_model,
        "warmups_excluded": args.warmup, "measured_pairs_offered": args.pairs,
        "matched_pairs": len(gateway_times), "declared_total_cap_usd_micros": args.total_cap_micros,
        "upper_bound_declared_by_operator_usd_micros": declared_reservation,
        "gateway_request_cap_usd_micros": args.router_cap_micros,
        "direct_attempt_estimate_usd_micros": args.direct_cap_micros,
        "router_preview_roundtrip": _distribution(previews),
        "matched_gateway_roundtrip": _distribution(gateway_times),
        "matched_direct_roundtrip": _distribution(direct_times),
        "matched_gateway_minus_direct_roundtrip": _distribution([g - d for g, d in zip(gateway_times, direct_times)]),
        "pairs": diagnostics,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", default="http://127.0.0.1:8000")
    parser.add_argument("--direct", required=True, help="Base URL before /v1 for the same provider and model")
    parser.add_argument("--deployment", required=True, help="Gateway deployment ID")
    parser.add_argument("--provider-model", required=True)
    parser.add_argument("--direct-reported-model", help="Pinned provider response ID when it differs from provider-model")
    parser.add_argument("--direct-key-env", default="DIRECT_API_KEY")
    parser.add_argument("--direct-output-limit-field", choices=["max_tokens", "max_completion_tokens"], default="max_tokens")
    parser.add_argument("--pairs", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--timeout-seconds", type=float, default=60)
    parser.add_argument("--output-tokens", type=int, default=32)
    parser.add_argument("--total-cap-micros", type=int, required=True)
    parser.add_argument("--router-cap-micros", type=int, required=True)
    parser.add_argument("--direct-cap-micros", type=int, required=True)
    parser.add_argument("--local-only", action="store_true")
    parser.add_argument("--allow-remote", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("artifacts/live-pairs.json"))
    args = parser.parse_args()
    if min(args.total_cap_micros, args.router_cap_micros, args.direct_cap_micros) < 0:
        parser.error("cost ceilings must be nonnegative USD micros")
    if not 0 < args.timeout_seconds <= 120:
        parser.error("timeout must be greater than zero and at most 120 seconds")
    try:
        result = benchmark(args)
        write_json(args.output, result)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(f"{result['matched_pairs']} of {result['measured_pairs_offered']} measured pairs matched. Report at {args.output}")
    if result["matched_pairs"] == 0:
        parser.exit(1, "no matched pairs; check preview selection and provider status\n")


if __name__ == "__main__":
    main()
