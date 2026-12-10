"""How many first-turn suggestions to show, and in what order (docs/findings.md, 10 Dec 2026): the 126
saved turns of the subject-area test, ranked with signals a live run has and scored with that test's
labels. No LLM call.

    python eval/ranking.py rescore                            # the saved phrases through the linker again (GPU, 1 hour)
    python eval/ranking.py score --export ~/Pof/dpuc.jsonl    # every table -> results/2026-12-10_ranking.json

These courses are development data, and v3's prompt was chosen with these labels.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "eval"), str(ROOT / "src")]
import contrast_step as cs  # noqa: E402
import page_length as pl  # noqa: E402
import subject_area_run as sr  # noqa: E402

RES = ROOT / "results"
SCORES = RES / "2026-12-10_ranking_linker_scores.json"
OUT = RES / "2026-12-10_ranking.json"
ARMS = {"all": "ACDEH", "D+E": "DE", "A": "A", "C": "C", "D": "D", "E": "E", "H": "H"}
NS = (5, 8, 10, 12, 15, 20)
TIES = 20                     # random tie-breaks averaged
SMOOTH = 10                   # combined ranks: the sum of 1 / (SMOOTH + rank) over the searches
VERDICTS = ("right", "borderline", "wrong")


# --- the recommended order, also used by the fresh test (eval/ranking_cap.py) -------------------

def combined_ranks(hits: list[list[str]]) -> dict[str, float]:
    """hits: the skill ids each search returned, best first (the whole text, then every phrase)."""
    out: dict[str, float] = defaultdict(float)
    for ids in hits:
        for rank, i in enumerate(ids, 1):
            out[i] += 1 / (SMOOTH + rank)
    return out


def v3_then_ranks(shown: list[str], dropped: set[str], hits: list[list[str]]) -> list[str]:
    """The skills v3 keeps, then the ones it would drop, each by combined ranks; ties in the shown order."""
    score = combined_ranks(hits)
    return sorted(shown, key=lambda i: (i in dropped, -score[i]))


# --- linker scores ----------------------------------------------------------------------------

def rescore() -> None:
    if SCORES.exists():
        sys.exit(f"{SCORES} exists")
    import judge_batch
    import replay_profiles
    from esco_agent import linker_use
    server, pages, log, out = replay_profiles.start_server(), sr.all_pages(), [], []
    link_text = server.link_text

    async def spy(**kw):
        r = await link_text(**kw)
        log.append([[s["id"], s["score"]] for s in r["skills"]])
        return r
    server.link_text = spy

    async def one(x):
        found, _, ran = await judge_batch.candidates(server, pages[x["course"]]["sections"], x["queries"])
        return found, ran, linker_use.summary({"profile": judge_batch.PROFILE}, linker_use.calls(), linker_use.turns())
    for x in sr.old_runs() + sr.new_runs()["runs"]:
        log.clear()
        found, ran, used = asyncio.run(one(x))
        if ran != judge_batch.PROFILE or used["degraded"]:
            sys.exit(f"STOPPED: the reranker did not run for all of {x['course']}, run {x['run']}: {used}")
        ids = {c["id"] for c in found}
        out.append({"course": x["course"], "run": x["run"], "saved_candidates": x["n_candidates"], "found_again": len(found),
                    "suggested_but_missing": sum(s["id"] not in ids for s in x["suggested"]), "hits": list(log)})
        print(x["course"], x["run"], x["n_candidates"], len(found), out[-1]["suggested_but_missing"], flush=True)
    SCORES.write_text("[\n" + ",\n".join(json.dumps(t, separators=(",", ":")) for t in out) + "\n]\n", encoding="utf-8")


# --- the turns with every signal --------------------------------------------------------------

def turns() -> list[tuple[str, list[dict]]]:
    """(course, its suggestions in the shown order, with signals and both label sets) per run."""
    import score_final as sf
    label = {(r["course"], r["skill_id"]): r["verdict"] for r in sr.read(sr.LABELS_OUT)}
    author = sf.read_labels(*sf.AUTHOR)
    linker = {(t["course"], t["run"]): t["hits"] for t in json.loads(SCORES.read_text(encoding="utf-8"))}
    gone = {v: {(t["course"], t["run"]): set(t["dropped"]) for t in json.loads(
        (RES / f"2026-12-10_contrast_dev_{v}.json").read_text(encoding="utf-8"))["turns"]}
        for v in ("v2", "v3", "v3_repeat1", "v3_repeat2")}
    out = []
    for x in cs.saved():
        k = c, _ = x["course"], x["run"]
        whole, *phrases = linker[k]
        ranks = combined_ranks([[i for i, _ in hits] for hits in linker[k]])
        skills = []
        for n, s in enumerate(x["suggested"]):
            i, found = s["id"], [(r, sc) for hits in phrases for r, (j, sc) in enumerate(hits, 1) if j == s["id"]]
            skills.append({
                "verdict": label[c, i], "author": author.get((c[2:], i)) if c[0] == "A" else None, "position": n,
                "transversal": s["reuse"] == "transversal", "knowledge": s["type"] == "knowledge",
                "cited": len({e["sentence"] for e in s["evidence"]}), "in_whole": any(j == i for j, _ in whole),
                "whole_score": next((sc for j, sc in whole if j == i), 0), "ranks": ranks[i], "phrases": len(found),
                "phrase_score": max((sc for _, sc in found), default=0), "best_rank": min((r for r, _ in found), default=99),
                **{v: i not in gone[v][k] for v in gone}})
        out.append((c, skills))
    return out


RANKINGS = {
    "current order": lambda s: (-s["position"],),
    "random": lambda s: (),
    "best phrase score": lambda s: (s["phrase_score"],),
    "best score of any search": lambda s: (max(s["phrase_score"], s["whole_score"]),),
    "whole-text score": lambda s: (s["whole_score"],),
    "best rank in a phrase": lambda s: (-s["best_rank"],),
    "whole-text hits first": lambda s: (s["in_whole"],),
    "found by more phrases": lambda s: (s["phrases"],),
    "more cited sentences": lambda s: (s["cited"],),
    "fewer cited sentences": lambda s: (-s["cited"],),
    "combined ranks": lambda s: (s["ranks"],),
    "whole-text hits, then score": lambda s: (s["in_whole"], s["phrase_score"]),
    "number of searches, then score": lambda s: (s["in_whole"] + s["phrases"], s["phrase_score"]),
    "v2": lambda s: (s["v2"],),
    "v3": lambda s: (s["v3"],),
    "v2, then score": lambda s: (s["v2"], s["phrase_score"]),
    "v3, then score": lambda s: (s["v3"], s["phrase_score"]),
    "v3, then cited sentences": lambda s: (s["v3"], s["cited"]),
    "v3, then current order": lambda s: (s["v3"], -s["position"]),
    "v3, then combined ranks": lambda s: (s["v3"], s["ranks"]),
    "v3 repeat 1, then combined ranks": lambda s: (s["v3_repeat1"], s["ranks"]),
    "v3 repeat 2, then combined ranks": lambda s: (s["v3_repeat2"], s["ranks"]),
}
BEST, NO_LLM, NOW = "v3, then combined ranks", "combined ranks", "current order"
GROUPS = {"specific": (lambda s: not s["transversal"], (5, 6, 7, 8, 9, 10, 12)),
          "transversal": (lambda s: s["transversal"], (2, 3, 4, 5)),
          "knowledge": (lambda s: s["knowledge"], (3, 5, 8)),
          "skill/competence": (lambda s: not s["knowledge"], (5, 8, 10))}


def ranked(data: list, name: str, letters: str = "ACDEH", ties: int = TIES):
    """Every turn of those arms in that order, once per tie-break."""
    rng = random.Random(1)
    for _ in range(ties):
        for c, skills in data:
            if c[0] in letters:
                yield c, sorted(skills, key=lambda s: (RANKINGS[name](s), rng.random()), reverse=True)


# --- tables -----------------------------------------------------------------------------------

def tally(v: list, n: int) -> np.ndarray:
    """right, borderline, labelled in the top n; right in all; 1 turn. None = no label."""
    top = v[:n]
    return np.array([top.count("right"), top.count("borderline"), sum(x is not None for x in top), v.count("right"), 1])


def cell(z: np.ndarray) -> dict:
    return {"strict": round(z[0] / z[2], 3), "lenient": round((z[0] + z[1]) / z[2], 3), "right_kept_per_run": round(z[0] / z[4], 2),
            "right_below_per_run": round((z[3] - z[0]) / z[4], 2), "right_below_share": round(1 - z[0] / z[3], 3) if z[3] else None}


def curve(data, name, letters, ns, keep=lambda s: True, label="verdict") -> dict:
    z = {n: np.zeros(5) for n in ns}
    for _, skills in ranked(data, name, letters):
        v = [s[label] for s in skills if keep(s)]
        for n in ns:
            z[n] += tally(v, n)
    return {n: cell(x) for n, x in z.items()}


def interval(rows: np.ndarray, stat) -> list[float]:
    """95%, over courses (rows), 2,000 draws."""
    draws = rows[np.random.default_rng(0).integers(0, len(rows), (2000, len(rows)))].sum(1)
    return [round(float(x), 3) for x in np.percentile(stat(draws), [2.5, 97.5])]


def gains(data, name, letters, n) -> dict:
    """That ranking against the current order at n."""
    per: dict = defaultdict(lambda: np.zeros(10))
    for at, which in ((0, name), (5, NOW)):
        for c, skills in ranked(data, which, letters):
            per[c][at:at + 5] += tally([s["verdict"] for s in skills], n)
    rows, strict = np.array(list(per.values())), lambda z: z[..., 0] / z[..., 2] - z[..., 5] / z[..., 7]
    return {"strict": round(float(strict(rows.sum(0))), 3), "ci95": interval(rows, strict)}


def caps(data, name, letters, first, n1, n2) -> dict:
    """n1 of one group + n2 of the rest, against one list cut at n1 + n2, and at the same number shown."""
    per: dict = defaultdict(lambda: np.zeros(6))
    for c, skills in ranked(data, name, letters, 10):
        a = [s for s in skills if first(s)][:n1] + [s for s in skills if not first(s)][:n2]
        right = lambda x: sum(s["verdict"] == "right" for s in x)  # noqa: E731
        per[c] += [right(a), right(skills[:n1 + n2]), right(skills[:len(a)]), right(skills), len(a), 1]
    rows = np.array(list(per.values()))
    z = rows.sum(0) / rows.sum(0)[5]
    diff = lambda z: (z[..., 0] - z[..., 2]) / z[..., 5]  # noqa: E731
    return {"shown": round(z[4], 1), "right_lost": {"groups": round(z[3] - z[0], 2), f"one cap of {n1 + n2}": round(z[3] - z[1], 2),
            "one list, same number shown": round(z[3] - z[2], 2)},
            "groups_minus_same_number": round(float(diff(rows.sum(0))), 2), "ci95": interval(rows, diff)}


def spread(x) -> dict:
    p = [round(float(v), 1) for v in np.percentile(x, [0, 25, 50, 75, 90, 100])]
    return {"n": len(x), **dict(zip(("min", "q1", "median", "q3", "p90", "max"), p)), "mean": round(float(np.mean(x)), 1)}


MARK = re.compile(r"^\s*(?:[-–—*•·▪●✓➢o]\s|(?:[A-Za-z]{0,3}\.?\s?\d{1,2}(?:\.\d+)?|[a-zA-Z]|[ivx]+)\s?[.):\-–]+\s*)")


def outcomes(sections: dict) -> list[str]:
    """The items of a page's outcomes: the app's sentences without bare labels and intro lines ("...able to:")."""
    from esco_agent.coverage import split_sentences
    text = "\n".join(sections[k] for k in ("Objectives", "Learning outcomes") if k in sections)
    return [s for s in dict.fromkeys(split_sentences(text)) if not pl.label(s) and not s.rstrip().endswith(":")]


def outcome_counts(export: Path) -> dict:
    """Latest year per code, English pages the app accepts; and the arms' pages."""
    pages = [u["sections"] for u in pl.units(export, set())]
    pages = [p for p in pages if "Learning outcomes" in p or "Objectives" in p]
    n = [len(outcomes(p)) for p in pages]
    marked = [sum(bool(MARK.match(x)) and len(x) > 8 for k, t in p.items() if k != "Contents" for x in t.split("\n")) for p in pages]
    lists = [abs(a - b) <= 1 for a, b in zip(n, marked) if b >= 3]
    return {"all units": spread(n), "share_with_at_most": {k: round(float(np.mean(np.array(n) <= k)), 3) for k in NS},
            "pages_with_a_marked_list": len(lists), "of_those_within_1_of_the_marked_items": round(float(np.mean(lists)), 3),
            **{f"arm {a}": spread([len(outcomes(p["sections"])) for k, p in sr.all_pages().items() if k[0] == a]) for a in "AHCDE"}}


def score(export: Path) -> None:
    data = turns()
    position: dict = defaultdict(Counter)
    for _, skills in ranked(data, BEST):
        for n, s in enumerate(skills, 1):
            position[next(f"{a}-{b}" for a, b in ((1, 5), (6, 8), (9, 10), (11, 12), (13, 15), (16, 20), (21, 99)) if a <= n <= b)][s["verdict"]] += 1
    res = {
        "labels": sr.LABELS_OUT.name, "turns": len(data),
        "linker_lists_of_another_length": sum(t["saved_candidates"] != t["found_again"] for t in json.loads(SCORES.read_text(encoding="utf-8"))),
        "outcomes_per_unit": outcome_counts(export),
        "suggestions_per_run": {a: {"shown": spread([len(s) for c, s in data if c[0] in ls]), **{
            v: spread([sum(x["verdict"] == v for x in s) for c, s in data if c[0] in ls]) for v in VERDICTS}} for a, ls in ARMS.items()},
        "rankings": {a: {name: curve(data, name, ls, NS) for name in RANKINGS} for a, ls in ARMS.items()},
        "strict_gain_over_current_order": {a: {name: {n: gains(data, name, ARMS[a], n) for n in (8, 10, 12)} for name in (
            "more cited sentences", NO_LLM, "v2, then score", "v3, then cited sentences", BEST)} for a in ("all", "D+E")},
        "strict_by_position": {k: {v: round(n[v] / n.total(), 3) for v in VERDICTS} for k, n in position.items()},
        "the_authors_labels_on_A": {name: curve(data, name, "A", NS, label="author") for name in RANKINGS},
        "groups": {a: {g: {"shown_per_run": spread([sum(map(f, s)) for c, s in data if c[0] in ls]),
                           "runs_with_none": sum(not any(map(f, s)) for c, s in data if c[0] in ls),
                           "all_shown": curve(data, NOW, ls, (99,), f)[99],
                           "top_n": {name: curve(data, name, ls, ns, f) for name in (NOW, NO_LLM, BEST)}}
                       for g, (f, ns) in GROUPS.items()} for a, ls in ARMS.items()},
        "groups_by_the_authors_labels_on_A": {g: curve(data, NOW, "A", (99,), f, "author")[99] for g, (f, _) in GROUPS.items()},
        "caps_specific_plus_transversal": {a: {name: {f"{x}+{y}": caps(data, name, ARMS[a], GROUPS["specific"][0], x, y)
                                                      for x, y in ((5, 2), (8, 2), (8, 3), (8, 4), (10, 2), (10, 3), (10, 5), (12, 3))}
                                               for name in (NOW, NO_LLM, BEST)} for a in ("all", "D+E")},
        "caps_knowledge_plus_skill_tried_after_seeing_the_labels": {a: {name: {
            f"{x}+{y}": caps(data, name, ARMS[a], GROUPS["knowledge"][0], x, y) for x, y in ((5, 5), (6, 4), (7, 3), (6, 6), (8, 4))}
            for name in (NO_LLM, BEST)} for a in ("all", "D+E")}}
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("rescore", "score"))
    ap.add_argument("--export", type=Path, default=Path.home() / "Pof/dpuc.jsonl")
    a = ap.parse_args()
    rescore() if a.step == "rescore" else score(a.export)
