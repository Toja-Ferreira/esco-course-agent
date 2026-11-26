"""The linker profile of the running turn, and what each linker call reported
(a context variable, like usage.py, so concurrent sessions don't mix).

    calls = linker_use.start("course_lines")   # before the turn
    ... every link_text call passes the profile and appends
        {"t", "requested", "profile", "fallback", "rerank", "rerank_s"} to calls

The first turn also has a reranking budget (LINKER_RERANK_TURN_BUDGET_S, default
60 s): set_budget() before its searches, each call passes what is left
(rerank_budget_s) and spends its rerank_s; set_budget(None) after.
"""

from __future__ import annotations

import os
from contextvars import ContextVar
from datetime import datetime, timezone

_current: ContextVar[dict | None] = ContextVar("esco_linker", default=None)


def turn_budget_s() -> float:
    try:
        return float(os.environ.get("LINKER_RERANK_TURN_BUDGET_S") or 60.0)
    except ValueError:
        return 60.0


def start(profile: str | None) -> list[dict]:
    calls: list[dict] = []
    _current.set({"profile": profile, "calls": calls, "budget": None})
    return calls


def set_budget(seconds: float | None) -> None:
    cur = _current.get()
    if cur is not None:
        cur["budget"] = seconds


def budget() -> float | None:
    """Reranking time left in this turn, or None (no turn limit)."""
    cur = _current.get()
    return None if cur is None or cur["budget"] is None else max(0.0, cur["budget"])


def profile() -> str | None:
    cur = _current.get()
    return cur["profile"] if cur else None


def record(info: dict | None) -> None:
    """One link_text call's "linker" result; ignored outside a turn."""
    cur = _current.get()
    if cur is not None and info:
        cur["calls"].append({"t": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             "requested": info.get("requested"), "profile": info.get("profile"),
                             "fallback": info.get("fallback"), "rerank": info.get("rerank"),
                             "rerank_s": info.get("rerank_s")})
        if cur["budget"] is not None and info.get("rerank_s"):
            cur["budget"] -= info["rerank_s"]


def summary(choice: dict, calls: list[dict]) -> dict:
    """The session log's "linker": the session's choice, what ran, and whether it
    ran degraded (any call on another profile than requested, or with a fallback)."""
    used = sorted({c["profile"] for c in calls if c.get("profile")})
    fallback = next((c["fallback"] for c in calls if c.get("fallback")), None)
    rerank = {r: sum(c.get("rerank") == r for c in calls)
              for r in ("ok", "timeout", "turn_limit", "error")}
    degraded = any(c.get("fallback") or c.get("profile") != choice["profile"]
                   or c.get("rerank") in ("timeout", "turn_limit", "error") for c in calls)
    return {**choice,
            "active": used[0] if len(used) == 1 else (used or None),
            "fallback_reason": fallback, "degraded": degraded,
            "calls": len(calls), "calls_with_fallback": sum(bool(c.get("fallback")) for c in calls),
            "rerank": rerank, "call_log": calls}
