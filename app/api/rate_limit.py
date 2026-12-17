"""In-memory token bucket. One bucket per client address."""

from __future__ import annotations

import time
from collections.abc import Callable


class TokenBucketLimiter:
    """Refills ``per_minute`` tokens over sixty seconds. A test passes the clock."""

    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] | None = None,
        *,
        max_buckets: int = 256,
    ) -> None:
        """Start every new address with a full bucket. The map cannot grow without a ceiling."""
        self.per_minute = per_minute
        self._clock = clock or time.monotonic
        self._max_buckets = max_buckets
        self._buckets: dict[str, tuple[float, float]] = {}

    def bucket_count(self) -> int:
        """How many keys are stored. Tests use this to prove the map stays bounded."""
        return len(self._buckets)

    def allow(self, key: str) -> bool:
        """Take one token. False means the caller should answer 429."""
        now = self._clock()
        # פינוי לפני הוספה, כדי שמפתח חדש לא יגדיל את המפה בלי גבול
        self._evict(now, keep=key)
        tokens, updated = self._buckets.get(key, (float(self.per_minute), now))
        # מילוי לפי הזמן שעבר. השעון המזויף בבדיקה לא זז מעצמו
        elapsed = max(0.0, now - updated)
        tokens = min(float(self.per_minute), tokens + elapsed * (self.per_minute / 60.0))
        if tokens < 1:
            self._buckets[key] = (tokens, now)
            return False
        self._buckets[key] = (tokens - 1, now)
        return True

    def _evict(self, now: float, *, keep: str) -> None:
        """Drop idle full buckets, then the oldest keys, until a new key still fits."""
        stale = [
            name
            for name, (tokens, updated) in self._buckets.items()
            if name != keep and now - updated >= 60 and tokens >= float(self.per_minute)
        ]
        for name in stale:
            del self._buckets[name]
        # מפתח שכבר נמצא לא דוחק אחרים החוצה
        while len(self._buckets) >= self._max_buckets and keep not in self._buckets:
            oldest = min(self._buckets, key=lambda name: self._buckets[name][1])
            del self._buckets[oldest]
