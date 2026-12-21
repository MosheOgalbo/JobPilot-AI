"""Ports a routine may use. Tests pass stand-ins. Nothing here writes an application."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.db.inbox import InboxProposal


class InboxPort(Protocol):
    """Where a proposal is stored. Dedup is the store's job."""

    def insert(self, row: InboxProposal) -> bool:
        """True when this is a new card."""

    def list_for(self, profile_id: str) -> list[dict[str, object]]:
        """Cards already waiting for this profile."""


class JobReader(Protocol):
    """Openings the scan may inspect. The description stays data."""

    def list_jobs(self) -> list[dict[str, object]]:
        """Current openings. No write."""


class MemoryReader(Protocol):
    """Search-domain facts for one profile."""

    def search_facts(self, profile_id: str) -> list[dict[str, object]]:
        """Rows whose domain is search."""


class ApplicationReader(Protocol):
    """Tracker rows. A routine may list them and may not change a status."""

    def list_applications(self) -> list[dict[str, object]]:
        """Current tracker rows."""


@dataclass
class RoutinePorts:
    """The four readers plus the inbox. There is no write-tool field."""

    jobs: JobReader
    memory: MemoryReader
    applications: ApplicationReader
    inbox: InboxPort
