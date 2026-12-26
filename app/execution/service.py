"""Bounded dispatch with re-selection and a pre-dispatch spend reservation."""
import asyncio
import hashlib
import json
import logging
from time import monotonic
from uuid import UUID, uuid4

from app.adapters import fake, openai
from app.adapters.client import ProviderClient
from app.adapters.openai import ProviderFailure
from app.config import Settings
from app.contracts import ChatRequest, Completion, Usage
from app.execution.health import Health
from app.routing.selector import Policy, analyse, cost, demand, rank
from app.storage.ledger import WorkspaceBudgetUnavailable
from routing_model import benchmark_margin

log = logging.getLogger(__name__)


class RouteError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


class Router:
    def __init__(self, settings: Settings, ledger, client: ProviderClient, keys: dict, predictor=None,
                 catalog=None, catalog_revision: str | None = None, *, calibration: dict | None = None):
        self.settings = settings
        self.ledger = ledger
        self.client = client
        self.keys = keys
        self.predictor = predictor
        self.catalog = catalog
        self.catalog_revision = catalog_revision
        self.calibration = calibration or {}
        policy_material = settings.model_dump(mode="json")
        if settings.allowed_locations is not None:
            policy_material["allowed_locations"] = sorted(settings.allowed_locations)
        policy_material["predictor_revision"] = getattr(predictor, "revision", None)
        policy_material["benchmark_revision"] = catalog_revision
        if self.calibration:
            policy_material["calibration"] = self.calibration
        self.policy_revision = hashlib.sha256(json.dumps(policy_material, sort_keys=True).encode()).hexdigest()
        self.registry = {d.id: d for d in settings.deployments}
        self.health = {
            d.id: Health(settings.breaker_failures, settings.breaker_cooldown_seconds, d.concurrency)
            for d in settings.deployments
        }

    def availability(self):
        return {
            key: (health.available, max(self.registry[key].latency_ms, int(health.latency_ms or 0)))
            for key, health in self.health.items()
        }

    async def features(self, request):
        prompt, task, tokens = analyse(request)
        predicted = {}
        if self.predictor and self.settings.quality_mode == "task":
            predicted = self.predictor.rule_scores(task)
        elif self.predictor and self.settings.quality_mode == "hybrid":
            predicted = await asyncio.to_thread(self.predictor.predict, prompt, task)
        return task, tokens, predicted

    async def preview(self, request: ChatRequest, policy: Policy) -> dict:
        task, tokens, predicted = await self.features(request)
        complexity, target = demand(request, task, tokens)
        candidates, eligible = rank(self.settings, request, policy, task, tokens, predicted,
                                    self.availability(), policy.deadline_ms, policy.cost_cap, set(), self.catalog, target,
                                    self.calibration)
        return {
            "mode": policy.mode, "difficulty": complexity,
            "target_quality": target if policy.mode == "auto" else None,
            "benchmark_score_margin": benchmark_margin(target) if policy.mode == "auto" else None,
            "benchmark_revision": self.catalog_revision,
            "task": task, "estimated_input_tokens": tokens, "output_token_limit": request.output_tokens,
            "selected": eligible[0].id if eligible else None, "policy_revision": self.policy_revision, "candidates": [c.public() for c in candidates],
        }

    async def run(self, request: ChatRequest, request_id: UUID, policy: Policy, start: float,
                  *, calibration_probe: tuple[UUID, str] | None = None) -> Completion:
        settings = self.settings
        if calibration_probe:
            settings = settings.model_copy(update={"deployments": (self.registry[calibration_probe[1]],), "max_attempts": 1})
        task, tokens, predicted = await self.features(request)
        complexity, target = demand(request, task, tokens)
        deadline = start + policy.deadline_ms / 1000
        remaining_budget = policy.cost_cap
        attempted: set[str] = set()
        failures = []
        rounds = []
        status, code = "failed", "internal_error"
        selected = None

        try:
            while len(attempted) < settings.max_attempts:
                remaining_ms = int((deadline - monotonic()) * 1000)
                if remaining_ms <= 0:
                    raise RouteError(504, "deadline_exceeded")
                candidates, eligible = rank(settings, request, policy, task, tokens, predicted,
                                            self.availability(), remaining_ms, remaining_budget, attempted, self.catalog, target,
                                            self.calibration)
                rounds.append({"remaining_ms": remaining_ms, "remaining_budget": remaining_budget,
                               "candidates": [c.public() for c in candidates]})
                if not eligible:
                    break
                candidate = eligible[0]
                deployment = self.registry[candidate.id]
                health = self.health[candidate.id]
                epoch = health.acquire()
                if epoch is None:
                    continue
                attempted.add(candidate.id)
                rounds[-1]["selected"] = candidate.id
                attempt_id = uuid4()
                health_result = None
                attempt_start = monotonic()
                upstream_ms = 0
                try:
                    async with asyncio.timeout(max(0, deadline - monotonic())):
                        reserved = await self.ledger.reserve(attempt_id, request_id, deployment,
                                                             candidate.reserve_usd_micros)
                    if not reserved:
                        failures.append("global_budget_exhausted")
                        continue
                    attempt_start = monotonic()
                    try:
                        # Use a bounded share of the remaining deadline so an alternate can still run.
                        time_left = deadline - attempt_start
                        timeout = min(time_left, max(candidate.latency_ms * 2 / 1000, 0.25))
                        if len(attempted) < settings.max_attempts:
                            alternate = next((c for c in eligible[1:]
                                              if c.reserve_usd_micros + candidate.reserve_usd_micros <= remaining_budget),
                                             None)
                            if alternate:
                                timeout = min(timeout, max(candidate.latency_ms / 1000,
                                                           time_left - alternate.latency_ms / 1000))
                        async with asyncio.timeout(timeout):
                            result = (await fake.complete(request, deployment.id) if deployment.kind == "demo" else
                                      await openai.complete(self.client, deployment, self.keys.get(candidate.id),
                                                            request, attempt_id))
                    except TimeoutError:
                        failure = ProviderFailure("provider_timeout", retry=True, charged=True, health_failure=True)
                    except ProviderFailure as exc:
                        failure = exc
                    else:
                        health_result = True
                        upstream_ms = int((monotonic() - attempt_start) * 1000)
                        usage = result.usage
                        actual = cost(deployment, usage.prompt_tokens, usage.completion_tokens) if usage else None
                        if deployment.kind == "demo":
                            actual = 0
                        await self.ledger.finish(
                            attempt_id, "completed" if actual is not None else "uncertain",
                            "completed", actual, usage, upstream_ms, result.upstream_request_id,
                        )
                        status, code = "completed", "completed"
                        selected = candidate.id
                        return result
                    health_result = False if failure.health_failure else None
                    actual = None if failure.charged else 0
                    await self.ledger.finish(
                        attempt_id, "uncertain" if failure.charged else "failed", failure.code,
                        actual, None, int((monotonic() - attempt_start) * 1000), failure.upstream_request_id,
                    )
                    failures.append(failure.code)
                    if failure.charged:
                        remaining_budget -= candidate.reserve_usd_micros
                    if not failure.retry:
                        raise RouteError(502, failure.code)
                except WorkspaceBudgetUnavailable:
                    failures.append("workspace_budget_exhausted")
                except TimeoutError as exc:
                    raise RouteError(504, "deadline_exceeded") from exc
                finally:
                    health.release(epoch, health_result, upstream_ms)

            if failures and set(failures) <= {"global_budget_exhausted", "workspace_budget_exhausted"}:
                code = "global_budget_exhausted" if "global_budget_exhausted" in failures else "workspace_budget_exhausted"
                raise RouteError(429, code)
            if "provider_timeout" in failures:
                raise RouteError(504, "upstream_timeout")
            if failures:
                raise RouteError(502, "upstream_unavailable")
            if any(c.reject == "unavailable" for c in candidates):
                raise RouteError(503, "deployment_unavailable")
            raise RouteError(409, "no_eligible_deployment")
        except RouteError as exc:
            status = "refused" if exc.status in {409, 429} else "failed"
            code = exc.code
            raise
        finally:
            try:
                await self.ledger.record(
                    request_id, status, code, task, int((monotonic() - start) * 1000),
                    {"policy_revision": self.policy_revision,
                     "predictor_revision": getattr(self.predictor, "revision", None),
                     "benchmark_revision": self.catalog_revision, "difficulty": complexity,
                     **({"calibration_id": str(calibration_probe[0])} if calibration_probe else {}),
                     "target_quality": target if policy.mode == "auto" else None,
                     "selected": selected, "rounds": rounds, "estimated_input_tokens": tokens, "failures": failures,
                     "policy": {"mode": policy.mode, "local_only": policy.local_only, "deadline_ms": policy.deadline_ms,
                                "cost_cap_usd_micros": policy.cost_cap, "quality_floor": policy.quality_floor}},
                )
            except Exception:
                # The gateway never logs request, provider, or database exception payloads.
                log.error("decision_write_failed request_id=%s", request_id)
