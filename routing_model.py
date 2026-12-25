"""Bounded, dependency-free suitability inference shared by serving and replay."""
from __future__ import annotations

import hashlib
import heapq
import json
import math
import re
from collections import defaultdict
from pathlib import Path

TASKS = ("code", "math", "writing", "summarization", "general", "reasoning", "extraction")
_RULES = tuple(
    (task, re.compile(pattern, re.IGNORECASE))
    for task, pattern in (
        ("extraction", r"\b(extract|structured data|parse into|json schema|named entities)\b"),
        ("summarization", r"\b(summari[sz]\w*|tl;dr|abstract of|condense)\b"),
        ("code", r"```|\b(python|javascript|typescript|sql|function|debug|stack trace|algorithm|refactor)\b"),
        ("math", r"\b(calculate|equation|derivative|integral|probability|solve for|percentage|arithmetic)\b|\d\s*[+*/=]\s*\d"),
        ("reasoning", r"\b(analy[sz]e|compare|trade.off|reasoning|evaluate|step.by.step|deduc\w*|prove|diagnos\w*)\b"),
        ("writing", r"\b(write|draft|rewrite|compose|translate|email|story)\b"),
    )
)
_TOKEN = re.compile(r"[^\W_]{2,24}", re.UNICODE)
DIMENSIONS = 192
MAX_INDEX = 384
MAX_MODELS = 64
_MAX_INPUT = 8192
_MAX_ARTIFACT_BYTES = 8_000_000


def _sample(prompt: str) -> str:
    if len(prompt) <= _MAX_INPUT:
        return prompt
    half = _MAX_INPUT // 2
    return prompt[:half] + "\n" + prompt[-half:]


def classify(prompt: str) -> str:
    """Return an inexpensive task label from the visible text."""
    sample = _sample(prompt)
    return next((task for task, rule in _RULES if rule.search(sample)), "general")


COMPLEX_SIGNALS = re.compile(
    r"\b(multi.step|step.by.step|prove|debug|refactor|edge cases|trade.offs|security review|optimi[sz]e)\b",
    re.IGNORECASE,
)
QUICK_ARITHMETIC = re.compile(
    r"(?:what is |calculate )?-?\d+(?:\.\d+)?\s*[+*/×÷-]\s*-?\d+(?:\.\d+)?[?.]?", re.IGNORECASE,
)


def prompt_demand(prompt: str, task: str, input_tokens: int, message_count: int = 1) -> tuple[str, float]:
    if (task == "reasoning" or COMPLEX_SIGNALS.search(_sample(prompt))
            or input_tokens >= 1600 or message_count >= 8):
        return "complex", 0.80
    if input_tokens <= 200 and (task not in {"code", "math"} or QUICK_ARITHMETIC.fullmatch(prompt.strip())):
        return "quick", 0.50
    return "standard", 0.65


def benchmark_margin(target: float) -> float:
    return {0.50: 0.15, 0.65: 0.08}.get(target, 0.03)


def rank_automatic(cheapest: list[str], quality: dict[str, float],
                   scales: dict[str, str | None], target: float) -> list[str]:
    groups = defaultdict(list)
    preferred = set()
    for model in cheapest:
        if model not in quality:
            continue
        scale = scales[model]
        groups[scale].append(model)
        if not (scale or "").startswith("benchmark:") and quality[model] >= target:
            preferred.add(model)

    for scale, comparable in groups.items():
        if (scale or "").startswith("benchmark:") and len(comparable) > 1:
            best = max(quality[model] for model in comparable)
            preferred.update(model for model in comparable if best - quality[model] <= benchmark_margin(target) + 1e-12)

    if not preferred:
        comparable = max(groups.values(), key=len, default=[])
        # An out-of-scale score is not evidence of superiority.
        if len(comparable) > 1:
            best = max(quality[model] for model in comparable)
            preferred.update(model for model in comparable if best - quality[model] <= .03 + 1e-12)
    return [*(model for model in cheapest if model in preferred),
            *(model for model in cheapest if model not in preferred)]

def embedding(prompt: str) -> dict[int, float]:
    """Signed, L2-normalized feature hashing over word unigrams and bigrams."""
    words = _TOKEN.findall(_sample(prompt).casefold())
    if len(words) > 192:
        words = words[:96] + words[-96:]
    if not words:
        return {}
    values: dict[int, float] = {}
    ngrams = words + [a + " " + b for a, b in zip(words, words[1:])]
    for term in ngrams:
        digest = hashlib.blake2s(term.encode(), digest_size=4).digest()
        index = int.from_bytes(digest, "big") % DIMENSIONS
        values[index] = values.get(index, 0) + (1 if digest[0] & 1 else -1)
    norm = math.sqrt(sum(value * value for value in values.values()))
    return {index: value / norm for index, value in values.items() if value}


def features(prompt: str, task: str, *, metadata: bool = True, lexical: bool = True) -> dict[int, float]:
    vector = embedding(prompt) if lexical else {}
    if metadata:
        vector[DIMENSIONS + TASKS.index(task)] = 1.0
        vector[DIMENSIONS + len(TASKS)] = min(math.log1p(len(prompt)) / 10.0, 1.0)
    return vector


def sigmoid(logit: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(logit, 30.0))))


def calibrated(probability: float, scale: float, offset: float) -> float:
    p = max(1e-6, min(probability, 1 - 1e-6))
    return sigmoid(scale * math.log(p / (1 - p)) + offset)


def _number(value: object, low: float, high: float, name: str) -> float:
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"invalid suitability artifact {name}")
    return float(value)


class Predictor:
    """A frozen per-model predictor with a bounded approximate lexical index."""

    def __init__(self, artifact: dict):
        if not isinstance(artifact, dict) or type(artifact.get("version")) is not int or artifact["version"] != 1:
            raise ValueError("unsupported suitability artifact version")
        self.revision: str | None = None
        self.metadata = artifact.get("metadata")
        if type(self.metadata) is not bool:
            raise ValueError("invalid suitability artifact metadata flag")

        self.lexical = artifact.get("lexical", True)
        if type(self.lexical) is not bool:
            raise ValueError("invalid suitability artifact lexical flag")

        raw_models = artifact.get("models")
        if not isinstance(raw_models, dict) or not 1 <= len(raw_models) <= MAX_MODELS:
            raise ValueError("invalid suitability artifact model count")
        self.models = {}
        for name, model in raw_models.items():
            if not isinstance(name, str) or not name or len(name) > 128 or not isinstance(model, dict):
                raise ValueError("invalid suitability artifact model")
            raw_weights = model.get("weights")
            expected_weights = DIMENSIONS + (len(TASKS) + 1 if self.metadata else 0)
            if not isinstance(raw_weights, list) or len(raw_weights) != expected_weights:
                raise ValueError("invalid suitability artifact weights")
            task_scores = model.get("task_scores")
            if not isinstance(task_scores, dict) or not set(task_scores) <= set(TASKS):
                raise ValueError("invalid suitability artifact task probabilities")
            self.models[name] = {
                "prior": _number(model.get("prior"), 0, 1, "prior"),
                "task_scores": {k: _number(v, 0, 1, "task probability") for k, v in task_scores.items()},
                "intercept": _number(model.get("intercept"), -30, 30, "intercept"),
                "weights": [_number(v, -30, 30, "weight") for v in raw_weights],
                "scale": _number(model.get("scale"), 0.05, 10, "calibration scale"),
                "offset": _number(model.get("offset"), -10, 10, "calibration offset"),
            }

        index = artifact.get("retrieval")
        if not isinstance(index, dict):
            raise ValueError("invalid suitability artifact retrieval settings")
        self.weight = _number(index.get("weight"), 0, 1, "retrieval weight")
        self.threshold = _number(index.get("threshold"), 0.05, 1, "similarity threshold")
        self.k = index.get("k")
        entries = index.get("entries")
        if type(self.k) is not int or not 1 <= self.k <= 32 or not isinstance(entries, list) or len(entries) > MAX_INDEX:
            raise ValueError("invalid suitability artifact index size")
        self.entries = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("invalid suitability artifact index entry")
            vector, outcomes = entry.get("vector"), entry.get("scores")
            if not isinstance(vector, list) or not 1 <= len(vector) <= DIMENSIONS:
                raise ValueError("invalid suitability artifact vector")
            sparse: dict[int, float] = {}
            for term in vector:
                if not isinstance(term, list) or len(term) != 2 or type(term[0]) is not int:
                    raise ValueError("invalid suitability artifact vector coordinate")
                index_id, value = term
                if not 0 <= index_id < DIMENSIONS or index_id in sparse:
                    raise ValueError("invalid suitability artifact vector index")
                sparse[index_id] = _number(value, -1, 1, "vector value")
            if not math.isclose(sum(v * v for v in sparse.values()), 1.0, abs_tol=1e-4):
                raise ValueError("invalid suitability artifact vector norm")
            if not isinstance(outcomes, dict) or set(outcomes) != self.models.keys():
                raise ValueError("invalid suitability artifact aligned outcomes")
            scores = {name: _number(value, 0, 1, "outcome") for name, value in outcomes.items()}
            self.entries.append((sparse, scores))

    @classmethod
    def load(cls, path: str | Path) -> Predictor:
        with Path(path).open("rb") as file:
            raw = file.read(_MAX_ARTIFACT_BYTES + 1)
        if len(raw) > _MAX_ARTIFACT_BYTES:
            raise ValueError("suitability artifact exceeds maximum size")
        predictor = cls(json.loads(raw))
        predictor.revision = hashlib.sha256(raw).hexdigest()
        return predictor

    def rule_scores(self, task: str) -> dict[str, float]:
        return {name: model["task_scores"].get(task, model["prior"]) for name, model in self.models.items()}

    def _similar(self, vector: dict[int, float]) -> dict[str, float]:
        if not self.entries or not vector:
            return {}
        matches = []
        for ordinal, (sample, scores) in enumerate(self.entries):
            similarity = sum(value * vector.get(index, 0) for index, value in sample.items())
            if similarity >= self.threshold:
                matches.append((similarity, ordinal, scores))
        neighbors = heapq.nlargest(self.k, matches)
        if not neighbors:
            return {}
        total = sum(weight for weight, _, _ in neighbors)
        return {
            name: sum(weight * scores[name] for weight, _, scores in neighbors) / total
            for name in self.models
        }

    def raw_scores(self, prompt: str, task: str, *, retrieve: bool = True) -> tuple[dict[str, float], dict[str, float]]:
        vector = features(prompt, task, metadata=self.metadata)
        lexical = {index: value for index, value in vector.items() if index < DIMENSIONS}
        linear = {
            name: sigmoid(model["intercept"] + sum(model["weights"][i] * value for i, value in vector.items() if self.lexical or i >= DIMENSIONS))
            for name, model in self.models.items()
        }
        neighbors = self._similar(lexical) if retrieve else {}
        return linear, neighbors

    def predict(self, prompt: str, task: str | None = None) -> dict[str, float]:
        task = task if task in TASKS else classify(prompt)
        linear, neighbors = self.raw_scores(prompt, task, retrieve=self.weight > 0)
        return {
            name: calibrated(
                probability + self.weight * (neighbors.get(name, probability) - probability),
                self.models[name]["scale"],
                self.models[name]["offset"],
            )
            for name, probability in linear.items()
        }
