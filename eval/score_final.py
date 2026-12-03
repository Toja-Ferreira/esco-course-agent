"""Final scoring round (3 Dec 2026): the final system's first turn, dev vs held-out.

  dev       the 6 dev courses: the production judge on the cached 1 Dec phrases and
            candidates (course_lines_rerank, k=6, batch 30), 3 runs: the "current" arm of
            results/2026-12-03_judge_structure_runs.json. Labels: the author's (the 93, v3,
            the 1 Dec batch and prompt sheets); every suggestion is labelled.
  held-out  the 6 held-out courses: 3 first turns each through the app
            (results/2026-12-03_heldout_replay.json). Labels: Claude's, blind
            (results/2026-12-03_heldout_labels_claude.csv).
  dev_claude  the dev runs again, labelled by the same blind Claude labeller
            (results/2026-12-03_dev_labels_claude.csv): the like-for-like comparison.

Per set: right / borderline / wrong per run, strict and lenient precision with 95%
bootstrap intervals over courses, and the mean pairwise overlap (Jaccard) of the kept
skills across the 3 runs, per course.

    python eval/score_final.py --out results/2026-12-03_final_scores.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
from first_turn_spread import jaccard  # noqa: E402
from score_judge_batch import boot_precision  # noqa: E402
from score_profiles import VERDICTS, counts, precision, read_labels  # noqa: E402

RES = ROOT / "results"
AUTHOR = (RES / "2026-11-26_labels_human.csv", RES / "2026-11-27_replay_new_unlabelled_v3.csv",
          RES / "2026-12-01_judge_batch_unlabelled.csv", RES / "2026-12-01_judge_prompt_unlabelled.csv")
CLAUDE = (RES / "2026-12-03_heldout_labels_claude.csv",)
# the same blind Claude labeller on the dev suggestions: dev vs held-out with one labeller
CLAUDE_DEV = (RES / "2026-12-03_dev_labels_claude.csv",)


def score(runs: list, labels: dict) -> dict:
    """runs: per run, [{course, suggested}]."""
    per = counts(runs, labels)
    courses = sorted(per)
    per_run = [{v: sum(per[c][r][v] for c in courses) for v in (*VERDICTS, "unlabelled")}
               for r in range(len(runs))]
    strict, lenient = precision(per, courses)
    by_course = {}
    for c in courses:
        sets = [{s["id"] for x in run if x["course"] == c for s in x["suggested"]} for run in runs]
        s, l = precision(per, [c])
        by_course[c] = {"kept_per_run": [len(x) for x in sets], "overlap": jaccard(sets),
                        "precision_strict": round(s, 3), "precision_lenient": round(l, 3)}
    lenient_ci = boot_precision({c: [{"right": n["right"] + n["borderline"], "borderline": 0,
                                      "wrong": n["wrong"]} for n in per[c]] for c in courses}, courses)
    return {"courses": courses, "per_run": per_run,
            **{f"{v}_per_run": round(statistics.mean(r[v] for r in per_run), 2) for v in VERDICTS},
            "unlabelled": sum(r["unlabelled"] for r in per_run),
            "precision_strict": round(strict, 3), "precision_strict_ci95": boot_precision(per, courses),
            "precision_lenient": round(lenient, 3), "precision_lenient_ci95": lenient_ci,
            "overlap_mean": round(statistics.mean(b["overlap"] for b in by_course.values()), 3),
            "by_course": by_course}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    a = ap.parse_args()
    js = json.loads((RES / "2026-12-03_judge_structure_runs.json").read_text(encoding="utf-8"))
    dev = [[{"course": c["course"], "suggested": c["by_prompt"]["current"]["suggested"]} for c in run]
           for run in js["runs"]]
    ho = json.loads((RES / "2026-12-03_heldout_replay.json").read_text(encoding="utf-8"))["runs"]
    held = [[{"course": x["course"], "suggested": x["suggested"]} for x in ho if x["run"] == r]
            for r in sorted({x["run"] for x in ho})]
    out = {"dev": {"labeller": "author", **score(dev, read_labels(*AUTHOR))},
           "dev_claude": {"labeller": "Claude (blind subagents)", **score(dev, read_labels(*CLAUDE_DEV))},
           "held_out": {"labeller": "Claude (blind subagents)", **score(held, read_labels(*CLAUDE))}}
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
