"""Overfitting check (5 Dec 2026): the original system against the final one, dev and held-out.

  original  default linker profile, the judge prompt from before abd4037
            (judge_prompt.PREVIOUS_PROMPT, set on the suggest module from here: the app and
            its prompts are unchanged), everything else as on pre-study.
  final     course_lines_rerank and the production judge prompt (score_final.py's runs).

  held-out  run here: 3 first turns per held-out course through the app, as
            heldout_replay.py ran the final system (same page, language, course name).
  dev       the original system on dev is the 27 Nov replay (default, k=6, cached phrases,
            the previous prompt): results/2026-11-27_replay_k6_default.json, not re-run.

Labels: Claude's, the blind subagents and rule of 3 Dec, on all four cells; suggestions no
Claude label covers go to one blind sheet (key separate).

    python eval/overfit_check.py run        # results/2026-12-05_overfit_heldout_original.json
    python eval/overfit_check.py sheet      # results/2026-12-05_overfit_unlabelled.csv (+ .key.json)
    python eval/overfit_check.py reasons    # results/2026-12-05_overfit_reasons_unlabelled.csv
    python eval/overfit_check.py score      # results/2026-12-05_overfit_check.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))
RES = ROOT / "results"
DATE = "2026-12-05"
HELD_ORIGINAL = RES / f"{DATE}_overfit_heldout_original.json"
DEV_ORIGINAL = RES / "2026-11-27_replay_k6_default.json"
SHEET = RES / f"{DATE}_overfit_unlabelled.csv"
LABELS_NEW = RES / f"{DATE}_overfit_labels_claude.csv"
REASONS_SHEET = RES / f"{DATE}_overfit_reasons_unlabelled.csv"
REASONS = RES / f"{DATE}_overfit_reasons_claude.csv"
OUT = RES / f"{DATE}_overfit_check.json"
CLAUDE = ("2026-12-03_heldout_labels_claude.csv", "2026-12-03_dev_labels_claude.csv")
RUNS = 3


def run() -> None:
    if HELD_ORIGINAL.exists():
        sys.exit(f"{HELD_ORIGINAL} exists")
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    os.environ.pop("ESCO_AUTH", None)
    os.environ.pop("LANGFUSE_TRACING", None)
    os.environ["LINKER_PROFILE"] = "default"
    import audit
    import heldout_replay
    from fastapi.testclient import TestClient
    from judge_prompt import PREVIOUS_PROMPT

    from esco_agent import suggest
    from esco_agent.web.app import Sessions, app_version, create_app
    suggest.SUGGEST_PROMPT = PREVIOUS_PROMPT     # experiment only: the pre-abd4037 judge prompt
    used = []
    with_name = suggest.with_course_name
    suggest.with_course_name = lambda name: used.append(with_name(name)) or used[-1]
    lang = {p["course"]: p["language"] for p in audit.plan()}
    sessions = Sessions(results_dir=tempfile.mkdtemp(prefix="overfit_"))
    runs = []
    with TestClient(create_app(sessions)) as c:
        for r in range(1, RUNS + 1):
            for course in audit.TEST_COURSES:
                runs.append({"run": r, **heldout_replay.first_turn(c, sessions, course, lang[course])})
                x = runs[-1]
                assert x["linker"]["profile"] == "default", x["linker"]
                assert used and all(p == PREVIOUS_PROMPT for p in used), "judge prompt not the previous one"
                print(f"run {r} {course[:30]}: {len(x['suggested'])} of {x['n_candidates']} "
                      f"({x['seconds']} s, {x['status']}, linker {x['linker']})", flush=True)
                HELD_ORIGINAL.write_text(json.dumps(
                    {"app_version": app_version(), "system": "original: default linker, judge prompt "
                     "before abd4037", "judge_prompt_calls": len(used), "runs": runs},
                    indent=1, ensure_ascii=False), encoding="utf-8")


def runs_of() -> dict:
    """(system, set) -> runs, each [{course, suggested}]."""
    import score_final as sf
    js = json.loads((RES / "2026-12-03_judge_structure_runs.json").read_text(encoding="utf-8"))
    by_run = lambda xs: [[{"course": x["course"], "suggested": x["suggested"]} for x in xs if x["run"] == r]
                         for r in sorted({x["run"] for x in xs})]
    out = {("final", "dev"): [[{"course": c["course"], "suggested": c["by_prompt"]["current"]["suggested"]}
                               for c in run] for run in js["runs"]],
           ("final", "held-out"): by_run(json.loads((RES / "2026-12-03_heldout_replay.json").read_text(
               encoding="utf-8"))["runs"]),
           ("original", "dev"): [[{"course": c["course"], "suggested": c["suggested"]} for c in run]
                                 for run in json.loads(DEV_ORIGINAL.read_text(encoding="utf-8"))["runs"]]}
    if HELD_ORIGINAL.exists():
        out[("original", "held-out")] = by_run(json.loads(HELD_ORIGINAL.read_text(encoding="utf-8"))["runs"])
    assert sf.RES == RES
    return out


def claude_labels(with_new: bool = True) -> dict:
    from score_profiles import read_labels
    return read_labels(*(RES / f for f in CLAUDE), *([LABELS_NEW] if with_new and LABELS_NEW.exists() else []))


def sheet() -> None:
    """One blind sheet of the original system's suggestions no Claude label covers."""
    import heldout_replay
    if SHEET.exists():
        sys.exit(f"{SHEET} exists")
    runs = runs_of()
    assert ("original", "held-out") in runs, "run first"
    flat = [{"run": i + 1, **c} for k in (("original", "dev"), ("original", "held-out"))
            for i, run in enumerate(runs[k]) for c in run]
    heldout_replay.LABELS = CLAUDE      # skip what the 3 Dec Claude labels cover
    per = heldout_replay.write_sheet(flat, SHEET)
    print(f"{SHEET.name}: {sum(per.values())} rows {per}")


def reasons() -> None:
    """The final system's held-out borderline and wrong rows and its dev borderline rows,
    with Claude's verdict, for the same labeller to add one reason code each."""
    import csv
    if REASONS_SHEET.exists():
        sys.exit(f"{REASONS_SHEET} exists")
    runs, labels = runs_of(), claude_labels()
    rows = {}
    for f in CLAUDE:
        with open(RES / f, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                rows.setdefault((r["course"], r["skill_id"]), r)
    out = []
    for st, want in (("held-out", ("borderline", "wrong")), ("dev", ("borderline",))):
        keys = sorted({(c["course"], s["id"]) for run in runs[("final", st)] for c in run for s in c["suggested"]})
        for k in keys:
            if labels.get(k) in want:
                r = rows[k]
                out.append({"set": st, "course": k[0], "skill": r["skill"], "esco_definition": r["esco_definition"],
                            "evidence": r["evidence"], "verdict": labels[k], "reason": "", "reason_note": "",
                            "skill_id": k[1]})
    with open(REASONS_SHEET, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    print(f"{REASONS_SHEET.name}: {len(out)} rows")


# a contents line's numbering or bullet: "1.", "1.1.", "C4.", "12 -", "CHAP II -", "•"
MARKER = re.compile(r"^\s*(?:CHAP\s+[IVXLC]+|[A-Z]?\d+(?:\.\d+)*\.?|[•*\-–])\s*[.:)\-–]?\s*")
BARE_WORDS = 8    # shortcut: a word count, not a parse; a short descriptive line counts as bare


def bare(line: str) -> bool:
    """A bare topic heading: at most BARE_WORDS words once numbering and (refs) are removed."""
    text = re.sub(r"\([^)]*\)", " ", MARKER.sub("", line))
    return len(re.findall(r"[^\W\d_]+", text)) <= BARE_WORDS


def properties(course: str) -> dict:
    """The page as the app splits it (audit.page_of, intake.split_page)."""
    import audit

    from esco_agent.suggest import numbered_sentences
    from esco_agent.web.intake import split_page
    sec, _ = split_page(audit.page_of(course))
    lines = [ln for ln in sec.get("Contents", "").splitlines() if ln.strip()]
    return {"sentences": len(numbered_sentences(sec)), "sections": list(sec),
            "contents_lines": len(lines), "bare_topic_lines": sum(map(bare, lines)),
            "bare_share": round(sum(map(bare, lines)) / len(lines), 2) if lines else None}


def spearman(x: list, y: list) -> float:
    from scipy.stats import spearmanr
    return round(float(spearmanr(x, y).statistic), 2)


def score() -> None:
    import csv
    from collections import Counter

    import score_final as sf
    labels = claude_labels()
    runs = runs_of()
    cells = {f"{sy}/{st}": sf.score(r, labels) for (sy, st), r in runs.items()}
    for v in cells.values():
        assert v["unlabelled"] == 0, "label every suggestion first"
    reasons = list(csv.DictReader(open(REASONS, newline="", encoding="utf-8-sig")))
    codes = "abcdef"
    by = {}
    for r in reasons:
        by.setdefault((r["set"], r["course"]), Counter())[r["reason"]] += 1
    reason_table = {f"{st}/{c}": {k: n[k] for k in codes} for (st, c), n in sorted(by.items())}
    for st in ("held-out", "dev"):
        tot = Counter()
        for (s2, _), n in by.items():
            if s2 == st:
                tot.update(n)
        reason_table[f"{st}/all"] = {k: tot[k] for k in codes}
    for v in ("borderline", "wrong"):
        reason_table[f"held-out/all {v}"] = dict(Counter(r["reason"] for r in reasons
                                                        if r["set"] == "held-out" and r["verdict"] == v))
    import audit
    props = {}
    for st, courses in (("dev", audit.DEV), ("held-out", audit.TEST_COURSES)):
        for c in courses:
            f, o = cells[f"final/{st}"], cells[f"original/{st}"]
            fb = f["by_course"][c]
            per = sf.counts(runs[("final", st)], labels)[c]
            props[c] = {"set": st, **properties(c),
                        "suggestions_per_run_final": round(sum(fb["kept_per_run"]) / len(fb["kept_per_run"]), 1),
                        "suggestions_per_run_original": round(sum(o["by_course"][c]["kept_per_run"]) / 3, 1),
                        "borderline_share_final": round(sum(n["borderline"] for n in per) /
                                                        max(1, sum(n["right"] + n["borderline"] + n["wrong"] for n in per)), 3),
                        "strict_final": fb["precision_strict"], "strict_original": o["by_course"][c]["precision_strict"],
                        "lenient_final": fb["precision_lenient"], "lenient_original": o["by_course"][c]["precision_lenient"]}
    cs = list(props)
    pattern = {f"{a} vs {b}": spearman([props[c][a] for c in cs], [props[c][b] for c in cs])
               for a in ("bare_share", "sentences", "suggestions_per_run_final")
               for b in ("strict_final", "borderline_share_final")}
    # held-out without its largest course: does one course drive the average?
    drop = {}
    for sy in ("final", "original"):
        r = runs[(sy, "held-out")]
        big = max(audit.TEST_COURSES, key=lambda c: cells[f"{sy}/held-out"]["by_course"][c]["kept_per_run"][0])
        rest = [[x for x in run if x["course"] != big] for run in r]
        s = sf.score(rest, labels)
        drop[sy] = {"without": big, "precision_strict": s["precision_strict"],
                    "precision_strict_ci95": s["precision_strict_ci95"]}
    # cross-check on dev only (the author labelled every dev suggestion of both systems)
    author = sf.read_labels(*sf.AUTHOR)
    author_dev = {sy: {x: v[x] for x in ("right_per_run", "borderline_per_run", "wrong_per_run", "precision_strict",
                                         "precision_strict_ci95", "unlabelled")}
                  for sy in ("original", "final") for v in [sf.score(runs[(sy, "dev")], author)]}
    out = {"author_labels_dev_check": author_dev,
           "labeller": "Claude (blind subagents, the 3 Dec rule); new rows: results/" + LABELS_NEW.name,
           "systems": {"original": "default linker, judge prompt before abd4037 (dev: " + DEV_ORIGINAL.name +
                       "; held-out: " + HELD_ORIGINAL.name + ")",
                       "final": "course_lines_rerank, production judge prompt (as in results/2026-12-03_final_scores.json)"},
           "cells": {k: {x: v[x] for x in ("per_run", "right_per_run", "borderline_per_run", "wrong_per_run",
                                           "precision_strict", "precision_strict_ci95", "precision_lenient",
                                           "precision_lenient_ci95", "by_course")} for k, v in cells.items()},
           "held_out_without_largest": drop, "reason_codes": reason_table,
           "reason_code_meaning": {"a": "only the topic is named, no student activity", "b": "broader than the course shows",
                                   "c": "narrower than, or a specific case of, the course", "d": "generic or transversal",
                                   "e": "different sense, shared words only", "f": "other"},
           "course_properties": props, "bare_topic_rule": f"a Contents line of at most {BARE_WORDS} words once "
           "numbering, bullets and parenthetical references are removed",
           "spearman_over_12_courses": pattern}
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("held_out_without_largest", "spearman_over_12_courses")}, indent=1))
    for k, v in cells.items():
        print(k, v["right_per_run"], v["borderline_per_run"], v["wrong_per_run"], v["precision_strict"],
              v["precision_strict_ci95"], v["precision_lenient"], v["precision_lenient_ci95"])


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("step", choices=["run", "sheet", "reasons", "score"])
    step = a.parse_args().step
    {"run": run, "sheet": sheet, "reasons": reasons, "score": score}[step]()


if __name__ == "__main__":
    main()
