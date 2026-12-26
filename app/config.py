"""Configuration loaded once when a worker starts."""
import os
import re
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.contracts import Contract

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,79}$")]
Task = Literal["general", "code", "math", "writing", "summarization", "reasoning", "extraction"]
MAX_BUDGET = 1_000_000_000_000_000


class Deployment(Contract):
    id: Identifier
    kind: Literal["local", "hosted", "demo"]
    protocol: Literal["openai", "anthropic"] = "openai"
    base_url: str | None = None
    api_key_env: str | None = None
    model: str = Field(min_length=1, max_length=200)
    location: Identifier = "unspecified"
    context_tokens: int = Field(ge=128, le=2_000_000)
    max_output_tokens: int = Field(default=4096, ge=1, le=131072)
    input_micros_per_token: Decimal = Field(ge=0, le=100_000, decimal_places=6)
    output_micros_per_token: Decimal = Field(ge=0, le=100_000, decimal_places=6)
    latency_ms: int = Field(ge=1, le=600_000)
    quality: dict[Task, float] = Field(default_factory=dict)
    json_mode: bool = False
    concurrency: int = Field(default=16, ge=1, le=256)
    output_limit_field: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"

    @field_validator("quality")
    @classmethod
    def probabilities(cls, values):
        if any(not 0 <= score <= 1 for score in values.values()):
            raise ValueError("quality scores must be between zero and one")
        return values

    @model_validator(mode="after")
    def endpoint_policy(self):
        if self.kind != "demo":
            if not self.base_url:
                raise ValueError("a provider base_url is required")
            url = urlsplit(self.base_url)
            _ = url.port
            schemes = {"https"} if self.kind == "hosted" else {"http", "https"}
            if (url.scheme not in schemes or not url.hostname or url.username is not None
                    or url.password is not None or url.query or url.fragment
                    or any(c.isspace() for c in self.base_url)):
                raise ValueError("invalid provider base_url")
        if self.protocol == "anthropic" and self.json_mode:
            raise ValueError("the Anthropic adapter does not support JSON mode")
        if self.kind == "hosted" and not self.api_key_env:
            raise ValueError("hosted deployments require api_key_env")
        if self.api_key_env and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.api_key_env):
            raise ValueError("invalid provider environment variable name")
        return self


class Settings(Contract):
    deployments: tuple[Deployment, ...] = Field(max_length=64)
    budget_usd_micros: int = Field(ge=0, le=MAX_BUDGET)
    max_request_cost_usd_micros: int = Field(default=1_000_000, ge=0, le=MAX_BUDGET)
    default_routing_mode: Literal["auto", "budget"] = "auto"
    quality_mode: Literal["hybrid", "task", "priors"] = "hybrid"
    quality_floor: float = Field(default=0, ge=0, le=1)
    default_deadline_ms: int = Field(default=30_000, ge=100, le=120_000)
    max_deadline_ms: int = Field(default=60_000, ge=100, le=120_000)
    max_attempts: int = Field(default=3, ge=1, le=5)
    max_inflight: int = Field(default=128, ge=1, le=512)
    max_body_bytes: int = Field(default=131072, ge=1024, le=524288)
    breaker_failures: int = Field(default=3, ge=1, le=30)
    breaker_cooldown_seconds: int = Field(default=30, ge=1, le=600)
    allowed_locations: frozenset[Identifier] | None = None

    @model_validator(mode="after")
    def validate_registry(self):
        if len({d.id for d in self.deployments}) != len(self.deployments):
            raise ValueError("deployment IDs must be unique")
        if self.default_deadline_ms > self.max_deadline_ms:
            raise ValueError("default_deadline_ms exceeds the maximum")
        return self


def load_settings() -> Settings:
    path = os.getenv("ROUTER_CONFIG")
    if path:
        settings = Settings.model_validate_json(Path(path).read_bytes())
        if any(d.kind == "demo" for d in settings.deployments):
            raise ValueError("demo deployments are available only in the demo configuration")
        return settings
    fast = Deployment(
        id="fake-local", kind="demo", model="fixture", location="on-prem",
        context_tokens=131072, latency_ms=1, input_micros_per_token=0,
        output_micros_per_token=0, quality={"general": 0.6},
    )
    if os.getenv("ROUTER_DEMO_TIERS") == "1":
        strong = Deployment(
            id="fake-reasoning", kind="demo", model="fixture-strong", location="on-prem",
            context_tokens=131072, latency_ms=25, input_micros_per_token="0.05",
            output_micros_per_token="0.5", quality={"general": 0.9},
        )
        return Settings(budget_usd_micros=1_000_000, deployments=(fast, strong))
    return Settings(budget_usd_micros=0, deployments=(fast,))
