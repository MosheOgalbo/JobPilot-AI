"""Check links with HEAD, then GET. A failed link is dropped, not guessed."""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

from app.tools.faults import raise_if_planned

Opener = Callable[[str, str, float], int]

# בלי כותרת דפדפן הרבה אתרים מחזירים 403, והקישור נזרק למרות שהוא חי
_BROWSER = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def validate_links(
    urls: list[str],
    *,
    timeout: float = 5.0,
    opener: Opener | None = None,
) -> dict[str, list[str]]:
    """Keep URLs that answer 2xx or 3xx. The others are listed as dropped."""
    raise_if_planned("validate_links")
    check = opener or _status
    kept: list[str] = []
    dropped: list[str] = []
    for url in urls:
        if _ok(check, url, timeout):
            kept.append(url)
        else:
            dropped.append(url)
    return {"ok": kept, "dropped": dropped}


def _ok(check: Opener, url: str, timeout: float) -> bool:
    """HEAD first. GET covers servers that refuse HEAD."""
    for method in ("HEAD", "GET"):
        try:
            status = check(url, method, timeout)
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError):
            # כתובת עם עברית שלא קודדה לא מפילה את כל החיפוש
            continue
        if 200 <= status < 400:
            return True
    return False


def _ascii_url(url: str) -> str:
    """Percent-encode a non-ASCII path. urllib sends the request line as ASCII."""
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.quote(parts.path, safe="/%")
    query = urllib.parse.quote(parts.query, safe="=&%:+")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, query, ""))


def _status(url: str, method: str, timeout: float) -> int:
    """One request. The body is discarded."""
    request = urllib.request.Request(_ascii_url(url), method=method, headers={"User-Agent": _BROWSER})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
