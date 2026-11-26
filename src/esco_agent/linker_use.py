"""The linker profile of the running turn, and what each linker call reported
(a context variable, like usage.py, so concurrent sessions don't mix).

    calls = linker_use.start("course_lines")   # before the turn
    ... every link_text call passes the profile and appends
        {"t", "requested", "profile", "fallback"} to calls
"""

from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timezone

_current: ContextVar[dict | None] = ContextVar("esco_linker", default=None)


def start(profile: str | None) -> list[dict]:
    calls: list[dict] = []
    _current.set({"profile": profile, "calls": calls})
    return calls


def profile() -> str | None:
    cur = _current.get()
    return cur["profile"] if cur else None


def record(info: dict | None) -> None:
    """One link_text call's "linker" result; ignored outside a turn."""
    cur = _current.get()
    if cur is not None and info:
        cur["calls"].append({"t": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             "requested": info.get("requested"), "profile": info.get("profile"),
                             "fallback": info.get("fallback")})


def summary(choice: dict, calls: list[dict]) -> dict:
    """The session log's "linker": the session's choice, what ran, and whether it
    ran degraded (any call on another profile than requested, or with a fallback)."""
    used = sorted({c["profile"] for c in calls if c.get("profile")})
    fallback = next((c["fallback"] for c in calls if c.get("fallback")), None)
    degraded = any(c.get("fallback") or c.get("profile") != choice["profile"] for c in calls)
    return {**choice,
            "active": used[0] if len(used) == 1 else (used or None),
            "fallback_reason": fallback, "degraded": degraded,
            "calls": len(calls), "calls_with_fallback": sum(bool(c.get("fallback")) for c in calls),
            "call_log": calls}
