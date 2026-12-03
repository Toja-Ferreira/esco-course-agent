"""Which signals separate right from borderline suggestions? Analysis only (no app change).

All labelled first-turn suggestions, matched by course and skill: the 93 of 20 Nov
(the author's labels), the v3 replay sheet (27 Nov) and the 1 Dec judge batch and judge
prompt sheets (199 rows, no pair in two sheets). For each signal, the rate of right,
borderline and wrong per bin with 95% Wilson intervals, and how well it orders right
above borderline: AUC (the chance a random right row ranks above a random borderline
one; 0.5 = no signal) with a 95% bootstrap interval over courses.

Signals:
  evidence   number of course sentences the judge cited (the sheet's evidence column)
  section    the section of the first cited sentence (Objectives, Learning outcomes, Contents)
  score      the linker's score: the skill's best score among the study profile's
             candidates (course_lines_rerank, the 27 Nov replay phrases, k=6:
             results/2026-12-01_judge_batch_candidates.json), in quartiles. For the 93
             (default profile, 20 Nov phrases, not saved) this is the study linker's score
             for that course and skill, not the score that surfaced it then.
  reuse      ESCO reuse level (transversal, cross-sector, sector-specific, occupation-specific)

    python eval/ordering_signals.py --out results/2026-12-03_ordering_signals.json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHEETS = {"93 (20 Nov)": "results/2026-11-26_labels_human.csv",
          "v3 (27 Nov)": "results/2026-11-27_replay_new_unlabelled_v3.csv",
          "judge batch (1 Dec)": "results/2026-12-01_judge_batch_unlabelled.csv",
          "judge prompt (1 Dec)": "results/2026-12-01_judge_prompt_unlabelled.csv"}
CANDIDATES = "results/2026-12-01_judge_batch_candidates.json"
VERDICTS = ("right", "borderline", "wrong")
REUSE = ("transversal", "cross-sector", "sector-specific", "occupation-specific")   # generic -> specific


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(c - h, 3), round(c + h, 3)]


def rows() -> list[dict]:
    cands = json.loads((ROOT / CANDIDATES).read_text(encoding="utf-8"))["candidates"]
    score = {(c, x["id"]): x["score"] for c, xs in cands.items() for x in xs}
    out = []
    for sheet, f in SHEETS.items():
        for r in csv.DictReader(open(ROOT / f, encoding="utf-8-sig")):
            ev = [e for e in r["evidence"].split(" | ") if e.strip()]
            first = re.match(r"\[([^\]]+)\]", ev[0]) if ev else None
            out.append({"sheet": sheet, "course": r["course"], "skill_id": r["skill_id"],
                        "verdict": r["verdict"].strip(), "evidence": len(ev),
                        "section": first.group(1) if first else None,
                        "score": score.get((r["course"], r["skill_id"])),
                        "reuse": r["reuse_level"].strip() or None})
    return out


def table(rs: list[dict], key, order) -> list[dict]:
    out = []
    for b in order:
        inb = [r for r in rs if key(r) == b]
        n = len(inb)
        out.append({"bin": b, "n": n, **{v: sum(r["verdict"] == v for r in inb) for v in VERDICTS},
                    **{f"{v}_rate": (round(sum(r["verdict"] == v for r in inb) / n, 3) if n else None)
                       for v in VERDICTS},
                    **{f"{v}_ci": wilson(sum(r["verdict"] == v for r in inb), n) for v in VERDICTS}})
    return out


def auc(rs: list[dict], value) -> float | None:
    """P(value(right) > value(borderline)), ties count half."""
    a = [value(r) for r in rs if r["verdict"] == "right" and value(r) is not None]
    b = [value(r) for r in rs if r["verdict"] == "borderline" and value(r) is not None]
    if not a or not b:
        return None
    return sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b))


def auc_ci(rs: list[dict], value, reps: int = 2000, seed: int = 0) -> list[float]:
    by = {}
    for r in rs:
        by.setdefault(r["course"], []).append(r)
    courses, rng, got = sorted(by), random.Random(seed), []
    for _ in range(reps):
        sample = [r for c in (rng.choice(courses) for _ in courses) for r in by[c]]
        x = auc(sample, value)
        if x is not None:
            got.append(x)
    got.sort()
    return [round(got[int(0.025 * len(got))], 3), round(got[int(0.975 * len(got)) - 1], 3)]


def analyse() -> dict:
    rs = rows()
    scored = sorted(r["score"] for r in rs if r["score"] is not None)
    q = statistics.quantiles(scored, n=4)
    quart = lambda r: None if r["score"] is None else (
        "Q1 (lowest)" if r["score"] <= q[0] else "Q2" if r["score"] <= q[1] else "Q3" if r["score"] <= q[2]
        else "Q4 (highest)")
    ev_bin = lambda r: str(min(r["evidence"], 4)) if r["evidence"] < 4 else "4+"
    reuse_rank = lambda r: REUSE.index(r["reuse"]) if r["reuse"] in REUSE else None
    section_rank = {"Objectives": 0, "Learning outcomes": 1, "Contents": 2}
    signals = {
        "evidence sentences": {"table": table(rs, ev_bin, ["1", "2", "3", "4+"]),
                               "auc": auc(rs, lambda r: r["evidence"]),
                               "auc_ci": auc_ci(rs, lambda r: r["evidence"])},
        "section of first evidence": {"table": table(rs, lambda r: r["section"], list(section_rank)),
                                      # higher = earlier in the page (objectives first)
                                      "auc": auc(rs, lambda r: -section_rank.get(r["section"], 9)),
                                      "auc_ci": auc_ci(rs, lambda r: -section_rank.get(r["section"], 9))},
        "linker score (quartiles)": {"quartile_edges": [round(x, 3) for x in q],
                                     "table": table(rs, quart, ["Q1 (lowest)", "Q2", "Q3", "Q4 (highest)"]),
                                     "rows_without_score": sum(r["score"] is None for r in rs),
                                     "auc": auc(rs, lambda r: r["score"]),
                                     "auc_ci": auc_ci(rs, lambda r: r["score"]),
                                     # the 93's score is the study linker's, not theirs: also without them
                                     "auc_without_93": auc([r for r in rs if not r["sheet"].startswith("93")],
                                                           lambda r: r["score"]),
                                     "auc_without_93_ci": auc_ci([r for r in rs if not r["sheet"].startswith("93")],
                                                                 lambda r: r["score"])},
        "reuse level": {"table": table(rs, lambda r: r["reuse"], list(REUSE)),
                        # higher = more specific
                        "auc": auc(rs, reuse_rank), "auc_ci": auc_ci(rs, reuse_rank)},
    }
    for s in signals.values():
        s["auc"] = None if s["auc"] is None else round(s["auc"], 3)
        if s.get("auc_without_93") is not None:
            s["auc_without_93"] = round(s["auc_without_93"], 3)
    return {"rows": len(rs), "courses": sorted({r["course"] for r in rs}),
            "verdicts": {v: sum(r["verdict"] == v for r in rs) for v in VERDICTS},
            "per_sheet": {s: {v: sum(r["verdict"] == v for r in rs if r["sheet"] == s) for v in VERDICTS}
                          for s in SHEETS},
            "signals": signals, "data": rs}


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, required=True)
    args = a.parse_args()
    res = analyse()
    args.out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{res['rows']} rows, {len(res['courses'])} courses, {res['verdicts']}")
    for name, s in res["signals"].items():
        print(f"\n{name}: AUC right>borderline {s['auc']} {s['auc_ci']}"
              + (f"; without the 93: {s['auc_without_93']} {s['auc_without_93_ci']}" if "auc_without_93" in s else ""))
        for t in s["table"]:
            print(f"  {t['bin']:<20} n={t['n']:<3} right {t['right']:<3} {t['right_rate']} {t['right_ci']}  "
                  f"borderline {t['borderline']:<3} {t['borderline_rate']} {t['borderline_ci']}  wrong {t['wrong']}")


if __name__ == "__main__":
    main()
