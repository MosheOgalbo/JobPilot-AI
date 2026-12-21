"""Per-thread locks. No graph, no database, and no network."""

from __future__ import annotations

import asyncio

import pytest

from app.thread_locks import ThreadLockMap


@pytest.mark.asyncio
async def test_same_thread_waits_and_other_thread_does_not() -> None:
    """Two calls on one id run one after the other. A second id is not blocked."""
    locks = ThreadLockMap()
    order: list[str] = []

    async def first() -> None:
        async with locks.hold("a"):
            order.append("a-start")
            await asyncio.sleep(0.05)
            order.append("a-end")

    async def second() -> None:
        await asyncio.sleep(0.01)
        async with locks.hold("a"):
            order.append("a-second")

    async def other() -> None:
        await asyncio.sleep(0.01)
        async with locks.hold("b"):
            order.append("b")

    await asyncio.gather(first(), second(), other())
    assert order.index("a-start") < order.index("a-end") < order.index("a-second")
    assert "b" in order
    assert order.index("b") < order.index("a-end")


@pytest.mark.asyncio
async def test_idle_locks_are_trimmed() -> None:
    """Once the map is over the cap, an unused lock is dropped."""
    locks = ThreadLockMap(limit=1)
    async with locks.hold("one"):
        pass
    async with locks.hold("two"):
        pass
    assert "one" not in locks._locks
    assert "two" in locks._locks
