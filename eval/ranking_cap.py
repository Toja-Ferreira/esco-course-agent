"""The fresh test of the top-12 cap (docs/ranking_cap_rule.md): the app's current order against v3's kept
skills first, then combined linker ranks, on 12 units never used before.

    python eval/ranking_cap.py draw --export ~/Pof/dpuc.jsonl   # the 12 pages, and the author's 6
    python eval/ranking_cap.py run                              # 36 first turns (DeepSeek, GPU)
    python eval/ranking_cap.py contrast                         # v3's verdicts on them (DeepSeek)
    python eval/ranking_cap.py sheets FOLDER                    # blind sheets: Claude's and the author's
    python eval/ranking_cap.py collect FOLDER                   # Claude's answers, all or nothing
    python eval/ranking_cap.py score                            # only when both label sets are complete
    python eval/ranking_cap.py chances                          # the rule's chances of passing, from old data
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "eval"), str(ROOT / "src")]
import page_length as pl  # noqa: E402
import ranking as rk  # noqa: E402
import subject_area as sa  # noqa: E402
import subject_area_run as sr  # noqa: E402

SEED = 20261212
N_UNITS, N_AUTHOR, TOP = 12, 6, 12
V3 = "d9dc92ef8f41"           # sha256 of contrast.PROMPT, first 12 characters
BASE = ROOT / "results" / "2026-12-10_ranking_test"
PAGES, RUNS, CONTRAST, SHEET, CLAUDE, AUTHOR, OUT = (BASE.with_name(f"{BASE.name}_{x}") for x in (
    "pages.json", "runs.json", "contrast.json", "unlabelled.csv", "labels_claude.csv", "labels_author.csv", "scores.json"))
GAIN, BELOW, LENIENT, FILLED = 0.06, 0.25, 0.02, 0.80          # the pass marks


def new(path: Path) -> Path:
    if path.exists():
        sys.exit(f"{path} exists")
    return path


# --- the units --------------------------------------------------------------------------------

def pick(pool: dict, used: set[str], n: int = N_UNITS) -> tuple[list[str], list[str]]:
    """pool: code -> its sentences; used: the sentences of every unit used before. The first n of a
    seeded shuffle, skipping a unit if half or more of its sentences are in a used or drawn one."""
    order, drawn, skipped, known = sorted(pool), [], [], set(used)
    random.Random(f"{SEED}:units").shuffle(order)
    for code in order:
        if len(drawn) == n:
            break
        if sum(s in known for s in pool[code]) >= len(pool[code]) / 2:
            skipped.append(code)
            continue
        drawn.append(code)
        known |= set(pool[code])
    return drawn, skipped


def draw(export: Path) -> None:
    new(PAGES)
    earlier = {p["course"] for p in json.loads(sa.PAGES.read_text(encoding="utf-8"))["pages"]}
    checked = {r["cod_uc"] for r in sr.read(sa.SHEET)}
    every = sa.texts(export)
    out = pl.USED | sa.DROPPED | earlier | checked
    pool = {k: u for k, u in every.items() if u["group"] == "unused" and k not in out}
    sentences = lambda u: [s["text"].casefold() for s in pl.real(u["sections"])]  # noqa: E731
    used = {s for u in pl.units(export, set()) if u["cod_uc"] in out for s in sentences(u)}
    used |= {s for p in sr.all_pages().values() for s in sentences(p)}
    drawn, skipped = pick({k: sentences(u) for k, u in pool.items()}, used)
    author = random.Random(f"{SEED}:author").sample(sorted(drawn), N_AUTHOR)
    pages = []
    for i, k in enumerate(drawn):
        title, sections = every[k]["name"].title(), every[k]["sections"]
        assert pl.intake(title, sections) == sections, k              # the app uses exactly this text
        pages.append({"arm": "F", "course": k, "title": title, "language": "pt" if i % 2 == 0 else "en",
                      "author_labels": k in author, "real_sentences": len(pl.real(sections)), "sections": sections})
        print(k, title, pages[-1]["real_sentences"], "author" if k in author else "")
    PAGES.write_text(json.dumps({"seed": SEED, "pool": len(pool), "skipped_for_shared_text": skipped, "pages": pages},
                                indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def pages() -> dict:
    return {f"F/{p['course']}": p for p in json.loads(PAGES.read_text(encoding="utf-8"))["pages"]}


# --- runs -------------------------------------------------------------------------------------

def run() -> None:
    """page_length.run on the 12 units, with every search's ranked hits saved per turn."""
    import heldout_replay
    from esco_agent import assistant
    os.environ["CONTRAST_STEP"] = "0"             # the study system; load_dotenv doesn't override it
    gather, seen = assistant.gather_candidates, []

    async def keep(link, *args, **kw):
        hits = []

        async def spy(text, k):
            found = await link(text, k)
            hits.append([s["id"] for s in found])
            return found
        seen.append((await gather(spy, *args, **kw), hits))
        return seen[-1][0]

    def first_turn(*args):
        seen.clear()
        turn = heldout_replay.first_turn(*args)
        found, hits = seen[-1] if seen else (None, [])
        if len(hits) != len(turn["queries"]) + 1:
            sys.exit(f"STOPPED: {len(hits)} searches saved for {turn['course']}, not {len(turn['queries']) + 1}")
        return {**sr.checked(turn, found), "hits": hits}
    assistant.gather_candidates = keep
    try:
        pl.run(PAGES, RUNS, "F", first_turn)
    finally:
        assistant.gather_candidates = gather


def turns() -> list[dict]:
    return json.loads(RUNS.read_text(encoding="utf-8"))["runs"]


def contrast_run() -> None:
    import contrast_step
    from esco_agent import contrast
    if hashlib.sha256(contrast.PROMPT.encode()).hexdigest()[:12] != V3:
        sys.exit("STOPPED: src/esco_agent/contrast.py doesn't hold the frozen v3 prompt")
    contrast_step.run(CONTRAST, contrast_step.typed(turns()), pages())


# --- labels -----------------------------------------------------------------------------------

def sheets(folder: Path) -> None:
    """One sheet of every distinct suggestion, a page file per Claude subagent, and the author's 6 units."""
    new(AUTHOR)
    pl.write_sheets(turns(), pages(), SHEET, folder, SEED)
    from contrast_step import typed
    kind, units = {s["id"]: s["type"] for t in typed(turns()) for s in t["suggested"]}, pages()
    mine = [{**r, "esco_type": kind[r["skill_id"]]} for r in sr.read(SHEET) if units[r["course"]]["author_labels"]]
    with open(AUTHOR, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(mine[0]))
        w.writeheader()
        w.writerows(mine)
    print(f"{AUTHOR.name}: {len(mine)} rows; python3 eval/label_skills.py")


def labels(path: Path) -> dict:
    got = {(r["course"], r["skill_id"]): r["verdict"].strip().lower() for r in sr.read(path)}
    if unfinished := sum(v not in rk.VERDICTS for v in got.values()):
        sys.exit(f"{path.name}: {unfinished} rows without a verdict; nothing is scored before both label sets are complete")
    return got


# --- scores -----------------------------------------------------------------------------------

def lists(turn: dict, dropped: set[str]) -> dict:
    """The two orders of the same suggestions. The run saved them in the app's order."""
    shown = [s["id"] for s in turn["suggested"]]
    return {"current": shown, "v3_ranks": rk.v3_then_ranks(shown, dropped, turn["hits"])}


def filled(orders: list[list]) -> float:
    """The right skills in the top 12s, of the most they could hold. orders: each run's verdicts, ranked."""
    return sum(v[:TOP].count("right") for v in orders) / sum(min(TOP, v.count("right")) for v in orders)


def measure(per: dict) -> dict:
    """per: course -> order -> rk.tally, its runs summed."""
    rows = {o: np.array([c[o] for c in per.values()], float) for o in ("current", "v3_ranks")}
    both = np.concatenate([rows["v3_ranks"], rows["current"]], axis=1)
    gain = lambda z: z[..., 0] / z[..., 2] - z[..., 5] / z[..., 7]  # noqa: E731
    new_, old = both.sum(0)[:5], both.sum(0)[5:]
    return {"gain": float(gain(both.sum(0))), "gain_ci95": rk.interval(both, gain),
            "below": float(1 - new_[0] / new_[3]), "lenient_change": float(new_[:2].sum() / new_[2] - old[:2].sum() / old[2]),
            "v3_ranks": rk.cell(new_), "current": rk.cell(old),
            "by_course": {k: {o: rk.cell(v[o]) for o in v} for k, v in per.items()}}


def verdict(claude: dict, author: dict) -> dict:
    """The pass marks of docs/ranking_cap_rule.md, on unrounded values."""
    marks = {"claude: strict gain": claude["gain"] >= GAIN, "claude: interval excludes 0": claude["gain_ci95"][0] > 0,
             "claude: right skills below the cut": claude["below"] <= BELOW, "claude: lenient": claude["lenient_change"] >= -LENIENT,
             "author: strict gain": author["gain"] > 0, "author: top 12 filled": author["filled"]["v3_ranks"] >= FILLED,
             "author: lenient": author["lenient_change"] >= -LENIENT}
    ok = all(marks.values())
    return {"marks": marks, "passed": ok, "review": f"top {TOP} by v3, then combined ranks" if ok else "no cap: a random sample of 15"}


def score() -> None:
    new(OUT)
    gone = {(t["course"], t["run"]): set(t["dropped"]) for t in json.loads(CONTRAST.read_text(encoding="utf-8"))["turns"]}
    res, both = {}, {"claude": labels(CLAUDE), "author": labels(AUTHOR)}
    for who, label in both.items():
        per, orders = {}, {"current": [], "v3_ranks": []}
        courses = {c for c, _ in label}
        for t in turns():
            if t["course"] in courses:
                mine = per.setdefault(t["course"], {"current": 0, "v3_ranks": 0})
                for o, ids in lists(t, gone[t["course"], t["run"]]).items():
                    orders[o].append([label[t["course"], i] for i in ids])
                    mine[o] = mine[o] + rk.tally(orders[o][-1], TOP)
        res[who] = {**measure(per), "filled": {o: filled(v) for o, v in orders.items()}}
    pairs = Counter((both["claude"][k], v) for k, v in both["author"].items())
    res["agreement"] = {"same": round(sum(n for (a, b), n in pairs.items() if a == b) / pairs.total(), 3),
                        "claude / author": {f"{a} / {b}": n for (a, b), n in sorted(pairs.items())}}
    OUT.write_text(json.dumps({**verdict(res["claude"], res["author"]), **res}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(verdict(res["claude"], res["author"]), indent=1))


def chances(draws: int = 4000) -> None:
    """The marks on the 24 D and E units, 12 at a time, the first 6 with the author's labels simulated
    from how the author labelled the dev skills with the same Claude verdict."""
    import contrast_step
    import score_final as sf
    claude = {(r["course"], r["skill_id"]): r["verdict"] for r in sr.read(sr.LABELS_OUT)}
    author, seen = sf.read_labels(*sf.AUTHOR), Counter()
    for (c, i), v in claude.items():
        if c[0] == "A" and author.get((c[2:], i)):
            seen[v, author[c[2:], i]] += 1
    like = {v: np.array([seen[v, a] for a in rk.VERDICTS]) / sum(seen[v, a] for a in rk.VERDICTS) for v in rk.VERDICTS}
    print("dev skills, Claude / author:", {f"{a} / {b}": n for (a, b), n in sorted(seen.items())})
    hits = {(t["course"], t["run"]): [[i for i, _ in h] for h in t["hits"]] for t in json.loads(rk.SCORES.read_text(encoding="utf-8"))}
    v3 = json.loads((ROOT / "results/2026-12-10_contrast_dev_v3.json").read_text(encoding="utf-8"))["turns"]
    gone = {(t["course"], t["run"]): set(t["dropped"]) for t in v3}
    units: dict = {}
    for t in contrast_step.saved():
        if t["course"][0] in "DE":
            units.setdefault(t["course"], []).append(lists({**t, "hits": hits[t["course"], t["run"]]}, gone[t["course"], t["run"]]))
    rng, got = np.random.default_rng(5), {"claude": [], "author": []}

    def one(drawn, simulated):
        runs = {"current": [], "v3_ranks": []}
        for c in drawn:
            ids = {i for x in units[c] for i in x["current"]}
            label = {i: rk.VERDICTS[rng.choice(3, p=like[claude[c, i]])] if simulated else claude[c, i] for i in sorted(ids)}
            for x in units[c]:
                for o in runs:
                    runs[o].append([label[i] for i in x[o]])
        z = {o: sum(rk.tally(v, TOP) for v in x) for o, x in runs.items()}
        n, old = z["v3_ranks"], z["current"]
        over = sum(max(0, v.count("right") - TOP) for v in runs["current"])
        return n[0] / n[2] - old[0] / old[2], 1 - n[0] / n[3], (n[:2].sum() - old[:2].sum()) / n[2], filled(runs["v3_ranks"]), over / n[3]
    for _ in range(draws):
        drawn = rng.choice(list(units), N_UNITS, replace=False)
        got["claude"].append(one(drawn, False))
        got["author"].append(one(drawn[:N_AUTHOR], True))
    ok = {}
    for who, rows in got.items():
        gain, below, lenient, full, floor = np.array(rows).T
        ok[who] = (gain >= GAIN) & (below <= BELOW) & (lenient >= -LENIENT)
        ok[f"{who}, alternative"] = (gain > 0) & (full >= FILLED) & (lenient >= -LENIENT)
        print(who, {k: np.percentile(x, [5, 50, 95]).round(3).tolist() for k, x in (("gain", gain), ("below", below), ("filled", full))},
              {"gain": (gain >= GAIN).mean().round(3), "below": (below <= BELOW).mean().round(3), "proposed marks": ok[who].mean().round(3),
               "over 25% below even in a perfect order": (floor > BELOW).mean().round(3)})
    print("both, proposed:", (ok["claude"] & ok["author"]).mean().round(3), "| Claude proposed, author alternative:",
          (ok["claude"] & ok["author, alternative"]).mean().round(3))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("draw", "run", "contrast", "sheets", "collect", "score", "chances"))
    ap.add_argument("folder", nargs="?", type=Path)
    ap.add_argument("--export", type=Path, default=Path.home() / "Pof/dpuc.jsonl")
    a = ap.parse_args()
    if a.step in ("sheets", "collect") and not a.folder:
        ap.error("needs FOLDER")
    {"draw": lambda: draw(a.export), "run": run, "contrast": contrast_run, "sheets": lambda: sheets(a.folder), "score": score, "chances": chances,
     "collect": lambda: pl.collect(a.folder, SHEET, new(CLAUDE), "Claude Opus (blind subagent, ranking test)")}[a.step]()
