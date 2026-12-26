"""Prompt analysis, feasibility checks and deterministic model selection."""
from dataclasses import asdict, dataclass
from decimal import ROUND_CEILING
from itertools import groupby
from operator import attrgetter
from typing import Literal

from app.config import Deployment, Settings
from app.contracts import ChatRequest
from app.routing.benchmarks import BenchmarkCatalog

from routing_model import classify, prompt_demand, rank_automatic


@dataclass(frozen=True)
class Policy:
    local_only: bool
    deadline_ms: int
    cost_cap: int
    quality_floor: float
    mode: Literal["auto", "budget"] = "budget"


@dataclass(frozen=True)
class Candidate:
    id: str
    reject: str | None
    quality: float | None
    evidence: str
    estimated_cost_usd_micros: int
    reserve_usd_micros: int
    latency_ms: int
    quality_source: str | None = None
    quality_scale: str | None = None

    def public(self) -> dict:
        return asdict(self)


def cost(deployment: Deployment, input_tokens: int, output_tokens: int) -> int:
    exact = (deployment.input_micros_per_token * input_tokens
             + deployment.output_micros_per_token * output_tokens)
    return int(exact.to_integral_value(rounding=ROUND_CEILING))


def estimate_input(request: ChatRequest) -> int:
    # UTF-8 byte count is deliberately conservative for common byte-based tokenizers.
    return 16 + sum(8 + len(m.content.encode("utf-8")) for m in request.messages)


def routing_prompt(request: ChatRequest) -> str:
    return next((m.content for m in reversed(request.messages) if m.role == "user"),
                request.messages[-1].content)


def analyse(request: ChatRequest) -> tuple[str, str, int]:
    prompt = routing_prompt(request)
    return prompt, classify(prompt), estimate_input(request)


def demand(request: ChatRequest, task: str, input_tokens: int) -> tuple[str, float]:
    return prompt_demand(routing_prompt(request), task, input_tokens, len(request.messages))


def choose_order(candidates: list[Candidate], policy: Policy, target: float) -> list[Candidate]:
    ordered = sorted(
        (candidate for candidate in candidates if candidate.reject is None),
        key=lambda c: (c.estimated_cost_usd_micros, c.latency_ms, c.id),
    )
    cheapest = []
    for _, tied in groupby(ordered, attrgetter("estimated_cost_usd_micros", "latency_ms")):
        group = list(tied)
        scale = group[0].quality_scale
        if len(group) > 1 and scale is not None and all(candidate.quality_scale == scale for candidate in group):
            group.sort(key=lambda candidate: -(candidate.quality or 0))
        cheapest.extend(group)
    if policy.mode == "budget" or (
        policy.quality_floor > 0 and any(candidate.evidence == "workspace_calibration" for candidate in candidates)
    ):
        return cheapest
    by_id = {candidate.id: candidate for candidate in cheapest}
    scores = {candidate.id: candidate.quality for candidate in cheapest if candidate.quality is not None}
    scales = {candidate.id: candidate.quality_scale for candidate in cheapest}
    return [by_id[id] for id in rank_automatic(list(by_id), scores, scales, target)]


def rank(
    settings: Settings, request: ChatRequest, policy: Policy, task: str, input_tokens: int,
    predicted: dict[str, float], availability: dict[str, tuple[bool, int]], remaining_ms: int,
    remaining_budget: int, attempted: set[str],
    benchmarks: BenchmarkCatalog | None = None, target_quality: float = 0.65,
    calibration: dict[str, dict] | None = None,
) -> tuple[list[Candidate], list[Candidate]]:
    candidates = []
    output = request.output_tokens
    for d in settings.deployments:
        available, latency = availability[d.id]
        score = predicted.get(d.id)
        evidence, source, scale = "learned", None, "learned"
        benchmark = benchmarks.lookup(d.model, task) if benchmarks else None
        observed = calibration.get(d.id, {}).get(task) if calibration else None
        if observed is not None:
            score = observed["correct"] / observed["samples"]
            evidence, source, scale = "workspace_calibration", observed["run_id"], "calibration"
        elif score is None:
            if task in d.quality:
                score, evidence, scale = d.quality[task], "operator_prior", "operator"
            elif benchmark:
                score, evidence, source, scale = benchmark.score, "benchmark", benchmark.source, benchmark.scale
            elif "general" in d.quality:
                score, evidence, scale = d.quality["general"], "operator_prior", "operator"
            else:
                evidence, scale = "insufficient", None
        expected = cost(d, min(input_tokens, d.context_tokens), output)
        # Reserve the configured provider context allowance even if token estimation is off.
        reserve = cost(d, d.context_tokens, output)
        reason = None
        if d.id in attempted:
            reason = "already_attempted"
        elif ((policy.local_only and d.kind == "hosted") or
              (settings.allowed_locations is not None and d.location not in settings.allowed_locations)):
            reason = "privacy"
        elif ((request.response_format and request.response_format.type == "json_object" and not d.json_mode)
              or (d.protocol == "anthropic" and request.temperature is not None
                  and (request.top_p is not None or request.temperature > 1))
              or (d.protocol == "anthropic" and all(m.role == "system" for m in request.messages))):
            reason = "capability"
        elif input_tokens + output > d.context_tokens or output > d.max_output_tokens:
            reason = "context"
        elif not available:
            reason = "unavailable"
        elif latency > remaining_ms:
            reason = "deadline"
        elif reserve > remaining_budget:
            reason = "budget"
        elif policy.quality_floor > 0 and (score is None or score < policy.quality_floor):
            reason = "insufficient_evidence" if score is None else "quality"
        candidates.append(Candidate(d.id, reason, score, evidence, expected, reserve, latency, source, scale))
    return candidates, choose_order(candidates, policy, target_quality)
