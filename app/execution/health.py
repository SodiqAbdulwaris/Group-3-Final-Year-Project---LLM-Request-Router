"""Per-worker circuit breakers and admission control."""
from dataclasses import dataclass
from time import monotonic


@dataclass(eq=False)
class Health:
    threshold: int
    cooldown: int
    capacity: int
    failures: int = 0
    reopen_at: float = 0
    probe: bool = False
    inflight: int = 0
    sample_ms: float | None = None
    sampled_at: float = 0
    epoch: int = 0

    @property
    def latency_ms(self) -> float | None:
        """Measured latency while it is recent. A model too slow to select gets no new samples,
        so an old one must expire or a single cold start would exclude it until restart."""
        return self.sample_ms if monotonic() - self.sampled_at < self.cooldown else None

    @property
    def state(self) -> str:
        if not self.reopen_at:
            return "closed"
        return "open" if monotonic() < self.reopen_at else "half-open"

    @property
    def available(self) -> bool:
        return self.inflight < self.capacity and self.state != "open" and not self.probe

    def acquire(self) -> int | None:
        if not self.available:
            return None
        self.inflight += 1
        self.probe = self.state == "half-open"
        return self.epoch

    def release(self, epoch: int, success: bool | None, elapsed_ms: int = 0) -> None:
        self.inflight -= 1
        if epoch != self.epoch:
            return
        was_probe = self.probe
        self.probe = False
        if success is True:
            self.sample_ms = (elapsed_ms if self.latency_ms is None
                              else 0.2 * elapsed_ms + 0.8 * self.latency_ms)
            self.sampled_at = monotonic()
            self.failures = 0
            self.reopen_at = 0
        elif success is False:
            self.failures += 1
            if was_probe or self.failures >= self.threshold:
                self.reopen_at = monotonic() + self.cooldown
                self.epoch += 1
