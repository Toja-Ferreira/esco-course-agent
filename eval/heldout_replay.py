"""The final system's first turn, 3 times on each of the 6 held-out courses, and one blind
sheet of every distinct suggestion with no label (shuffled per course, key separate).

Through the real app (TestClient), as the 3 Dec audit ran it: the page pasted as the audit
pasted it (audit.page_of), the audit's session language per course, course_lines_rerank,
the production judge prompt (the judge structure rule was not adopted). Langfuse off.

    python eval/heldout_replay.py --out results/<date>_heldout_replay.json \\
        --sheet results/<date>_judge_structure_unlabelled.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
RUNS = 3
# every label sheet so far (none covers a held-out course yet; checked, not assumed)
LABELS = ("2026-11-26_labels_human.csv", "2026-11-27_replay_new_unlabelled_v3.csv",
          "2026-12-01_judge_batch_unlabelled.csv", "2026-12-01_judge_prompt_unlabelled.csv")


def first_turn(c, sessions, course: str, language: str) -> dict:
    import audit
    title = audit.title(course)
    sid = c.post("/api/session", json={"email": "heldout-replay@test.example", "language": language,
                                       "expected": title, "course_name": title}).json()["session"]
    t0 = time.monotonic()
    r = c.post("/api/message", json={"session": sid, "text": audit.page_of(course)})
    seconds = round(time.monotonic() - t0, 1)
    from esco_agent import linker_use
    s = sessions.sessions[sid]
    state = asyncio.run(sessions._state(s))
    lk = linker_use.summary(s["linker"], s.get("linker_calls", []), s.get("linker_turns", []))
    ev = next(e for e in state["events"] if e["type"] == "suggested")
    keep = ("id", "label", "description", "reuse", "evidence")
    return {"course": course, "language": language, "status": r.status_code, "seconds": seconds,
            "sections": list(state["sections"]), "queries": ev["queries"],
            "n_candidates": ev["n_candidates"], "linker": {"profile": lk.get("profile"), "degraded": lk.get("degraded")},
            "suggested": [{k: s.get(k) for k in keep} for s in state["known"]]}


def write_sheet(runs: list[dict], sheet: Path, seed: int = 0) -> dict:
    from esco_agent.labelsheet import FIELDS
    from score_profiles import read_labels
    labels = read_labels(*(ROOT / "results" / f for f in LABELS))
    rows: dict = {}
    for r in runs:
        for s in r["suggested"]:
            k = (r["course"], s["id"])
            if k in labels:
                continue
            row = rows.setdefault(k, {"skill": s, "evidence": {}, "seen": []})
            for e in s.get("evidence") or []:
                row["evidence"][e["sentence"]] = f"[{e['section']}] {e['text']}"
            row["seen"].append({"run": r["run"], "evidence": [e["sentence"] for e in s.get("evidence") or []]})
    out, key = [], []
    courses = sorted({r["course"] for r in runs})
    for c in courses:
        items = sorted((k for k in rows if k[0] == c), key=lambda k: k[1])
        random.Random(f"{seed}:{c}").shuffle(items)
        for n, k in enumerate(items, 1):
            row = rows[k]
            out.append({"course": c, "row": n, "skill": row["skill"]["label"],
                        "esco_definition": row["skill"].get("description") or "",
                        "evidence": " | ".join(row["evidence"][i] for i in sorted(row["evidence"])),
                        "verdict": "", "note": "", "skill_id": k[1],
                        "reuse_level": row["skill"].get("reuse") or ""})
            key.append({"course": c, "row": n, "skill_id": k[1], "seen": row["seen"]})
    with open(sheet, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(out)
    sheet.with_suffix(".key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    return {c: sum(r["course"] == c for r in out) for c in courses}


def main() -> None:
    from dotenv import load_dotenv
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--sheet", type=Path, required=True)
    args = a.parse_args()
    load_dotenv(ROOT / ".env")
    os.environ.pop("ESCO_AUTH", None)
    os.environ.pop("LANGFUSE_TRACING", None)
    os.environ["LINKER_PROFILE"] = "course_lines_rerank"
    import audit
    from fastapi.testclient import TestClient

    from esco_agent.web.app import Sessions, app_version, create_app
    lang = {p["course"]: p["language"] for p in audit.plan()}
    courses = list(audit.TEST_COURSES)
    assert len(courses) == 6
    sessions = Sessions(results_dir=tempfile.mkdtemp(prefix="heldout_replay_"))
    runs = []
    with TestClient(create_app(sessions)) as c:
        for r in range(1, RUNS + 1):
            for course in courses:
                runs.append({"run": r, **first_turn(c, sessions, course, lang[course])})
                x = runs[-1]
                print(f"run {r} {course[:30]}: {len(x['suggested'])} of {x['n_candidates']} "
                      f"({x['seconds']} s, {x['status']}, linker {x['linker']})", flush=True)
                args.out.write_text(json.dumps({"app_version": app_version(), "runs": runs},
                                               indent=1, ensure_ascii=False), encoding="utf-8")
    per = write_sheet(runs, args.sheet)
    print(f"{args.sheet}: {sum(per.values())} rows {per} (key: {args.sheet.with_suffix('.key.json').name}; "
          "not opened)")


if __name__ == "__main__":
    main()
