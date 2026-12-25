"""Load a versioned, exact-model benchmark catalog into memory."""
import hashlib
from pathlib import Path

from pydantic import Field

from app.config import Task
from app.contracts import Contract

MAX_CATALOG_BYTES = 8_000_000


class BenchmarkScore(Contract):
    score: float = Field(ge=0, le=1)
    source: str = Field(min_length=1, max_length=300)
    benchmark: str | None = Field(default=None, max_length=120)
    revision: str | None = Field(default=None, max_length=120)
    metric: str | None = Field(default=None, max_length=120)
    sample_count: int | None = Field(default=None, ge=1)

    @property
    def scale(self) -> str:
        return f"benchmark:{self.benchmark or self.source}:{self.metric or ''}:{self.revision or ''}"


class ModelEvidence(Contract):
    tasks: dict[Task, BenchmarkScore] = Field(min_length=1, max_length=7)


class BenchmarkCatalog(Contract):
    version: int = Field(ge=1, le=1)
    models: dict[str, ModelEvidence] = Field(max_length=10_000)

    @classmethod
    def load(cls, path: str | Path) -> tuple["BenchmarkCatalog", str]:
        with Path(path).open("rb") as file:
            raw = file.read(MAX_CATALOG_BYTES + 1)
        if len(raw) > MAX_CATALOG_BYTES:
            raise ValueError("benchmark catalog exceeds the permitted size")
        return cls.model_validate_json(raw), hashlib.sha256(raw).hexdigest()

    def lookup(self, model: str, task: str) -> BenchmarkScore | None:
        entry = self.models.get(model)
        if entry is None:
            return None
        if task in entry.tasks:
            return entry.tasks[task]
        return None
