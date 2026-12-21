"""One asyncio lock per thread id, with a cap so idle ids do not pile up."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class ThreadLockMap:
    """Serialize work on one conversation. Different threads still run together."""

    def __init__(self, limit: int = 256) -> None:
        """Keep at most ``limit`` idle locks. A held lock is never dropped."""
        self._limit = limit
        self._guard = asyncio.Lock()
        self._locks: OrderedDict[str, asyncio.Lock] = OrderedDict()

    @asynccontextmanager
    async def hold(self, thread_id: str) -> AsyncIterator[None]:
        """Wait for this thread, then release it even when the caller fails."""
        lock = await self._lock_for(thread_id)
        await lock.acquire()
        try:
            yield
        finally:
            lock.release()
            await self._trim()

    async def _lock_for(self, thread_id: str) -> asyncio.Lock:
        """Return the lock for this id, creating it on the first request."""
        async with self._guard:
            found = self._locks.get(thread_id)
            if found is None:
                found = asyncio.Lock()
                self._locks[thread_id] = found
            self._locks.move_to_end(thread_id)
            return found

    async def _trim(self) -> None:
        """Drop the oldest idle locks once the map is over the cap."""
        async with self._guard:
            while len(self._locks) > self._limit:
                thread_id, lock = next(iter(self._locks.items()))
                # מנעול תפוס נשאר. אחרת בקשה שממתינה תאבד את התור
                if lock.locked():
                    break
                self._locks.pop(thread_id, None)
