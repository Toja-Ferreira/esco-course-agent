"""The top-12 cap test's figures beyond the rule's marks (docs/findings.md, 11 Dec 2026): each order's own
interval, every unit, and the author's agreement with Claude. Runs after `eval/ranking_cap.py score`, which
gives the verdict; nothing here decides it.

    python eval/ranking_cap_report.py      # -> results/2026-12-10_ranking_test_report.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "eval"), str(ROOT / "src")]
import ranking as rk  # noqa: E402
import ranking_cap as rc  # noqa: E402
from esco_agent.labelsheet import chance_corrected  # noqa: E402

OUT = rc.OUT.with_name("2026-12-10_ranking_test_report.json")
ORDERS = ("current", "v3_ranks")
# columns of a row: rk.tally's 5 (right, borderline, labelled in the top 12; right in all; runs), then
# the most right skills the 12 could hold, and the skills shown
FIGURES = {"strict": lambda z: z[..., 0] / z[..., 2], "lenient": lambda z: (z[..., 0] + z[..., 1]) / z[..., 2],
           "right_below_share": lambda z: 1 - z[..., 0] / z[..., 3], "filled": lambda z: z[..., 0] / z[..., 5]}


def rows(label: dict, gone: dict) -> dict:
    """course -> order -> its runs summed."""
    out: dict = {}
    for t in rc.turns():
        if any(c == t["course"] for c, _ in label):
            mine = out.setdefault(t["course"], {o: np.zeros(7) for o in ORDERS})
            for o, ids in rc.lists(t, gone[t["course"], t["run"]]).items():
                v = [label[t["course"], i] for i in ids]
                mine[o] += [*rk.tally(v, rc.TOP), min(rc.TOP, v.count("right")), len(v)]
    return out


def figures(z: np.ndarray) -> dict:
    return {**{k: round(float(f(z)), 3) for k, f in FIGURES.items()}, "right_per_run": round(z[3] / z[4], 2),
            "right_below_per_run": round((z[3] - z[0]) / z[4], 2), "shown_per_run": round(z[6] / z[4], 1)}


def pooled(per: dict) -> dict:
    z = {o: np.array([x[o] for x in per.values()]) for o in ORDERS}
    both = np.concatenate([z["v3_ranks"], z["current"]], axis=1)
    out = {o: {**figures(z[o].sum(0)), "ci95": {k: rk.interval(z[o], f) for k, f in FIGURES.items()}} for o in ORDERS}
    out["difference"] = {k: {"value": round(float(f(both.sum(0)[:7]) - f(both.sum(0)[7:])), 3),
                             "ci95": rk.interval(both, lambda x, f=f: f(x[..., :7]) - f(x[..., 7:]))} for k, f in FIGURES.items()}
    return out


def compared(pairs: list[tuple[str, str]]) -> dict:
    """(Claude's, the author's) verdicts of the same suggestions."""
    r = chance_corrected([a for a, _ in pairs], [b for _, b in pairs], rk.VERDICTS)
    return {"n": len(pairs), **{k: round(r[k], 3) for k in ("agreement", "kappa", "ac1")},
            "claude / author": {f"{a} / {b}": sum(p == (a, b) for p in pairs) for a in rk.VERDICTS for b in rk.VERDICTS}}


def main() -> None:
    if not rc.OUT.exists():
        sys.exit("score the test first: python eval/ranking_cap.py score")
    claude, author, units = rc.labels(rc.CLAUDE), rc.labels(rc.AUTHOR), rc.pages()
    contrast, runs = (json.loads(p.read_text(encoding="utf-8")) for p in (rc.CONTRAST, rc.RUNS))
    gone = {(t["course"], t["run"]): set(t["dropped"]) for t in contrast["turns"]}
    shared = {k: v for k, v in claude.items() if k in author}
    per = {"claude": rows(claude, gone), "author": rows(author, gone), "claude on the author's 6": rows(shared, gone)}
    by = {c: [(claude[k], v) for k, v in author.items() if k[0] == c] for c in sorted({c for c, _ in author})}
    rng, draws = np.random.default_rng(0), []
    for _ in range(2000):                                             # over the 6 units
        r = chance_corrected(*zip(*[p for c in rng.choice(list(by), len(by)) for p in by[c]]), rk.VERDICTS)
        draws.append([r[k] for k in ("agreement", "kappa", "ac1")])
    every = compared([p for x in by.values() for p in x])
    every["ci95"] = dict(zip(("agreement", "kappa", "ac1"), np.percentile(draws, [2.5, 97.5], axis=0).T.round(3).tolist()))
    v3_cost, v3_calls = (sum(x) for x in zip(*((t["cost_usd"], t["usage"]["calls"]) for t in contrast["turns"])))
    res = {"label_sets": {k: pooled(v) for k, v in per.items()},
           "units": {c: {"title": units[c]["title"], **{who: {o: figures(x[c][o]) for o in ORDERS} for who, x in per.items() if c in x}}
                     for c in units},
           "agreement": {"all": every, **{c: compared(x) for c, x in by.items()}},
           "cost_usd": {"first turns": runs["cost_usd"], "v3": round(v3_cost, 4), "all": round(runs["cost_usd"] + v3_cost, 4)},
           "llm_calls": {"first turns": runs["llm_calls"], "v3": v3_calls, "all": runs["llm_calls"] + v3_calls},
           "failed_turns": len(runs["failed"])}
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
