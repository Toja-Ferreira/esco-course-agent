"""Replay the agent's first turn on the dev courses with each linker profile.

Task 3 of the linker-profiles port: does the course-line gain carry over to the
agent's own pipeline (LLM search phrases -> linker -> judge)? The 6 dev courses
are the ones the profiles were developed on, so this is a check, not a result
for the paper.

    python eval/replay_profiles.py phrases             # cache the LLM phrases once
    python eval/replay_profiles.py run default         # 3 runs on the cached phrases
    python eval/replay_profiles.py overlap             # default vs the author's 93 labels
    python eval/replay_profiles.py run course_lines
    python eval/replay_profiles.py run course_lines_rerank
    python eval/replay_profiles.py report              # comparison + blind sheet

Each run does what assistant.first_turn does, with propose_queries replaced by
the cache: plan the rerank turn (all or nothing), set the reranking budget,
gather_candidates through the MCP server's link_text (in process: same tool,
runtime, limits and fallbacks), then suggest_skills with the agent's judge
model. EmbeddingGemma runs on the CPU (as on the server); the reranker on the
local GPU. Needs ESCO data, the names index, the reranker weights, a GPU for the
rerank profile, and DEEPSEEK_API_KEY (.env).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from esco_agent import linker_use  # noqa: E402
from esco_agent.suggest import (PER_QUERY_K, course_text, gather_candidates,  # noqa: E402
                                load_sections, propose_queries, suggest_skills)

COURSES = sorted(p.stem for p in (ROOT / "courses").glob("*.json"))
DATE = "2026-11-27"
RES = ROOT / "results"
PHRASES = RES / f"{DATE}_replay_phrases.json"
HUMAN = RES / "2026-11-26_labels_human.csv"
RUNS = 3
PROFILES = ("default", "course_lines", "course_lines_rerank")


# Outputs carry the candidates per phrase they ran with. The first replays (files
# without "k6": 2026-11-27_replay_<profile>.json, _report.json) ran with 4, the value
# 53fb1c6 had set by mistake; 6 is the agent's (restored in 9b3f87b).
TAG = f"k{PER_QUERY_K}"


def runs_file(profile: str) -> Path:
    return RES / f"{DATE}_replay_{TAG}_{profile}.json"


REPORT = RES / f"{DATE}_replay_{TAG}_report.json"
# v1 (53 rows, whole text reranked) and v2 (58 rows, k=4) were deleted unlabelled
SHEET = RES / f"{DATE}_replay_new_unlabelled_v3.csv"


def judge_llm():
    from dotenv import load_dotenv

    from esco_agent.assistant import deepseek_models
    load_dotenv(ROOT / ".env")
    model, _, judge = deepseek_models()
    return model, judge


def sections(course: str):
    return load_sections(str(ROOT / "courses" / f"{course}.json"))


# --- phrases ------------------------------------------------------------------

async def cache_phrases() -> None:
    if PHRASES.exists():
        sys.exit(f"{PHRASES} exists; the phrases are cached once (delete it to redo)")
    model, judge = judge_llm()
    out = {"model": model, "made": time.strftime("%Y-%m-%d %H:%M"), "courses": {}}
    for c in COURSES:
        out["courses"][c] = await propose_queries(judge, sections(c))
        print(f"{c}: {len(out['courses'][c])} phrases")
    PHRASES.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


# --- runs ---------------------------------------------------------------------

def start_server():
    """The MCP server's state in this process, with every profile usable."""
    os.environ.setdefault("LINKER_EMBED_DEVICE", "cpu")
    os.environ["LINKER_TESTER_ROLES"] = "replay"          # all profiles usable, all resources loaded
    from esco_core.linker import SkillLinker, data_dir
    from esco_mcp import server
    from esco_mcp.linker_runtime import LinkerRuntime
    linker = SkillLinker(data_dir(), device=os.environ["LINKER_EMBED_DEVICE"])
    runtime = LinkerRuntime(linker).load()
    if runtime.unavailable:
        sys.exit(f"profile resources missing: {runtime.unavailable}")
    server._state.update(linker=linker, runtime=runtime)
    server._ready.set()
    return server


async def first_turn(server, judge, course: str, queries: list[str], profile: str) -> dict:
    """assistant.first_turn's steps, with the cached phrases."""
    async def link(text, k):     # esco_from_mcp's link, calling the tool in process
        call = {"text": text, "k": k, "include_descriptions": True, "profile": linker_use.profile_for(text)}
        if linker_use.budget() is not None:
            call["rerank_budget_s"] = linker_use.budget()
        out = await server.link_text(**call)
        linker_use.record(out["linker"])
        return out["skills"]

    sec = sections(course)
    calls = linker_use.start(profile)
    t0 = time.monotonic()
    if linker_use.profile() == linker_use.RERANK:
        linker_use.seed(server.linker_status())
    decision = linker_use.plan_rerank_turn(len(queries), whole_text=course_text(sec))
    linker_use.set_budget(linker_use.turn_budget_s())
    try:
        candidates = await gather_candidates(link, sec, queries)
    finally:
        linker_use.set_budget(None)
        linker_use.end_turn()
    t_link = time.monotonic() - t0
    result = await suggest_skills(candidates, judge, sec)
    t_turn = time.monotonic() - t0
    keep = ("id", "label", "description", "reuse", "type", "evidence", "found_by")
    return {"course": course, "n_candidates": len(candidates),
            "suggested": [{k: s.get(k) for k in keep} for s in result["suggested"]],
            "judge_pass_rate": len(result["suggested"]) / max(1, len(candidates)),
            "judge_first_attempt_valid": result["first_attempt_valid"],
            "linker_s": round(t_link, 2), "turn_s_without_queries": round(t_turn, 2),
            "rerank_turn": decision, "linker_calls": calls}


async def run_profile(profile: str) -> None:
    path = runs_file(profile)
    if path.exists():
        sys.exit(f"{path} exists")
    phrases = json.loads(PHRASES.read_text(encoding="utf-8"))
    model, judge = judge_llm()
    server = start_server()
    out = {"profile": profile, "judge_model": model, "phrases": PHRASES.name,
           "per_query_k": PER_QUERY_K, "runs": []}
    for r in range(1, RUNS + 1):
        run = []
        for c in COURSES:
            res = await first_turn(server, judge, c, phrases["courses"][c], profile)
            run.append(res)
            print(f"{profile} run {r} {c}: {len(res['suggested'])} suggested of {res['n_candidates']}, "
                  f"linker {res['linker_s']} s, turn {res['turn_s_without_queries']} s", flush=True)
        out["runs"].append(run)
        path.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


# --- analysis -----------------------------------------------------------------

def human_labels() -> dict:
    with open(HUMAN, newline="", encoding="utf-8-sig") as f:
        return {(r["course"], r["skill_id"]): r["verdict"].strip().lower() for r in csv.DictReader(f)}


def load_runs(profile: str) -> list[list[dict]]:
    return json.loads(runs_file(profile).read_text(encoding="utf-8"))["runs"]


def suggestion_sets(runs) -> list[set]:
    return [{(c["course"], s["id"]) for c in run for s in c["suggested"]} for run in runs]


def overlap() -> dict:
    labels = human_labels()
    sets = suggestion_sets(load_runs("default"))
    any_run = set().union(*sets)
    per_run = [len(s & labels.keys()) / len(s) for s in sets]
    out = {"default_distinct_suggestions": len(any_run),
           "among_the_93": len(any_run & labels.keys()),
           "share_distinct": round(len(any_run & labels.keys()) / len(any_run), 3),
           "share_per_run": [round(x, 3) for x in per_run],
           "the_93_found_by_some_default_run": len(labels.keys() & any_run),
           "proceed_rule": "compare profiles only if at least half of the distinct default "
                           "suggestions are among the 93 (fixed before looking)"}
    out["proceed"] = out["share_distinct"] >= 0.5
    print(json.dumps(out, indent=1))
    return out


def report() -> None:
    labels = human_labels()
    data = {p: load_runs(p) for p in PROFILES}
    sets = {p: suggestion_sets(r) for p, r in data.items()}
    stable = {p: set.intersection(*s) for p, s in sets.items()}
    anyrun = {p: set.union(*s) for p, s in sets.items()}
    out = {"per_query_k": PER_QUERY_K, "noise_default_per_course": {}, "profiles": {}}
    for c in COURSES:
        a = {x for x in anyrun["default"] if x[0] == c}
        st = {x for x in stable["default"] if x[0] == c}
        out["noise_default_per_course"][c] = {"in_some_run": len(a), "in_all_3": len(st),
                                              "differ_between_runs": len(a - st)}
    for p in PROFILES:
        runs = data[p]
        rows = [(run_i, s) for run_i, run in enumerate(runs) for c in run
                for s in [dict(x, course=c["course"]) for x in c["suggested"]]]
        lab = [labels[(s["course"], s["id"])] for _, s in rows if (s["course"], s["id"]) in labels]
        n = len(lab)
        added = stable[p] - anyrun["default"] if p != "default" else set()
        removed = stable["default"] - anyrun[p] if p != "default" else set()
        per_course = {}
        for c in COURSES:
            res = [next(x for x in run if x["course"] == c) for run in runs]
            per_course[c] = {
                "suggested_per_run": [len(x["suggested"]) for x in res],
                "candidates_per_run": [x["n_candidates"] for x in res],
                "linker_s_per_run": [x["linker_s"] for x in res],
                "turn_s_without_queries_per_run": [x["turn_s_without_queries"] for x in res],
                "reranked_whole_turn": [bool(x["rerank_turn"] and x["rerank_turn"]["turn_profile"]
                                             == "course_lines_rerank") for x in res] if p.endswith("rerank") else None,
                "calls_degraded": sum(1 for x in res for call in x["linker_calls"]
                                      if call.get("fallback") or call.get("rerank") in ("timeout", "turn_limit", "error"))}
        out["profiles"][p] = {
            "suggestions_per_run": [sum(len(c["suggested"]) for c in run) for run in runs],
            "distinct_in_some_run": len(anyrun[p]), "in_all_3_runs": len(stable[p]),
            "differ_from_default_beyond_noise": {"added": len(added), "removed": len(removed),
                                                 "added_skills": sorted(added), "removed_skills": sorted(removed)},
            "judge_pass_rate_per_run": [round(sum(len(c["suggested"]) for c in run)
                                              / sum(c["n_candidates"] for c in run), 3) for run in runs],
            "overlap_with_the_93": {"rows": n, "of_rows": len(rows),
                                    "strict": round(lab.count("right") / n, 3) if n else None,
                                    "lenient": round((lab.count("right") + lab.count("borderline")) / n, 3) if n else None,
                                    "wrong": lab.count("wrong")},
            "new_unlabelled_distinct": len(anyrun[p] - labels.keys()),
            "per_course": per_course}
    REPORT.write_text(json.dumps(out, indent=1, ensure_ascii=False),
                                                    encoding="utf-8")
    write_sheet(data, labels)
    print(json.dumps({p: {k: v for k, v in d.items() if k not in ("per_course",)}
                      for p, d in out["profiles"].items()}, indent=1, default=str))
    print(json.dumps(out["noise_default_per_course"], indent=1))


def write_sheet(data: dict, labels: dict, seed: int = 0) -> None:
    """Every profile's suggestions not among the 93, one row per course + skill,
    shuffled, nothing revealing the profile or run; the mapping goes to a key."""
    from esco_agent.labelsheet import FIELDS
    rows: dict[tuple, dict] = {}
    for p, runs in data.items():
        for run_i, run in enumerate(runs, 1):
            for c in run:
                for s in c["suggested"]:
                    k = (c["course"], s["id"])
                    if k in labels:
                        continue
                    row = rows.setdefault(k, {"skill": s, "evidence": {}, "seen": []})
                    for e in s.get("evidence") or []:
                        row["evidence"][e["sentence"]] = f"[{e['section']}] {e['text']}"
                    row["seen"].append({"profile": p, "run": run_i,
                                        "evidence": [e["sentence"] for e in s.get("evidence") or []]})
    sheet, key = [], []
    for c in COURSES:
        items = sorted((k for k in rows if k[0] == c), key=lambda k: k[1])
        random.Random(f"{seed}:{c}").shuffle(items)
        for n, k in enumerate(items, 1):
            r = rows[k]
            sheet.append({"course": c, "row": n, "skill": r["skill"]["label"],
                          "esco_definition": r["skill"].get("description") or "",
                          # every sentence cited for this skill, in course order
                          "evidence": " | ".join(r["evidence"][i] for i in sorted(r["evidence"])),
                          "verdict": "", "note": "", "skill_id": k[1],
                          "reuse_level": r["skill"].get("reuse") or ""})
            key.append({"course": c, "row": n, "skill_id": k[1], "seen": r["seen"]})
    out = SHEET
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(sheet)
    out.with_suffix(".key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    print(f"{out}: {len(sheet)} rows to label (key: {out.with_suffix('.key.json').name}; "
          f"don't open it before labelling)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["phrases", "run", "overlap", "report"])
    ap.add_argument("profile", nargs="?", choices=PROFILES)
    a = ap.parse_args()
    if a.cmd == "phrases":
        asyncio.run(cache_phrases())
    elif a.cmd == "run":
        if not a.profile:
            sys.exit("which profile?")
        asyncio.run(run_profile(a.profile))
    elif a.cmd == "overlap":
        overlap()
    else:
        report()


if __name__ == "__main__":
    main()
