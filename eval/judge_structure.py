"""Judge rule on course-structure sentences (docs/judge_structure_rule.md): the current
judge prompt vs the same prompt with one more rule.

The judge only, batch 30, 3 runs each (the arms' order alternating per run), on the 6 dev
courses with the cached candidates of 1 Dec. Writes the runs and one blind sheet
(shuffled per course, key separate) of every suggestion no label covers, plus the
first-turn suggestions of the 3 Dec audit's 6 held-out courses that have no label (read
from the audit's session files and saved as an extract, since those are temporary).

    python eval/judge_structure.py run --audit-sessions <audit session dir>
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import glob
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))

import judge_batch as jb  # noqa: E402
import judge_prompt as jp  # noqa: E402
import replay_profiles as rp  # noqa: E402
from score_profiles import read_labels  # noqa: E402

from esco_agent import suggest, usage  # noqa: E402
from esco_agent.suggest import suggest_skills  # noqa: E402

RUNS = 3
DATE = "2026-12-03"
OUT = rp.RES / f"{DATE}_judge_structure_runs.json"
HELDOUT = rp.RES / f"{DATE}_heldout_first_turns.json"
SHEET = rp.RES / f"{DATE}_judge_structure_unlabelled.csv"
LABELS = (*jp.LABELS, rp.RES / "2026-12-01_judge_prompt_unlabelled.csv")
SKILL = "http://data.europa.eu/esco/skill/"
DEV = {"industrial-electronics", "maths-and-statistics", "molecular-cell-biology-labs",
       "plurilingual-intercultural-education", "programming-fundamentals", "tourism-economics",
       "compiladores"}

CURRENT_PROMPT = suggest.SUGGEST_PROMPT
NEW_RULE = """
- A sentence that only describes the course or its structure (its objectives, contents \
or assessment, e.g. «Thus, the objectives focus on:») is not evidence for a skill about \
curricula, objectives, assessment or teaching."""


def new_prompt() -> str:
    anchor = "Still cite the sentences."
    assert CURRENT_PROMPT.count(anchor) == 1
    return CURRENT_PROMPT.replace(anchor, anchor + NEW_RULE, 1)


async def judge(judge_llm, cands, sec, prompt, course_name):
    saved, suggest.SUGGEST_PROMPT = suggest.SUGGEST_PROMPT, prompt
    try:
        counter = usage.start()
        t0 = time.monotonic()
        res = await suggest_skills(cands, judge_llm, sec, course_name=course_name)
    finally:
        suggest.SUGGEST_PROMPT = saved
    keep = ("id", "label", "description", "reuse", "evidence")
    return {"suggested": [{k: s.get(k) for k in keep} for s in res["suggested"]],
            "judge_s": round(time.monotonic() - t0, 2),
            "first_attempt_valid": res["first_attempt_valid"], **counter}


def heldout(session_dir: str) -> dict:
    """course -> the first turn's suggestions of its 3 Dec audit session (held-out only)."""
    import pandas as pd
    texts = pd.read_parquet(ROOT / "data" / "texts.parquet")
    en = texts[(texts["language"] == "en") & (texts["conceptKind"] == "skill")]
    definition = dict(zip(en["conceptUri"], en["description"]))
    out = {}
    for f in sorted(glob.glob(f"{session_dir}/*.json")):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        course = d["session"].removeprefix("audit-")
        if course in DEV:
            continue
        a = d["agent"]
        first = next(e for e in a["events"] if e["type"] == "suggested")["skills"]
        by_id = {s["uri"].removeprefix(SKILL): s for s in a["skills"] + a["rejected"] + a["undecided"]}
        out[course] = [{"id": i, "label": by_id[i]["label"], "description": definition.get(SKILL + i, ""),
                        "reuse": by_id[i]["reuse"], "evidence": by_id[i]["evidence"]} for i in first]
    assert len(out) == 6, sorted(out)
    return out


async def run(session_dir: str) -> None:
    if OUT.exists():
        sys.exit(f"{OUT} exists")
    assert suggest.JUDGE_BATCH == 30
    held = heldout(session_dir)
    HELDOUT.write_text(json.dumps({"from": "3 Dec audit sessions, first turn ('suggested' event)",
                                   "courses": held}, indent=1, ensure_ascii=False), encoding="utf-8")
    cands = await jp.cached_candidates()
    model, judge_llm = rp.judge_llm()
    courses = jb.courses()
    out = {"judge_model": model, "batch": 30, "candidates": jp.CANDIDATES.name,
           "current_prompt": CURRENT_PROMPT, "new_prompt": new_prompt(), "runs": []}
    for r in range(1, RUNS + 1):
        run = []
        for course in rp.COURSES:
            sec, name = courses[course][0], jp.course_name(course)
            row = {"course": course, "course_name": name, "n_candidates": len(cands[course]), "by_prompt": {}}
            for arm in (("current", "new") if r % 2 else ("new", "current")):
                prompt = CURRENT_PROMPT if arm == "current" else new_prompt()
                row["by_prompt"][arm] = await judge(judge_llm, cands[course], sec, prompt, name)
            print(f"run {r} {course}: current {len(row['by_prompt']['current']['suggested'])}, "
                  f"new {len(row['by_prompt']['new']['suggested'])} of {len(cands[course])}", flush=True)
            run.append(row)
        out["runs"].append(run)
        OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    write_sheet(out, held)


def write_sheet(out: dict, held: dict, seed: int = 0) -> None:
    """Every unlabelled suggestion (either prompt, any run; the held-out first turns): one
    row per course + skill, shuffled per course; where each was seen is in the key only."""
    from esco_agent.labelsheet import FIELDS
    labels = read_labels(*LABELS)
    rows: dict = {}

    def add(course, s, seen):
        k = (course, s["id"])
        if k in labels:
            return
        row = rows.setdefault(k, {"skill": s, "evidence": {}, "seen": []})
        for e in s.get("evidence") or []:
            row["evidence"][e["sentence"]] = f"[{e['section']}] {e['text']}"
        row["seen"].append({**seen, "evidence": [e["sentence"] for e in s.get("evidence") or []]})

    for r, run in enumerate(out["runs"], 1):
        for c in run:
            for prompt, j in c["by_prompt"].items():
                for s in j["suggested"]:
                    add(c["course"], s, {"prompt": prompt, "run": r})
    for course, skills in held.items():
        for s in skills:
            add(course, s, {"audit_first_turn": True})
    sheet, key = [], []
    for c in [*rp.COURSES, *sorted(held)]:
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
    per = {c: sum(r["course"] == c for r in sheet) for c in [*rp.COURSES, *sorted(held)]}
    print(f"{SHEET}: {len(sheet)} rows to label {per} (key: {SHEET.with_suffix('.key.json').name}; "
          "don't open it before labelling)")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("cmd", choices=["run"])
    a.add_argument("--audit-sessions", required=True)
    args = a.parse_args()
    asyncio.run(run(args.audit_sessions))
