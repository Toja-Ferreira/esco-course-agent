"""Run-to-run spread of the first turn on one page (docs/findings.md, 2 Dec 2026).

The production functions, unchanged: the search phrases (propose_queries), the reranked
candidate search (course_lines_rerank, as the first turn does it), and the judge
(suggest_skills, with the course name). N full first turns, then the judge alone a few
more times on run 1's candidates (fixed input). With LANGFUSE_TRACING=1 and the keys in
.env, each run is a trace in the session "<page>-spread" (docs/tracing.md).

    python eval/first_turn_spread.py run --session ~/compiladores_session.json \\
        --out results/<date>_compiladores_spread.json [--runs 10 --judge-repeats 3]
    python eval/first_turn_spread.py report results/2026-12-02_compiladores_spread.json

report prints every figure the findings entry and the README quote, from the file.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))


# --- the figures ---------------------------------------------------------------------

def jaccard(sets: list[set]) -> float:
    """Mean pairwise Jaccard overlap."""
    pairs = list(itertools.combinations(sets, 2))
    return round(sum(len(a & b) / len(a | b) if a | b else 1.0 for a, b in pairs) / len(pairs), 3)


def report(data: dict) -> dict:
    runs = data["runs"]
    n = len(runs)
    kept = [{k["id"] for k in r["kept"]} for r in runs]
    present = [{c["id"] for c in r["candidates"]} for r in runs]
    labels = {k["id"]: k["label"] for r in runs for k in r["kept"]}
    times_kept = Counter(i for s in kept for i in s)
    times_present = {i: sum(i in p for p in present) for i in labels}
    modal = {i for i, k in times_kept.items() if k > n / 2}       # kept in most runs
    # each run's difference from the usual kept set, by cause: the candidate set (the skill
    # was not a candidate, or a candidate only in a minority of runs) or the judge (the
    # skill was a candidate, judged differently)
    causes = Counter()
    for r in range(n):
        for i in labels:
            if (i in kept[r]) == (i in modal):
                continue
            if i in modal:
                causes["candidates" if i not in present[r] else "judge"] += 1
            else:
                causes["candidates" if times_present[i] <= n / 2 else "judge"] += 1
    # runs whose candidates were identical, in the same order, but whose kept sets differ
    groups: dict = {}
    for r, run in enumerate(runs, 1):
        groups.setdefault(tuple(c["id"] for c in run["candidates"]), []).append(r)
    flips = [g for g in groups.values() if len(g) > 1 and len({frozenset(kept[r - 1]) for r in g}) > 1]
    judge_only = [{k["id"] for k in j} for j in data.get("judge_only_on_run1", [])]
    return {
        "kept_per_run": [len(s) for s in kept],
        "jaccard": {"phrases": jaccard([{q.lower() for q in r["phrases"]} for r in runs]),
                    "candidates": jaccard(present), "kept": jaccard(kept),
                    "judge_only_fixed_input": jaccard([kept[0], *judge_only]) if judge_only else None},
        "phrases_in_all_runs": len(set.intersection(*[{q.lower() for q in r["phrases"]} for r in runs])),
        "phrases_distinct": len(set.union(*[{q.lower() for q in r["phrases"]} for r in runs])),
        "candidates_in_all_runs": len(set.intersection(*present)),
        "candidates_distinct": len(set.union(*present)),
        "skills": sorted(([labels[i], times_kept[i], times_present[i]] for i in labels),
                         key=lambda x: (-x[1], x[0])),
        "core": sorted(labels[i] for i in labels if times_kept[i] == n),
        "differences": {"total": sum(causes.values()), **causes},
        "identical_input_runs_with_different_kept": [
            {"runs": g, "kept": [len(kept[r - 1]) for r in g]} for g in flips],
    }


# --- the runs -----------------------------------------------------------------------------

async def run(session_file: Path, out: Path, n_runs: int, repeats: int) -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    import judge_batch as jb
    import replay_profiles as rp

    from esco_agent import tracing
    from esco_agent.suggest import propose_queries, suggest_skills
    s = json.loads(session_file.read_text(encoding="utf-8"))
    sec, name = s["agent"]["course"], s["course_name"]
    tag = session_file.stem.split("_")[0]
    model, judge = rp.judge_llm()
    server = rp.start_server()
    attrs = {"session_id": f"{tag}-spread", "user_id": "experiment",
             "tags": ["experiment:spread", f"linker:{jb.PROFILE}"]}

    async def first_turn(r: int) -> dict:
        with tracing.turn("spread: first turn", metadata={"run": r}, **attrs):
            t0 = time.monotonic()
            queries = await propose_queries(judge, sec)
            cands, link_s, ran = await jb.candidates(server, sec, queries)
            res = await suggest_skills(cands, judge, sec, course_name=name)
        return {"run": r, "phrases": queries, "turn_profile": ran, "linker_s": link_s,
                "candidates": [{"id": c["id"], "label": c["label"], "found_by": c.get("found_by")} for c in cands],
                "kept": [{"id": k["id"], "label": k["label"]} for k in res["suggested"]],
                "seconds": round(time.monotonic() - t0, 1)}
    runs = []
    for r in range(1, n_runs + 1):
        runs.append(await first_turn(r))
        print(f"run {r}: {len(runs[-1]['phrases'])} phrases, {len(runs[-1]['candidates'])} candidates, "
              f"kept {len(runs[-1]['kept'])} ({runs[-1]['turn_profile']})", flush=True)
    # the judge alone on run 1's candidates (the linker gives the same candidates again)
    cands1, _, _ = await jb.candidates(server, sec, runs[0]["phrases"])
    same = [c["id"] for c in cands1] == [c["id"] for c in runs[0]["candidates"]]
    judge_only = []
    for r in range(1, repeats + 1):
        with tracing.turn("spread: judge only", metadata={"repeat": r}, **attrs):
            res = await suggest_skills(cands1, judge, sec, course_name=name)
        judge_only.append([{"id": k["id"], "label": k["label"]} for k in res["suggested"]])
        print(f"judge only {r}: kept {len(judge_only[-1])}", flush=True)
    data = {"page": str(session_file.name), "model_asked": model,
            "settings": "ChatDeepSeek(temperature=0, max_retries=0), response_format json_object; "
                        "top_p and seed not set",
            "runs": runs, "judge_only_on_run1": judge_only, "run1_candidates_regathered_identical": same}
    data["jaccard"] = report(data)["jaccard"]
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    if tracing.client() is not None:
        tracing.client().flush()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--session", type=Path, required=True, help="a session file: its page and course name")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--runs", type=int, default=10)
    r.add_argument("--judge-repeats", type=int, default=3)
    p = sub.add_parser("report")
    p.add_argument("file", type=Path)
    a = ap.parse_args()
    if a.cmd == "run":
        if a.out.exists():
            sys.exit(f"{a.out} exists")
        os.environ.setdefault("LANGFUSE_TRACING", "1")
        asyncio.run(run(a.session.expanduser(), a.out, a.runs, a.judge_repeats))
    else:
        print(json.dumps(report(json.loads(a.file.read_text(encoding="utf-8"))), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
