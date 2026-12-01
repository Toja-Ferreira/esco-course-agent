"""Judge batch size experiment (docs/judge_batch_rule.md): 30 (as now), 10 and 1.

The 6 dev courses plus Compiladores (its page and phrases from the session file),
course_lines_rerank, k=6, cached phrases, 3 runs. Each run gathers the candidates once
per course, then judges the same candidates with each batch size, so the sizes differ
only in the judge. Writes the runs, and one blind sheet (shuffled, key separate) of the
dev courses' suggestions that the author's labels (the 93 and v3) don't cover.

    python eval/judge_batch.py run      # results/2026-12-01_judge_batch_runs.json + sheet
"""

from __future__ import annotations

import asyncio
import csv
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))

import replay_profiles as rp  # noqa: E402
from score_profiles import read_labels  # noqa: E402

from esco_agent import linker_use, suggest, usage  # noqa: E402
from esco_agent.suggest import PER_QUERY_K, course_text, gather_candidates, suggest_skills  # noqa: E402

PROFILE = "course_lines_rerank"
SIZES = (30, 10, 1)
RUNS = 3
DATE = "2026-12-01"
OUT = rp.RES / f"{DATE}_judge_batch_runs.json"
SHEET = rp.RES / f"{DATE}_judge_batch_unlabelled.csv"
LABELS = (rp.RES / "2026-11-26_labels_human.csv", rp.RES / "2026-11-27_replay_new_unlabelled_v3.csv")
COMPILADORES = Path.home() / "compiladores_session.json"


def courses() -> dict:
    """course -> (sections, phrases)."""
    phrases = json.loads(rp.PHRASES.read_text(encoding="utf-8"))["courses"]
    out = {c: (rp.sections(c), phrases[c]) for c in rp.COURSES}
    s = json.loads(COMPILADORES.read_text(encoding="utf-8"))
    out["compiladores"] = (s["agent"]["course"], s["agent"]["events"][0]["queries"])
    return out


async def candidates(server, sec, queries):
    async def link(text, k):
        call = {"text": text, "k": k, "include_descriptions": True, "profile": linker_use.profile_for(text)}
        if linker_use.budget() is not None:
            call["rerank_budget_s"] = linker_use.budget()
        out = await server.link_text(**call)
        linker_use.record(out["linker"])
        return out["skills"]
    linker_use.start(PROFILE)
    linker_use.seed(server.linker_status())
    plan = linker_use.plan_rerank_turn(len(queries), whole_text=course_text(sec))
    linker_use.set_budget(linker_use.turn_budget_s())
    t0 = time.monotonic()
    try:
        cands = await gather_candidates(link, sec, queries)
    finally:
        linker_use.set_budget(None)
        linker_use.end_turn()
    return cands, round(time.monotonic() - t0, 2), (plan or {}).get("turn_profile")


async def judge(judge_llm, cands, sec, size):
    suggest.JUDGE_BATCH = size
    counter = usage.start()
    t0 = time.monotonic()
    res = await suggest_skills(cands, judge_llm, sec)
    keep = ("id", "label", "description", "reuse", "evidence")
    return {"suggested": [{k: s.get(k) for k in keep} for s in res["suggested"]],
            "batches": res["judge_calls"], "judge_s": round(time.monotonic() - t0, 2),
            "first_attempt_valid": res["first_attempt_valid"], **counter}


async def run() -> None:
    if OUT.exists():
        sys.exit(f"{OUT} exists")
    model, judge_llm = rp.judge_llm()
    server = rp.start_server()
    out = {"profile": PROFILE, "per_query_k": PER_QUERY_K, "judge_model": model, "sizes": SIZES,
           "rule": "docs/judge_batch_rule.md", "runs": []}
    for r in range(1, RUNS + 1):
        run = []
        for course, (sec, queries) in courses().items():
            cands, link_s, ran = await candidates(server, sec, queries)
            row = {"course": course, "n_candidates": len(cands), "linker_s": link_s, "turn_profile": ran,
                   "by_size": {}}
            for size in SIZES:
                row["by_size"][str(size)] = await judge(judge_llm, cands, sec, size)
                j = row["by_size"][str(size)]
                print(f"run {r} {course} batch {size}: {len(j['suggested'])} of {len(cands)}, "
                      f"{j['calls']} calls, judge {j['judge_s']} s", flush=True)
            run.append(row)
        out["runs"].append(run)
        OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    suggest.JUDGE_BATCH = 30
    write_sheet(out)


def write_sheet(out: dict, seed: int = 0) -> None:
    """The dev courses' suggestions (any size, any run) that no label covers: one row per
    course + skill, shuffled per course; which size and run made it goes to the key."""
    from esco_agent.labelsheet import FIELDS
    labels = read_labels(*LABELS)
    rows: dict = {}
    for r, run in enumerate(out["runs"], 1):
        for c in run:
            if c["course"] == "compiladores":
                continue
            for size, j in c["by_size"].items():
                for s in j["suggested"]:
                    k = (c["course"], s["id"])
                    if k in labels:
                        continue
                    row = rows.setdefault(k, {"skill": s, "evidence": {}, "seen": []})
                    for e in s.get("evidence") or []:
                        row["evidence"][e["sentence"]] = f"[{e['section']}] {e['text']}"
                    row["seen"].append({"batch": int(size), "run": r,
                                        "evidence": [e["sentence"] for e in s.get("evidence") or []]})
    sheet, key = [], []
    for c in rp.COURSES:
        items = sorted((k for k in rows if k[0] == c), key=lambda k: k[1])
        random.Random(f"{seed}:{c}").shuffle(items)
        for n, k in enumerate(items, 1):
            row = rows[k]
            sheet.append({"course": c, "row": n, "skill": row["skill"]["label"],
                          "esco_definition": row["skill"].get("description") or "",
                          "evidence": " | ".join(row["evidence"][i] for i in sorted(row["evidence"])),
                          "verdict": "", "note": "", "skill_id": k[1],
                          "reuse_level": row["skill"].get("reuse") or ""})
            key.append({"course": c, "row": n, "skill_id": k[1], "seen": row["seen"]})
    with open(SHEET, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(sheet)
    SHEET.with_suffix(".key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    print(f"{SHEET}: {len(sheet)} rows to label (key: {SHEET.with_suffix('.key.json').name}; "
          "don't open it before labelling)")


if __name__ == "__main__":
    if sys.argv[1:] != ["run"]:
        sys.exit(__doc__)
    asyncio.run(run())
