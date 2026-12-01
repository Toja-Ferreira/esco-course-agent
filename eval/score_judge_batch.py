"""Score the judge batch experiment against docs/judge_batch_rule.md.

Labels: the author's 93, the v3 sheet and the batch sheet, in that order (an earlier
label wins). Per batch size, on the 6 dev courses: right / borderline / wrong per run,
strict precision (95% bootstrap over courses), first-turn time on the laptop (linker +
judge per course; the phrase step is the same for every size) and judge cost per session.

    python eval/score_judge_batch.py --out results/2026-12-01_judge_batch_scores.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
from score_profiles import VERDICTS, counts, precision, read_labels  # noqa: E402

RES = ROOT / "results"
RUNS = RES / "2026-12-01_judge_batch_runs.json"
LABELS = (RES / "2026-11-26_labels_human.csv", RES / "2026-11-27_replay_new_unlabelled_v3.csv",
          RES / "2026-12-01_judge_batch_unlabelled.csv")
# deepseek-flash, peak, US$ per million tokens (off-peak is half: the same ratios)
PRICES = {"cached_input": 0.006, "input": 0.30, "output": 1.20,
          "source": "https://api-docs.deepseek.com/quick_start/pricing (deepseek-flash, peak), "
                    "as given by the author on 1 Dec 2026"}
# the rule's thresholds (docs/judge_batch_rule.md), against batch 30
RIGHT_GAIN, PRECISION_DROP, WRONG_GAIN, SLOWER_S, COST_X = 5, 0.03, 1, 15, 3


def cost(j: dict) -> float:
    hit = j["cached_input_tokens"]
    return (hit * PRICES["cached_input"] + (j["input_tokens"] - hit) * PRICES["input"]
            + j["output_tokens"] * PRICES["output"]) / 1e6


def boot_precision(per_course: dict, courses: list, n: int = 2000, seed: int = 0) -> list:
    rng = np.random.default_rng(seed)
    draws = [precision(per_course, list(rng.choice(courses, len(courses))))[0] for _ in range(n)]
    return [round(float(np.percentile(draws, 2.5)), 3), round(float(np.percentile(draws, 97.5)), 3)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    a = ap.parse_args()
    data = json.loads(RUNS.read_text(encoding="utf-8"))
    labels = read_labels(*LABELS)
    out = {"prices": PRICES, "labels": [p.name for p in LABELS], "sizes": {}}
    for size in map(str, data["sizes"]):
        dev = [[{"course": c["course"], "suggested": c["by_size"][size]["suggested"]}
                for c in run if c["course"] != "compiladores"] for run in data["runs"]]
        courses = sorted({c["course"] for c in dev[0]})
        per = counts(dev, labels)
        per_run = [{v: sum(per[c][r][v] for c in courses) for v in (*VERDICTS, "unlabelled")}
                   for r in range(len(dev))]
        rows = [c for run in data["runs"] for c in run if c["course"] != "compiladores"]
        sessions = [cost(c["by_size"][size]) for c in rows]
        out["sizes"][size] = {
            "per_run": per_run,
            "right_per_run": statistics.mean(r["right"] for r in per_run),
            "wrong_per_run": statistics.mean(r["wrong"] for r in per_run),
            "precision_strict": round(precision(per, courses)[0], 3),
            "precision_strict_ci95": boot_precision(per, courses),
            "precision_lenient": round(precision(per, courses)[1], 3),
            "first_turn_s_mean": round(statistics.mean(c["linker_s"] + c["by_size"][size]["judge_s"] for c in rows), 1),
            "first_turn_s_max": round(max(c["linker_s"] + c["by_size"][size]["judge_s"] for c in rows), 1),
            "judge_calls_per_run": sum(c["by_size"][size]["calls"] for c in rows) / len(data["runs"]),
            "judge_cost_per_session_usd": round(statistics.mean(sessions), 6),
        }
        comp = [next(c for c in run if c["course"] == "compiladores")["by_size"][size] for run in data["runs"]]
        out["sizes"][size]["compiladores"] = [[s["label"] for s in j["suggested"]] for j in comp]
    base = out["sizes"]["30"]
    for size, s in out["sizes"].items():
        if size == "30":
            continue
        crit = {
            "right_gain": [round(s["right_per_run"] - base["right_per_run"], 2), f">= +{RIGHT_GAIN}"],
            "precision": [s["precision_strict"], f">= {base['precision_strict'] - PRECISION_DROP:.3f}"],
            "wrong_gain": [round(s["wrong_per_run"] - base["wrong_per_run"], 2), f"<= +{WRONG_GAIN}"],
            "slower_s": [round(s["first_turn_s_mean"] - base["first_turn_s_mean"], 1), f"<= {SLOWER_S}"],
            "cost_x": [round(s["judge_cost_per_session_usd"] / base["judge_cost_per_session_usd"], 2), f"<= {COST_X}"],
        }
        ok = {"right_gain": crit["right_gain"][0] >= RIGHT_GAIN,
              "precision": s["precision_strict"] >= base["precision_strict"] - PRECISION_DROP,
              "wrong_gain": crit["wrong_gain"][0] <= WRONG_GAIN,
              "slower_s": crit["slower_s"][0] <= SLOWER_S,
              "cost_x": crit["cost_x"][0] <= COST_X}
        s["criteria"] = {k: {"value": v[0], "needs": v[1], "pass": ok[k]} for k, v in crit.items()}
        s["passes"] = all(ok.values())
    passing = [int(k) for k, s in out["sizes"].items() if s.get("passes")]
    out["verdict"] = (f"change the batch size to {max(passing)}" if passing
                      else "keep batch 30: no other size passes every criterion")
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
