"""In-memory token bucket. One bucket per client address."""

from __future__ import annotations

import time
from collections.abc import Callable


class TokenBucketLimiter:
    """Refills ``per_minute`` tokens over sixty seconds. A test passes the clock."""

    def __init__(self, per_minute: int, clock: Callable[[], float] | None = None) -> None:
        """Start every new address with a full bucket."""
        self.per_minute = per_minute
        self._clock = clock or time.monotonic
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str) -> bool:
        """Take one token. False means the caller should answer 429."""
        now = self._clock()
        tokens, updated = self._buckets.get(key, (float(self.per_minute), now))
        # מילוי לפי הזמן שעבר. השעון המזויף בבדיקה לא זז מעצמו
        elapsed = max(0.0, now - updated)
        tokens = min(float(self.per_minute), tokens + elapsed * (self.per_minute / 60.0))
        if tokens < 1:
            self._buckets[key] = (tokens, now)
            return False
        self._buckets[key] = (tokens - 1, now)
        return True
