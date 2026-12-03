"""The linker profile of the running turn, and what each linker call reported
(a context variable, like usage.py, so concurrent sessions don't mix).

    calls = linker_use.start("course_lines")   # before the turn
    ... every link_text call passes the profile and appends
        {"t", "requested", "profile", "fallback", "rerank", "rerank_s"} to calls

The first turn also has a reranking budget (LINKER_RERANK_TURN_BUDGET_S, default
90 s; 60 s until 29 Nov, an unmeasured choice): set_budget() before its searches, each call passes what is left
(rerank_budget_s); set_budget(None) after. What is left is wall-clock time since
set_budget (a deadline), the wait for the GPU queue included: since 3 Dec a turn's
calls run several at once (suggest.gather_candidates), and their rerank_s overlap,
each including the wait behind the others, so summing them (as before) would spend
the budget up to 4 times too fast. The estimate below is unchanged: the server still
reranks one call at a time (one GPU worker), so a turn's reranking takes about
n x the time per phrase whether its calls overlap or not; what overlapping saves is
the embedding and the round trips (measured in results/2026-12-03_linker_concurrency.json).

In a first turn on course_lines_rerank only the search phrases are reranked:
the whole-course-text call asks for course_lines (the reranker was selected on
single course lines, and a whole course in 50 long pairs ran past the call limit).

A study session runs only default or course_lines_rerank, so every fallback of a
rerank turn is to default, never course_lines:

All or nothing (LINKER_RERANK_ALL_OR_NOTHING, default on): a first turn on
course_lines_rerank first estimates whether all its phrases can be reranked within
the budget, given the phrases other turns have already committed to the GPU queue
(plan_rerank_turn). If not, the whole turn runs on default and the decision is
logged, so a turn is either fully reranked or runs on default.

GPU queue, first come first served by turn (gpu_turn): a rerank first turn's
searches hold a process-wide FIFO lock, so all of one turn's reranker calls run
before the next turn's. The time a turn waits for it counts against its turn
limit (the budget), not against the per-call limit.

Any other fallback during a rerank turn (a call that could not be reranked: call
limit, turn limit, scoring error; or a call that ran on another profile than it
asked for) switches the rest of the turn to default (record), and a first turn
then runs all its searches again on default (redo_on_default), so its candidates
all come from one version. The switch is logged in turns(). All sessions
live in this one web process, so the queue is tracked here. The time per phrase
is the running average of measured reranker call times (the last 50 calls this
process saw; before 3, the server's own measurements, which start with a warm-up
call; before any, LINKER_RERANK_EST_S, default 2.0 s), times a margin
(LINKER_RERANK_EST_MARGIN, default 1.25).
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import logging
import os
import statistics
import time
from collections import deque
from contextvars import ContextVar
from datetime import datetime, timezone

_current: ContextVar[dict | None] = ContextVar("esco_linker", default=None)
log = logging.getLogger("esco_agent.linker")
RERANK = "course_lines_rerank"
INSTEAD = "default"          # what a rerank turn runs on when it can't be reranked
WHOLE_TEXT = "course_lines"  # a rerank turn's whole-text call, part of that version
_committed: dict[int, int] = {}       # turn -> phrases it still has to rerank (whole process)
_turn_ids = itertools.count(1)
_times: deque = deque(maxlen=50)       # measured reranker call times (gpu_s), this process
_server_mean: dict[str, float | None] = {"s": None}
_rerank_off: dict[str, str | None] = {"why": None}   # the server can't rerank (linker_status)
_turn_lock: dict = {}                  # event loop -> its FIFO lock (gpu_turn)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def turn_budget_s() -> float:
    return _env_float("LINKER_RERANK_TURN_BUDGET_S", 90.0)


def all_or_nothing() -> bool:
    return (os.environ.get("LINKER_RERANK_ALL_OR_NOTHING") or "1").strip().lower() not in ("0", "false", "no", "off")


def per_phrase_s() -> float:
    """Measured time per reranker call (no margin): see the module docstring."""
    if len(_times) >= 3:
        return statistics.fmean(_times)
    return _server_mean["s"] or (statistics.fmean(_times) if _times else None) \
        or _env_float("LINKER_RERANK_EST_S", 2.0)


def seed(server_status: dict | None) -> None:
    """The server's measured mean (linker_status), for a process that has not
    measured enough calls itself."""
    if server_status and server_status.get("rerank_mean_s"):
        _server_mean["s"] = float(server_status["rerank_mean_s"])
    # the rerank profile runs as something else on the server (reranker not loaded at
    # startup, ...): a rerank turn then goes to default before searching, not after
    runs = ((server_status or {}).get("profiles") or {}).get(RERANK) or {}
    if server_status is not None:
        _rerank_off["why"] = (runs.get("fallback_reason") or f"runs as {runs.get('runs_as')}"
                              if runs.get("runs_as") not in (None, RERANK) else None)


def margin() -> float:
    return _env_float("LINKER_RERANK_EST_MARGIN", 1.25)


def start(profile: str | None) -> list[dict]:
    calls: list[dict] = []
    _current.set({"profile": profile, "calls": calls, "budget": None, "turn_profile": None,
                  "commit": None, "turns": [], "whole_text": None, "fell_back": None})
    return calls


def calls() -> list[dict]:
    """This turn's link_text calls so far (record()'s entries); [] outside a turn."""
    cur = _current.get()
    return cur["calls"] if cur else []


def turns() -> list[dict]:
    """This turn's all-or-nothing decisions (for the session log)."""
    cur = _current.get()
    return cur["turns"] if cur else []


def plan_rerank_turn(n_phrases: int, whole_text: str | None = None) -> dict | None:
    """Before a first turn's searches. whole_text: the course text the turn links
    as one query; on the rerank profile it asks for course_lines (profile_for).
    n_phrases: the search phrases, which are reranked: all of them, or none
    (the turn runs on default). None when the turn is not on the rerank profile or the
    option is off."""
    cur = _current.get()
    if cur is None or cur["profile"] != RERANK:
        return None
    cur["whole_text"] = whole_text
    if _rerank_off["why"]:
        cur["turn_profile"] = INSTEAD
        decision = {"t": _now(), "phrases": n_phrases, "turn_profile": INSTEAD,
                    "reason": f"the server can't rerank: {_rerank_off['why']}"}
        log.warning("first turn runs on %s: %s", INSTEAD, decision["reason"])
        cur["turns"].append(decision)
        return decision
    if not all_or_nothing():
        return None
    queued, measured, budget = sum(_committed.values()), per_phrase_s(), turn_budget_s()
    each = measured * margin()
    estimate = (queued + n_phrases) * each
    decision = {"t": _now(), "phrases": n_phrases, "queued_phrases": queued,
                "measured_per_phrase_s": round(measured, 3), "margin": margin(),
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


def _lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    if loop not in _turn_lock:
        _turn_lock.clear()             # one loop at a time (the web app has one)
        _turn_lock[loop] = asyncio.Lock()
    return _turn_lock[loop]


@contextlib.asynccontextmanager
async def gpu_turn():
    """Around a first turn's searches: a turn that will be reranked waits for the
    turns that planned before it (asyncio.Lock is first in, first out), then runs
    all its reranker calls. The wait is taken from its budget and logged
    (queue_wait_s). Other turns pass straight through."""
    cur = _current.get()
    if cur is None or profile() != RERANK:
        yield
        return
    t0 = time.monotonic()
    async with _lock():
        waited = time.monotonic() - t0             # spent from the budget: it is a deadline
        if cur["turns"]:
            cur["turns"][-1]["queue_wait_s"] = round(waited, 1)
        yield


def end_turn() -> None:
    """After a first turn's searches: release what it had committed to the queue."""
    cur = _current.get()
    if cur is not None:
        if cur["commit"] is not None:
            _committed.pop(cur["commit"], None)
        cur["commit"], cur["turn_profile"], cur["whole_text"], cur["fell_back"] = None, None, None, None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def set_budget(seconds: float | None) -> None:
    """The turn's reranking time from now on (None: no limit), kept as a deadline."""
    cur = _current.get()
    if cur is not None:
        cur["budget"] = None if seconds is None else time.monotonic() + seconds


def budget() -> float | None:
    """Reranking time left in this turn, or None (no turn limit)."""
    cur = _current.get()
    return None if cur is None or cur["budget"] is None else max(0.0, cur["budget"] - time.monotonic())


def profile() -> str | None:
    """The profile this turn's calls ask for (default for a rerank turn that could
    not be reranked whole, or after a fallback)."""
    cur = _current.get()
    return (cur["turn_profile"] or cur["profile"]) if cur else None


def profile_for(text: str) -> str | None:
    """The profile one call asks for: course_lines for the whole course text of a
    rerank turn (only search phrases are reranked; part of that version), else profile()."""
    cur = _current.get()
    p = profile()
    if cur is not None and p == RERANK and cur["whole_text"] is not None and text == cur["whole_text"]:
        return WHOLE_TEXT
    return p


def record(info: dict | None) -> None:
    """One link_text call's "linker" result; ignored outside a turn."""
    cur = _current.get()
    if cur is not None and info:
        cur["calls"].append({"t": _now(),
                             "requested": info.get("requested"), "profile": info.get("profile"),
                             "fallback": info.get("fallback"), "rerank": info.get("rerank"),
                             "rerank_s": info.get("rerank_s"), "gpu_s": info.get("gpu_s"),
                             "whole_text": info.get("requested") == WHOLE_TEXT and cur["whole_text"] is not None
                             and cur["profile"] == RERANK and not cur["turn_profile"]})
        # a fallback in a rerank turn: the rest of the turn runs on default
        if cur["profile"] == RERANK and cur["turn_profile"] is None and (
                info.get("fallback") or info.get("profile") != info.get("requested")):
            cur["turn_profile"] = INSTEAD
            cur["fell_back"] = info.get("fallback") or f"ran on {info.get('profile')}"
            log.warning("rerank turn switches to %s: %s", INSTEAD, cur["fell_back"])
        if cur["commit"] in _committed:
            _committed[cur["commit"]] = max(0, _committed[cur["commit"]] - 1)
        if info.get("gpu_s"):
            _times.append(info["gpu_s"])


def redo_on_default() -> bool:
    """After a first turn's searches: True if a fallback happened during them, so
    they must all run again on default (each call now asks for default). Logged."""
    cur = _current.get()
    if cur is None or not cur["fell_back"]:
        return False
    cur["turns"].append({"t": _now(), "turn_profile": INSTEAD, "redone": True,
                         "reason": f"{cur['fell_back']}; all searches run again on {INSTEAD}"})
    cur["fell_back"] = None
    return True


def summary(choice: dict, calls: list[dict], turn_log: list[dict] | None = None) -> dict:
    """The session log's "linker": the session's choice, what ran, and whether it
    ran degraded (any call on another profile than requested, or with a fallback)."""
    # the version each call ran: a rerank turn's whole-text call (course_lines) is
    # part of course_lines_rerank
    used = sorted({RERANK if c.get("whole_text") else c["profile"] for c in calls if c.get("profile")})
    fallback = next((c["fallback"] for c in calls if c.get("fallback")), None)
    rerank = {r: sum(c.get("rerank") == r for c in calls)
              for r in ("ok", "timeout", "turn_limit", "error")}
    # degraded: a call ran on another profile than it asked for, or the reranker fell
    # back, or a rerank turn ran on default (all or nothing, or after a fallback). The whole-text call
    # of a rerank turn asks for course_lines by design and is not degraded.
    degraded = any(c.get("fallback") or (c.get("requested") and c.get("profile") != c.get("requested"))
                   or c.get("rerank") in ("timeout", "turn_limit", "error") for c in calls) or any(
        t.get("turn_profile") and t["turn_profile"] != choice["profile"] for t in (turn_log or []))
    return {**choice,
            "active": used[0] if len(used) == 1 else (used or None),
            "fallback_reason": fallback, "degraded": degraded,
            "calls": len(calls), "calls_with_fallback": sum(bool(c.get("fallback")) for c in calls),
            "rerank": rerank,
            # all-or-nothing decisions of rerank first turns: which version each ran and why
            "turns": turn_log or [], "call_log": calls}
