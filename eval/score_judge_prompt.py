"""Score the judge prompt experiment against docs/judge_prompt_rule.md.

Labels: the author's 93, v3, the batch sheet and the prompt sheet, in that order (an
earlier label wins). On the 6 dev courses, per prompt: right / borderline / wrong per run,
strict precision (95% bootstrap over courses), and how many runs keep each teaching skill
labelled right in plurilingual-intercultural-education (fixed in the rule). The current
prompt's run-to-run spread is reported next to the differences, with the 1 Dec batch
experiment's batch-30 runs (the same candidates and prompt). Compiladores separately.

    python eval/score_judge_prompt.py --out results/2026-12-01_judge_prompt_scores.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
from score_judge_batch import boot_precision  # noqa: E402
from score_profiles import VERDICTS, counts, precision, read_labels  # noqa: E402

RES = ROOT / "results"
RUNS = RES / "2026-12-01_judge_prompt_runs.json"
BATCH_RUNS = RES / "2026-12-01_judge_batch_runs.json"
LABELS = (RES / "2026-11-26_labels_human.csv", RES / "2026-11-27_replay_new_unlabelled_v3.csv",
          RES / "2026-12-01_judge_batch_unlabelled.csv", RES / "2026-12-01_judge_prompt_unlabelled.csv")
PLURI = "plurilingual-intercultural-education"
# fixed in docs/judge_prompt_rule.md before the run
TEACHING = {"89a1fa04-5a83-4c56-9b25-48ef48cdbc69": "language teaching methods",
            "59eb177a-2f30-4943-8b30-5f87dd51a80d": "apply teaching strategies",
            "e3ef4981-2cba-4b34-b273-728c3a33d04f": "apply intercultural teaching strategies",
            "b2a9587a-49a4-4384-b134-0d394be806e3": "adapt teaching to target group",
            "a117f32c-662b-4dd9-b739-1230dd04cb60": "pedagogy"}


def summary(runs: list, labels: dict) -> dict:
    per = counts(runs, labels)
    courses = sorted(per)
    per_run = [{v: sum(per[c][r][v] for c in courses) for v in (*VERDICTS, "unlabelled")}
               for r in range(len(runs))]
    strict, lenient = precision(per, courses)
    return {"per_run": per_run,
            "right_per_run": round(statistics.mean(r["right"] for r in per_run), 2),
            "wrong_per_run": round(statistics.mean(r["wrong"] for r in per_run), 2),
            "precision_strict": round(strict, 3), "precision_strict_ci95": boot_precision(per, courses),
            "precision_lenient": round(lenient, 3)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    a = ap.parse_args()
    data = json.loads(RUNS.read_text(encoding="utf-8"))
    labels = read_labels(*LABELS)
    for sid, name in TEACHING.items():
        assert labels.get((PLURI, sid)) == "right", name
    out = {"labels": [p.name for p in LABELS], "prompts": {}}
    for p in ("current", "new"):
        dev = [[{"course": c["course"], "suggested": c["by_prompt"][p]["suggested"]}
                for c in run if c["course"] != "compiladores"] for run in data["runs"]]
        s = summary(dev, labels)
        pluri = [next(c for c in run if c["course"] == PLURI) for run in dev]
        s["teaching_skills_runs_kept"] = {name: sum(sid in {x["id"] for x in c["suggested"]} for c in pluri)
                                          for sid, name in TEACHING.items()}
        comp = [next(c for c in run if c["course"] == "compiladores")["by_prompt"][p]["suggested"]
                for run in data["runs"]]
        s["compiladores"] = [[[x["label"], labels.get(("compiladores", x["id"]), "unlabelled")] for x in run]
                             for run in comp]
        out["prompts"][p] = s
    # the current prompt's spread: these 3 runs, and the 1 Dec batch-30 runs on the same candidates
    batch = json.loads(BATCH_RUNS.read_text(encoding="utf-8"))
    dec1 = [[{"course": c["course"], "suggested": c["by_size"]["30"]["suggested"]}
             for c in run if c["course"] != "compiladores"] for run in batch["runs"]]
    out["current_dec1_batch30"] = summary(dec1, labels)
    cur, new = out["prompts"]["current"], out["prompts"]["new"]
    six = [r["right"] for r in cur["per_run"]] + [r["right"] for r in out["current_dec1_batch30"]["per_run"]]
    out["current_spread"] = {"right_per_run_min_max_6_runs": [min(six), max(six)],
                             "wrong_per_run_min_max_6_runs": [
                                 min(r["wrong"] for r in cur["per_run"] + out["current_dec1_batch30"]["per_run"]),
                                 max(r["wrong"] for r in cur["per_run"] + out["current_dec1_batch30"]["per_run"])]}
    crit = {
        "right": [new["right_per_run"], f">= {cur['right_per_run']}", new["right_per_run"] >= cur["right_per_run"]],
        "precision": [new["precision_strict"], f">= {cur['precision_strict'] - 0.02:.3f}",
                      new["precision_strict"] >= cur["precision_strict"] - 0.02],
        "wrong": [new["wrong_per_run"], f"<= {cur['wrong_per_run']}", new["wrong_per_run"] <= cur["wrong_per_run"]],
        "teaching": [new["teaching_skills_runs_kept"], "each >= 2 of 3",
                     all(n >= 2 for n in new["teaching_skills_runs_kept"].values())],
    }
    out["criteria"] = {k: {"value": v[0], "needs": v[1], "pass": v[2]} for k, v in crit.items()}
    out["verdict"] = ("adopt the new prompt" if all(v[2] for v in crit.values())
                      else "keep the current prompt: " + ", ".join(k for k, v in crit.items() if not v[2]) + " fails")
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
