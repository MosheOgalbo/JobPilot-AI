"""A compiled graph that carries its own ports. Two graphs in one process stay apart."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from app.graph.deps import GraphDeps
from app.graph.nodes.common import reset_deps, set_deps


class BoundGraph:
    """Delegate to the compiled graph after binding this graph's dependencies."""

    def __init__(self, compiled: Any, deps: GraphDeps) -> None:
        """Keep the compiled graph and the ports it was built with."""
        self._compiled = compiled
        self._deps = deps

    def __getattr__(self, name: str) -> Any:
        """Unknown attributes stay on the compiled graph."""
        return getattr(self._compiled, name)

    async def ainvoke(self, payload: Any, config: Any = None, **kwargs: Any) -> Any:
        """Run one step with this graph's ports."""
        token = set_deps(self._deps)
        try:
            return await self._compiled.ainvoke(payload, config, **kwargs)
        finally:
            reset_deps(token)

    async def astream(self, payload: Any, config: Any = None, **kwargs: Any) -> AsyncIterator[Any]:
        """Stream one step with this graph's ports."""
        token = set_deps(self._deps)
        try:
            async for item in self._compiled.astream(payload, config, **kwargs):
                yield item
        finally:
            reset_deps(token)

    async def aget_state(self, config: Any, **kwargs: Any) -> Any:
        """Read the checkpoint. Nodes are not running, but the ports stay bound."""
        token = set_deps(self._deps)
        try:
            return await self._compiled.aget_state(config, **kwargs)
        finally:
            reset_deps(token)

    async def aupdate_state(self, config: Any, values: Any, **kwargs: Any) -> Any:
        """Write a local reply onto the checkpoint."""
        token = set_deps(self._deps)
        try:
            return await self._compiled.aupdate_state(config, values, **kwargs)
        finally:
            reset_deps(token)
