"""Score the linker profiles' first-turn replays with the author's labels.

For after the v3 sheet is labelled. Labels: the author's 93
(results/2026-11-26_labels_human.csv) plus the labelled v3 sheet
(results/2026-11-27_replay_new_unlabelled_v3.csv), matched to every replayed
suggestion by course + skill_id. The key file is not needed: the run files say
which profile and run made each suggestion.

    python eval/score_profiles.py --out results/<date>_replay_k6_scores.json

Reports, per profile:
  - per course and run: right, partly right (borderline), wrong, unlabelled;
  - precision (strict: right; lenient: right + partly right) over all runs'
    labelled suggestions, with a 95% bootstrap interval over courses;
  - paired differences against default (same courses in every bootstrap draw):
    precision, and right suggestions per run;
  - known skills lost: skills labelled right that some default run suggests and
    no run of the profile does (and, separately, of the author's 93, which ones
    the profile finds in no run).
A suggestion with no label counts in "unlabelled" and is left out of precision.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ("default", "course_lines", "course_lines_rerank")
VERDICTS = ("right", "borderline", "wrong")


def read_labels(*paths: Path) -> dict:
    """(course, skill_id) -> verdict; a later file does not override an earlier one."""
    out: dict = {}
    for p in paths:
        with open(p, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                v = (r.get("verdict") or "").strip().lower()
                if v in VERDICTS:
                    out.setdefault((r["course"], r["skill_id"]), v)
    return out


def load_runs(runs_dir: Path, tag: str, profile: str) -> list[list[dict]]:
    return json.loads((runs_dir / f"2026-11-27_replay_{tag}_{profile}.json").read_text(encoding="utf-8"))["runs"]


def counts(runs, labels) -> dict:
    """course -> per run {right, borderline, wrong, unlabelled}."""
    out: dict = {}
    for run in runs:
        for c in run:
            n = dict.fromkeys((*VERDICTS, "unlabelled"), 0)
            for s in c["suggested"]:
                n[labels.get((c["course"], s["id"]), "unlabelled")] += 1
            out.setdefault(c["course"], []).append(n)
    return out


def precision(per_course: dict, courses) -> tuple[float, float]:
    tot = dict.fromkeys(VERDICTS, 0)
    for c in courses:
        for n in per_course[c]:
            for v in VERDICTS:
                tot[v] += n[v]
    lab = sum(tot.values())
    if not lab:
        return float("nan"), float("nan")
    return tot["right"] / lab, (tot["right"] + tot["borderline"]) / lab


def right_per_run(per_course: dict, courses) -> float:
    runs = len(next(iter(per_course.values())))
    return sum(n["right"] for c in courses for n in per_course[c]) / runs


def score(runs_by_profile: dict, labels: dict, labels93: set, n_boot: int = 2000, seed: int = 0) -> dict:
    per = {p: counts(r, labels) for p, r in runs_by_profile.items()}
    courses = sorted(per["default"])
    rng = np.random.default_rng(seed)
    draws = [rng.choice(courses, len(courses)) for _ in range(n_boot)]
    ci = lambda xs: [float(np.nanpercentile(xs, 2.5)), float(np.nanpercentile(xs, 97.5))]
    found = {p: [{(c["course"], s["id"]) for c in run for s in c["suggested"]} for run in r]
             for p, r in runs_by_profile.items()}
    any_run = {p: set().union(*f) for p, f in found.items()}
    out = {"courses": courses, "labelled_pairs": len(labels), "profiles": {}}
    for p in runs_by_profile:
        strict, lenient = precision(per[p], courses)
        boot = [precision(per[p], d) for d in draws]
        res = {"per_course": per[p],
               "unlabelled_suggestions": sum(n["unlabelled"] for c in courses for n in per[p][c]),
               "precision_strict": strict, "precision_strict_ci95": ci([b[0] for b in boot]),
               "precision_lenient": lenient, "precision_lenient_ci95": ci([b[1] for b in boot]),
               "right_per_run": right_per_run(per[p], courses)}
        right_default = {k for k in any_run["default"] if labels.get(k) == "right"}
        res["known_right_lost_vs_default"] = sorted(map(list, right_default - any_run[p]))
        res["of_the_93_not_found"] = {v: sorted([list(k) for k in labels93 - any_run[p] if labels.get(k) == v])
                                      for v in VERDICTS}
        if p != "default":
            d_strict = [precision(per[p], d)[0] - precision(per["default"], d)[0] for d in draws]
            d_len = [precision(per[p], d)[1] - precision(per["default"], d)[1] for d in draws]
            d_right = [right_per_run(per[p], d) - right_per_run(per["default"], d) for d in draws]
            res["vs_default"] = {
                "precision_strict": strict - precision(per["default"], courses)[0],
                "precision_strict_ci95": ci(d_strict),
                "precision_lenient": lenient - precision(per["default"], courses)[1],
                "precision_lenient_ci95": ci(d_len),
                "right_per_run": res["right_per_run"] - right_per_run(per["default"], courses),
                "right_per_run_ci95": ci(d_right)}
        out["profiles"][p] = res
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs-dir", default=str(ROOT / "results"))
    ap.add_argument("--tag", default="k6")
    ap.add_argument("--labels93", default=str(ROOT / "results" / "2026-11-26_labels_human.csv"))
    ap.add_argument("--labels-v3", default=str(ROOT / "results" / "2026-11-27_replay_new_unlabelled_v3.csv"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    labels93 = set(read_labels(Path(a.labels93)))
    labels = read_labels(Path(a.labels93), Path(a.labels_v3))
    runs = {p: load_runs(Path(a.runs_dir), a.tag, p) for p in PROFILES}
    res = score(runs, labels, labels93)
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    for p, r in res["profiles"].items():
        line = (f"{p:20} strict {r['precision_strict']:.3f} {r['precision_strict_ci95']} "
                f"lenient {r['precision_lenient']:.3f} right/run {r['right_per_run']:.1f} "
                f"unlabelled {r['unlabelled_suggestions']} lost(vs default) {len(r['known_right_lost_vs_default'])}")
        if "vs_default" in r:
            v = r["vs_default"]
            line += (f" | vs default: strict {v['precision_strict']:+.3f} {v['precision_strict_ci95']}, "
                     f"right/run {v['right_per_run']:+.1f} {v['right_per_run_ci95']}")
        print(line)
    print(f"written: {a.out}")


if __name__ == "__main__":
    main()
