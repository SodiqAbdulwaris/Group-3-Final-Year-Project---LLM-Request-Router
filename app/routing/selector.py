"""Prompt analysis, feasibility checks and deterministic model selection."""
from dataclasses import asdict, dataclass
from decimal import ROUND_CEILING

from app.config import Deployment, Settings
from app.contracts import ChatRequest

from routing_model import classify


@dataclass(frozen=True)
class Policy:
    local_only: bool
    deadline_ms: int
    cost_cap: int
    quality_floor: float


@dataclass(frozen=True)
class Candidate:
    id: str
    reject: str | None
    quality: float | None
    evidence: str
    estimated_cost_usd_micros: int
    reserve_usd_micros: int
    latency_ms: int

    def public(self) -> dict:
        return asdict(self)


def cost(deployment: Deployment, input_tokens: int, output_tokens: int) -> int:
    exact = (deployment.input_micros_per_token * input_tokens
             + deployment.output_micros_per_token * output_tokens)
    return int(exact.to_integral_value(rounding=ROUND_CEILING))


def estimate_input(request: ChatRequest) -> int:
    # UTF-8 byte count is deliberately conservative for common byte-based tokenizers.
    return 16 + sum(8 + len(m.content.encode("utf-8")) for m in request.messages)


def analyse(request: ChatRequest) -> tuple[str, str, int]:
    # The most recent user message defines intent. The entire history counts toward context.
    prompt = next((m.content for m in reversed(request.messages) if m.role == "user"),
                  request.messages[-1].content)
    return prompt, classify(prompt), estimate_input(request)


def rank(
    settings: Settings, request: ChatRequest, policy: Policy, task: str, input_tokens: int,
    predicted: dict[str, float], availability: dict[str, tuple[bool, int]], remaining_ms: int,
    remaining_budget: int, attempted: set[str],
) -> tuple[list[Candidate], list[Candidate]]:
    candidates = []
    output = request.output_tokens
    for d in settings.deployments:
        available, latency = availability[d.id]
        score = predicted.get(d.id)
        evidence = "learned"
        if score is None:
            score = d.quality.get(task, d.quality.get("general"))
            evidence = "operator_prior" if score is not None else "insufficient"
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
                  and (request.top_p is not None or request.temperature > 1))):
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
        candidates.append(Candidate(d.id, reason, score, evidence, expected, reserve, latency))
    eligible = sorted(
        (c for c in candidates if c.reject is None),
        key=lambda c: (c.estimated_cost_usd_micros, c.latency_ms, -(c.quality or 0), c.id),
    )
    return candidates, eligible
