"""Turn domain events into native Server-Sent Events."""

from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator
from typing import Any

from fastapi.sse import ServerSentEvent


async def as_sse(events: AsyncIterable[dict[str, Any]]) -> AsyncIterator[ServerSentEvent]:
    """One SSE frame per domain event. The data already includes ``run_id``."""
    async for item in events:
        yield ServerSentEvent(data=item["data"], event=str(item["event"]))
