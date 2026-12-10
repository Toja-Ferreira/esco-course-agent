"""The contrast step (src/esco_agent/contrast.py) offline: on the saved first-turn suggestions of
the 10 Dec subject-area test, scored with that test's labels. Development data: the step's
prompt may be adjusted on these courses.

    python eval/contrast_step.py run OUT.json       # 126 first turns, only the new calls (DeepSeek)
    python eval/contrast_step.py score RUN.json...  # before/after, per arm
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "eval"), str(ROOT / "src")]
import page_length as pl  # noqa: E402
import subject_area_run as sr  # noqa: E402

ARMS = {"A: dev": "A", "D: new, inside": "D", "E: new, outside": "E", "C": "C", "H": "H", "D+E": "DE", "all": "ADECH"}
TURNS_AT_ONCE = 4


def typed(turns: list[dict]) -> list[dict]:
    """Each suggested skill with its ESCO type, which the runs did not keep."""
    import pandas as pd
    t = pd.read_parquet(ROOT / "data/skills.parquet")
    kind = {u.rsplit("/", 1)[1]: k for u, k in zip(t.conceptUri, t.skillType)}
    return [{**x, "suggested": [{**s, "type": kind[s["id"]]} for s in x["suggested"]]}
            for x in turns]


def saved() -> list[dict]:
    """The 126 saved turns."""
    return typed(sr.old_runs() + sr.new_runs()["runs"])


def run(out: Path, turns: list[dict] | None = None, pages: dict | None = None) -> None:
    """turns, pages: of another test (eval/ranking_cap.py); the 126 saved turns if left out."""
    from dotenv import load_dotenv

    from esco_agent import contrast, llm_calls, usage
    load_dotenv(ROOT / ".env")
    if out.exists():
        sys.exit(f"{out} exists")
    pages, turns = pages or sr.all_pages(), turns or saved()

    async def go():
        llm, room = llm_calls.deepseek(json_output=True), asyncio.Semaphore(TURNS_AT_ONCE)

        async def one(x):
            async with room:
                used, log, at, t0 = usage.start(), llm_calls.start(), datetime.now(timezone.utc), time.monotonic()
                r = await contrast.contrast(x["suggested"], llm, pages[x["course"]]["title"])
                return {"course": x["course"], "run": x["run"], "at": at.isoformat(timespec="seconds"),
                        "dropped": [s["id"] for s in r["dropped"]], "groups": r["groups"],
                        "seconds": round(time.monotonic() - t0, 2), "usage": used, "timeouts": len(log),
                        "cost_usd": pl.cost_usd(used, at)}
        return await asyncio.gather(*[asyncio.create_task(one(x)) for x in turns])
    res = {"prompt_sha": hashlib.sha256(contrast.PROMPT.encode()).hexdigest()[:12], "prompt": contrast.PROMPT,
           "turns": asyncio.run(go())}
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def tally(turns: list[dict], label: dict, gone: dict) -> dict:
    """course -> counts of right/borderline/wrong, all runs together, before and after."""
    out: dict = {}
    for x in turns:
        c = out.setdefault(x["course"], (Counter(), Counter()))
        for s in x["suggested"]:
            v = label[x["course"], s["id"]]
            c[0][v] += 1
            c[1][v] += s["id"] not in gone[x["course"], x["run"]]
    return out


def precision(n: Counter) -> tuple[float, float]:
    total = sum(n.values()) or 1
    return n["right"] / total, (n["right"] + n["borderline"]) / total


def score(path: Path) -> dict:
    import numpy as np
    res, turns = json.loads(path.read_text(encoding="utf-8")), saved()
    label = {(r["course"], r["skill_id"]): r["verdict"] for r in sr.read(sr.LABELS_OUT)}
    gone = {(t["course"], t["run"]): set(t["dropped"]) for t in res["turns"]}
    per, rng, arms = tally(turns, label, gone), np.random.default_rng(0), {}

    def total(cs, after):
        return sum((per[c][after] for c in cs), Counter())
    for name, letters in ARMS.items():
        cs = [c for c in per if c[0] in letters]
        b, a = total(cs, 0), total(cs, 1)
        gains = []
        for _ in range(2000):
            d = rng.choice(cs, len(cs))
            gains.append(precision(total(d, 1))[0] - precision(total(d, 0))[0])
        arms[name] = {
            "per_run": {v: [round(x[v] / 3, 1) for x in (b, a)] for v in ("right", "borderline", "wrong")},
            "right_lost": round(1 - a["right"] / b["right"], 3),
            "borderline_removed": round(1 - a["borderline"] / b["borderline"], 3),
            "wrong_removed": round(1 - a["wrong"] / b["wrong"], 3),
            "strict": [round(precision(x)[0], 3) for x in (b, a)],
            "strict_gain": round(precision(a)[0] - precision(b)[0], 3),
            "strict_gain_ci95": [round(float(np.percentile(gains, q)), 3) for q in (2.5, 97.5)],
            "lenient": [round(precision(x)[1], 3) for x in (b, a)]}
    by_course = {c: {"strict": [round(precision(x)[0], 3) for x in n], "right_per_run": [round(x["right"] / 3, 1) for x in n],
                     "all_per_run": [round(sum(x.values()) / 3, 1) for x in n]} for c, n in per.items()}
    # the dev courses by the author's own earlier labels, where the suggestion has one
    import score_final as sf
    author, dev = sf.read_labels(*sf.AUTHOR), (Counter(), Counter())
    for x in turns:
        for s in x["suggested"] if x["course"][0] == "A" else ():
            v = author.get((x["course"][2:], s["id"]), "unlabelled")
            dev[0][v] += 1
            dev[1][v] += s["id"] not in gone[x["course"], x["run"]]
    unlabelled = [n.pop("unlabelled", 0) for n in dev]
    # the diagnosis's pairs (both skills suggested together), per run
    from closer_skill_diagnosis import load
    pairs = Counter((x["less"] in gone[x["course"], k], x["closer"] in gone[x["course"], k])
                    for x in load()[3] if x["both"] == x["runs"] for k in x["both"])
    t = res["turns"]
    no_cache = [pl.cost_usd({**x["usage"], "cached_input_tokens": 0}, datetime.fromisoformat(x["at"])) for x in t]
    groups = [g for x in t for g in x["groups"]]
    secs = sorted(x["seconds"] for x in t)
    return {"file": path.name, "prompt_sha": res["prompt_sha"], "arms": arms, "by_course": by_course,
            "dev_by_the_authors_labels": {
                "per_run": {v: [round(n[v] / 3, 1) for n in dev] for v in ("right", "borderline", "wrong")},
                "unlabelled_per_run": [round(n / 3, 1) for n in unlabelled],
                "right_lost": round(1 - dev[1]["right"] / dev[0]["right"], 3),
                "strict": [round(precision(n)[0], 3) for n in dev], "lenient": [round(precision(n)[1], 3) for n in dev]},
            "pairs_times_runs": {"n": sum(pairs.values()), "only the less fitting one dropped": pairs[True, False],
                                 "both kept": pairs[False, False], "both dropped": pairs[True, True],
                                 "only the closer one dropped": pairs[False, True]}, "step": {
        "turns": len(t), "calls_per_turn": round(sum(x["usage"]["calls"] for x in t) / len(t), 2),
        "groups": len(groups), "group_size_median_max": [sorted(len(g["skills"]) for g in groups)[len(groups) // 2],
                                                         max(len(g["skills"]) for g in groups)],
        "retried": sum(g["attempts"] > 1 for g in groups), "kept_after_failure": sum(g["verdicts"] is None for g in groups),
        "timeouts": sum(x["timeouts"] for x in t), "cost_usd": round(sum(x["cost_usd"] for x in t), 4),
        "cost_per_turn_usd": round(sum(x["cost_usd"] for x in t) / len(t), 6),
        "cost_per_turn_without_cache_usd": round(sum(no_cache) / len(t), 6),
        "seconds_median_p95_max": [secs[len(secs) // 2], secs[int(len(secs) * .95)], secs[-1]]}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("run", "score"))
    ap.add_argument("files", nargs="+", type=Path)
    a = ap.parse_args()
    if a.step == "run":
        run(a.files[0])
    else:
        print(json.dumps([score(f) for f in a.files], indent=1, ensure_ascii=False))
