"""The linker profile of the running turn, and what each linker call reported
(a context variable, like usage.py, so concurrent sessions don't mix).

    calls = linker_use.start("course_lines")   # before the turn
    ... every link_text call passes the profile and appends
        {"t", "requested", "profile", "fallback", "rerank", "rerank_s"} to calls

The first turn also has a reranking budget (LINKER_RERANK_TURN_BUDGET_S, default
60 s): set_budget() before its searches, each call passes what is left
(rerank_budget_s) and spends its rerank_s; set_budget(None) after.

All or nothing (LINKER_RERANK_ALL_OR_NOTHING, default on): a first turn on
course_lines_rerank first estimates whether all its phrases can be reranked within
the budget, given the phrases other turns have already committed to the GPU queue
(plan_rerank_turn). If not, the whole turn runs on course_lines and the decision
is logged, so a turn is either fully reranked or not reranked at all. All sessions
live in this one web process, so the queue is tracked here; the time per phrase
is a running average of the reranker's own scoring time (start:
LINKER_RERANK_EST_S, default 1.5 s).
"""

from __future__ import annotations

import itertools
import logging
import os
from contextvars import ContextVar
from datetime import datetime, timezone

_current: ContextVar[dict | None] = ContextVar("esco_linker", default=None)
log = logging.getLogger("esco_agent.linker")
RERANK = "course_lines_rerank"
INSTEAD = "course_lines"
_committed: dict[int, int] = {}       # turn -> phrases it still has to rerank (whole process)
_turn_ids = itertools.count(1)
_per_phrase: dict[str, float | None] = {"s": None}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def turn_budget_s() -> float:
    return _env_float("LINKER_RERANK_TURN_BUDGET_S", 60.0)


def all_or_nothing() -> bool:
    return (os.environ.get("LINKER_RERANK_ALL_OR_NOTHING") or "1").strip().lower() not in ("0", "false", "no", "off")


def per_phrase_s() -> float:
    return _per_phrase["s"] or _env_float("LINKER_RERANK_EST_S", 1.5)


def start(profile: str | None) -> list[dict]:
    calls: list[dict] = []
    _current.set({"profile": profile, "calls": calls, "budget": None, "turn_profile": None,
                  "commit": None, "turns": []})
    return calls


def turns() -> list[dict]:
    """This turn's all-or-nothing decisions (for the session log)."""
    cur = _current.get()
    return cur["turns"] if cur else []


def plan_rerank_turn(n_phrases: int) -> dict | None:
    """Before a first turn's searches: rerank all n phrases, or none (course_lines).
    None when the turn is not on the rerank profile or the option is off."""
    cur = _current.get()
    if cur is None or cur["profile"] != RERANK or not all_or_nothing():
        return None
    queued, each, budget = sum(_committed.values()), per_phrase_s(), turn_budget_s()
    estimate = (queued + n_phrases) * each
    decision = {"t": _now(), "phrases": n_phrases, "queued_phrases": queued,
                "per_phrase_s": round(each, 3), "estimate_s": round(estimate, 1), "budget_s": budget}
    if estimate <= budget:
        cur["commit"] = next(_turn_ids)
        _committed[cur["commit"]] = n_phrases
        decision.update(turn_profile=RERANK, reason=None)
    else:
        cur["turn_profile"] = INSTEAD
        decision.update(turn_profile=INSTEAD,
                        reason=f"estimated {estimate:.0f} s to rerank {n_phrases} phrases behind "
                               f"{queued} queued ({each:.1f} s each) > the {budget:.0f} s turn limit")
        log.warning("first turn runs on %s: %s", INSTEAD, decision["reason"])
    cur["turns"].append(decision)
    return decision


def end_turn() -> None:
    """After a first turn's searches: release what it had committed to the queue."""
    cur = _current.get()
    if cur is not None:
        if cur["commit"] is not None:
            _committed.pop(cur["commit"], None)
        cur["commit"], cur["turn_profile"] = None, None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def set_budget(seconds: float | None) -> None:
    cur = _current.get()
    if cur is not None:
        cur["budget"] = seconds


def budget() -> float | None:
    """Reranking time left in this turn, or None (no turn limit)."""
    cur = _current.get()
    return None if cur is None or cur["budget"] is None else max(0.0, cur["budget"])


def profile() -> str | None:
    """The profile this turn's calls ask for (course_lines for a turn that could
    not be reranked whole)."""
    cur = _current.get()
    return (cur["turn_profile"] or cur["profile"]) if cur else None


def record(info: dict | None) -> None:
    """One link_text call's "linker" result; ignored outside a turn."""
    cur = _current.get()
    if cur is not None and info:
        cur["calls"].append({"t": _now(),
                             "requested": info.get("requested"), "profile": info.get("profile"),
                             "fallback": info.get("fallback"), "rerank": info.get("rerank"),
                             "rerank_s": info.get("rerank_s"), "gpu_s": info.get("gpu_s")})
        if cur["budget"] is not None and info.get("rerank_s"):
            cur["budget"] -= info["rerank_s"]
        if cur["commit"] in _committed:
            _committed[cur["commit"]] = max(0, _committed[cur["commit"]] - 1)
        if info.get("gpu_s"):
            old = _per_phrase["s"]
            _per_phrase["s"] = info["gpu_s"] if old is None else 0.8 * old + 0.2 * info["gpu_s"]


def summary(choice: dict, calls: list[dict], turn_log: list[dict] | None = None) -> dict:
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
            "rerank": rerank,
            # all-or-nothing decisions of rerank first turns: which version each ran and why
            "turns": turn_log or [], "call_log": calls}
