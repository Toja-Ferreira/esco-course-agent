"""The 13-course audit, before and after the pre-study fixes: two runs of eval/audit.py
(the same script, courses and steps), compared on what the fixes aimed at.

  grounding     issues the live grounding check flagged, over all assistant replies
  cost          US$ per session, every generation priced off-peak (as the 3 Dec run was)
  prompt size   input tokens of the conversation calls, by step of the script
  first turn    seconds for the first turn (the script's own timing per step)
  plumbing      share of observations that are LangGraph containers and routers, as the
                3 Dec report counted them (route_agent, agent, __start__, route_start,
                LangGraph, tools, first_turn; and tools_condition)

    python eval/audit_compare.py \\
        --before results/2026-12-03_audit_sessions.json results/2026-12-03_audit_observations_slim.json \\
        --after results/<date>_audit2_sessions.json results/<date>_audit2_observations_slim.json \\
        --out results/<date>_audit_compare.json
"""

from __future__ import annotations

import argparse
import ast
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))
PLUMBING = {"route_agent", "agent", "__start__", "route_start", "LangGraph", "tools", "first_turn",
            "tools_condition"}


def _d(x):
    return x if isinstance(x, dict) else ast.literal_eval(x) if isinstance(x, str) and x.startswith("{") else {}


def dist(v: list[float]) -> dict:
    v = sorted(v)
    return {"n": len(v), "median": round(statistics.median(v), 1), "p90": round(v[int(0.9 * (len(v) - 1))], 1),
            "max": round(v[-1], 1)} if v else {"n": 0}


def traced(sessions_file: Path, obs_file: Path) -> set[str]:
    """Courses whose session has observations in Langfuse."""
    runs = json.loads(sessions_file.read_text(encoding="utf-8"))
    seen = {o.get("sessionId") for o in json.loads(obs_file.read_text(encoding="utf-8"))["observations"]}
    return {r["course"] for r in runs["sessions"] if r["session"] in seen}


def one(sessions_file: Path, obs_file: Path, courses: set[str] | None = None) -> dict:
    from esco_agent.tracing import cost_details
    from prompt_cache import OFF_PEAK
    runs = json.loads(sessions_file.read_text(encoding="utf-8"))
    if courses is not None:
        runs["sessions"] = [r for r in runs["sessions"] if r["course"] in courses]
    obs = json.loads(obs_file.read_text(encoding="utf-8"))["observations"]
    sessions = {r["session"] for r in runs["sessions"]}
    mine = [o for o in obs if o.get("sessionId") in sessions]
    gens = [o for o in mine if o["type"] == "GENERATION"]
    replies = [m for r in runs["sessions"] for m in r["chat"] if m["role"] == "assistant"]
    issues = [i for m in replies for i in (m.get("grounding_issues") or [])]
    cost = defaultdict(float)
    for g in gens:
        u = {k: int(v) for k, v in _d(g["usageDetails"]).items() if k in ("input", "input_cached_tokens", "output")}
        cost[g["sessionId"]] += cost_details(u, OFF_PEAK)["total"]
    # conversation calls by the script's step: a trace is one turn; the turn's step from the session file
    step_of_turn = {}
    for r in runs["sessions"]:
        for i, s in enumerate(r["steps"]):
            step_of_turn[(r["session"], i)] = s["step"]
    conv = defaultdict(list)
    for g in gens:
        if g["name"] == "conversation":
            turn = _d(g["metadata"]).get("turn")
            u = _d(g["usageDetails"])
            step = step_of_turn.get((g["sessionId"], int(turn) if turn is not None else -1), f"turn {turn}")  # turn 0 is the first turn, which makes no conversation call
            conv[step].append(int(u.get("input", 0)) + int(u.get("input_cached_tokens", 0)))
    first = [s["seconds"] for r in runs["sessions"] for s in r["steps"] if s["step"] == "first turn"]
    return {"app_version": runs["app_version"], "sessions": len(sessions), "replies": len(replies),
            "grounding_issues": len(issues), "grounding_issues_per_reply": round(len(issues) / len(replies), 3),
            "cost_per_session_usd": {"mean": round(statistics.mean(cost.values()), 6),
                                     "median": round(statistics.median(cost.values()), 6)},
            "conversation_input_tokens_by_step": {k: dist(v) for k, v in conv.items()},
            "conversation_input_tokens_all": dist([x for v in conv.values() for x in v]),
            "first_turn_s": dist(first), "first_turn_s_per_course": {r["course"]: s["seconds"]
                for r in runs["sessions"] for s in r["steps"] if s["step"] == "first turn"},
            "observations": len(mine),
            "plumbing": sum(o["name"] in PLUMBING for o in mine),
            "plumbing_share": round(sum(o["name"] in PLUMBING for o in mine) / len(mine), 3)}


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--before", nargs=2, type=Path, required=True)
    a.add_argument("--after", nargs=2, type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    args = a.parse_args()
    out = {"before": one(*args.before), "after": one(*args.after)}
    both = traced(*args.before) & traced(*args.after)
    if len(both) < out["before"]["sessions"] or len(both) < out["after"]["sessions"]:
        # sessions missing from Langfuse would skew cost, prompt size and plumbing: compare those
        # on the courses traced in both runs
        out["traced_in_both"] = sorted(both)
        out["before_traced"] = one(*args.before, both)
        out["after_traced"] = one(*args.after, both)
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
