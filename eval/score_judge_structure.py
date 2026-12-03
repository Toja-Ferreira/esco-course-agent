"""Score the judge structure experiment against docs/judge_structure_rule.md.

Labels: the author's 93, v3, the 1 Dec batch and prompt sheets (an earlier label wins);
not the 3 Dec held-out sheet. Same measures as eval/score_judge_prompt.py: right /
borderline / wrong per run on the 6 dev courses, strict precision (95% bootstrap over
courses), and the runs keeping each of the 5 teaching skills; then every course + skill
kept in a different number of runs by the two prompts, with its label.

    python eval/score_judge_structure.py --out results/2026-12-03_judge_structure_scores.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
from score_judge_prompt import PLURI, TEACHING, summary  # noqa: E402
from score_profiles import read_labels  # noqa: E402

RES = ROOT / "results"
RUNS = RES / "2026-12-03_judge_structure_runs.json"
LABELS = (RES / "2026-11-26_labels_human.csv", RES / "2026-11-27_replay_new_unlabelled_v3.csv",
          RES / "2026-12-01_judge_batch_unlabelled.csv", RES / "2026-12-01_judge_prompt_unlabelled.csv")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    a = ap.parse_args()
    data = json.loads(RUNS.read_text(encoding="utf-8"))
    labels = read_labels(*LABELS)
    for sid, name in TEACHING.items():
        assert labels.get((PLURI, sid)) == "right", name
    out = {"labels": [p.name for p in LABELS], "prompts": {}}
    kept = {}
    for p in ("current", "new"):
        dev = [[{"course": c["course"], "suggested": c["by_prompt"][p]["suggested"]} for c in run]
               for run in data["runs"]]
        s = summary(dev, labels)
        s["borderline_per_run"] = round(statistics.mean(r["borderline"] for r in s["per_run"]), 2)
        pluri = [{x["id"] for x in next(c for c in run if c["course"] == PLURI)["suggested"]} for run in dev]
        s["teaching_skills_kept_per_run"] = {name: [sid in ids for ids in pluri] for sid, name in TEACHING.items()}
        s["teaching_skills_runs_kept"] = {name: sum(v) for name, v in s["teaching_skills_kept_per_run"].items()}
        out["prompts"][p] = s
        for run in dev:
            for c in run:
                for x in c["suggested"]:
                    k = (c["course"], x["id"])
                    kept.setdefault(k, {"label": x["label"], "evidence": {}, "current": 0, "new": 0})[p] += 1
                    kept[k]["evidence"].setdefault(p, [f"[{e['section']}] {e['text']}" for e in x.get("evidence") or []])
    out["changed"] = sorted(
        ({"course": c, "skill": v["label"], "label": labels.get((c, sid), "unlabelled"),
          "runs_current": v["current"], "runs_new": v["new"], "evidence": v["evidence"]}
         for (c, sid), v in kept.items() if v["current"] != v["new"]),
        key=lambda r: (r["runs_new"] - r["runs_current"], r["course"], r["skill"]))
    cur, new = out["prompts"]["current"], out["prompts"]["new"]
    crit = {
        "right": [new["right_per_run"], f">= {cur['right_per_run']}", new["right_per_run"] >= cur["right_per_run"]],
        "precision": [new["precision_strict"], f">= {cur['precision_strict'] - 0.02:.3f}",
                      new["precision_strict"] >= cur["precision_strict"] - 0.02],
        "wrong": [new["wrong_per_run"], f"<= {cur['wrong_per_run']}", new["wrong_per_run"] <= cur["wrong_per_run"]],
        "teaching": [new["teaching_skills_runs_kept"], "each >= 2 of 3",
                     all(n >= 2 for n in new["teaching_skills_runs_kept"].values())],
    }
    out["criteria"] = {k: {"value": v[0], "needs": v[1], "pass": v[2]} for k, v in crit.items()}
    out["verdict"] = ("add the rule" if all(v[2] for v in crit.values())
                      else "don't add the rule: " + ", ".join(k for k, v in crit.items() if not v[2]) + " fails")
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
