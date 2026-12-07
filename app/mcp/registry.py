"""The only classification of MCP tools. Unknown names fail closed."""

from __future__ import annotations

from typing import Final

from app.errors import UnknownToolError

READ_ONLY_TOOLS: Final[frozenset[str]] = frozenset(
    {
        "greenhouse_list_jobs",
        "greenhouse_get_job",
        "parse_job_description",
        "hebrew_nlp_analyze",
        "evidence_search",
        "web_search",
        "validate_links",
        "tracker_list",
    }
)
WRITE_TOOLS: Final[frozenset[str]] = frozenset(
    {
        "gmail_create_draft",
        "tracker_upsert",
        "outreach_save_draft",
    }
)
_SERVER_PREFIX: Final[str] = "jobpilot_"


def bare_tool_name(name: str) -> str:
    """Drop one server prefix when the rest is a known tool."""
    # כמה שרתים בקונפיג אחד מוסיפים תחילית לשם הסופי
    if name.startswith(_SERVER_PREFIX):
        rest = name.removeprefix(_SERVER_PREFIX)
        if rest in READ_ONLY_TOOLS or rest in WRITE_TOOLS:
            return rest
    return name


def tool_class(name: str) -> str:
    """Return ``read`` or ``write``. A name containing ``send`` is rejected."""
    # אין כלי שליחה, גם אם מישהו מסווג אותו בטעות
    if "send" in name:
        raise UnknownToolError(name)
    bare = bare_tool_name(name)
    if bare in READ_ONLY_TOOLS:
        return "read"
    if bare in WRITE_TOOLS:
        return "write"
    raise UnknownToolError(name)
