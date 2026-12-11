"""Why a less fitting skill is suggested when a closer candidate exists: the 352 such cases of
the 10 Dec subject-area test (docs/findings.md). Saved files only: no LLM call, no linker.

    python eval/closer_skill_diagnosis.py [--esco DIR]

DIR holds ESCO's English CSV files (broaderRelationsSkillPillar_en.csv; not in this repo, the
skill linker has them). Writes results/2026-12-10_closer_skill_diagnosis.json.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "eval"), str(ROOT / "src")]
import subject_area_run as sr  # noqa: E402

OUT = ROOT / "results/2026-12-10_closer_skill_diagnosis.json"
ESCO = ROOT.parent / "esco-skill-linker/data/raw/en"
ARMS, SEED = "ADECH", 20261211
EXAMPLES = dict(zip(ARMS, (3, 4, 4, 2, 2)))
SKILL = "http://data.europa.eu/esco/skill/"


# --- relations between two skills ---------------------------------------------

class Hierarchy:
    """ESCO's "broader" relations, between skills and from skills to their groups."""

    def __init__(self, rows):
        self.broader, self.skills = defaultdict(set), set()
        for r in rows:
            self.broader[r["conceptUri"]].add(r["broaderUri"])
            for kind, uri in ((r["conceptType"], r["conceptUri"]), (r["broaderType"], r["broaderUri"])):
                if kind == "KnowledgeSkillCompetence":
                    self.skills.add(uri)

    def above(self, uri: str) -> dict[str, int]:
        """Every broader skill (groups left out) -> steps up."""
        steps, level = {uri: 0}, [uri]
        while level:
            up = [(p, steps[u] + 1) for u in level for p in self.broader[u] if p in self.skills]
            level = []
            for p, n in up:
                if p not in steps:
                    steps[p] = n
                    level.append(p)
        return steps

    def relation(self, less: str, closer: str) -> str:
        for word, steps in (("broader", self.above(less).get(closer)), ("narrower", self.above(closer).get(less))):
            if steps:
                return f"closer is {word}, {steps} step{'s' * (steps > 1)}"
        shared = self.broader[less] & self.broader[closer]
        if shared & self.skills:
            return "siblings, same parent skill"
        return "siblings, same skill group only" if shared else "none of these"


def cited(a: set, b: set) -> str:
    """a: the less fitting skill's sentences, b: the closer one's."""
    if a == b:
        return "identical"
    if not a & b:
        return "different"
    return "inside the closer's" if a < b else "containing the closer's" if b < a else "partly overlapping"


# --- the cases ----------------------------------------------------------------

def load() -> tuple[dict, dict, dict, list]:
    """(course, run) -> candidate ids; -> suggested by id; (course, id) -> label row; the cases."""
    new = sr.new_runs()["runs"]
    cands = {(x["course"], x["run"]): [c["id"] for c in x["candidates"]]
             for x in json.loads(sr.REBUILT.read_text(encoding="utf-8")) + new}
    sug = {(x["course"], x["run"]): {s["id"]: s for s in x["suggested"]} for x in sr.old_runs() + new}
    rows = sr.read(sr.LABELS_OUT)
    ids = {c: {v["label"]: i for i, v in found.items()} for c, found in sr.candidates().items()}
    cases = []
    for r in rows:
        if r["closer"]:
            c, i, j = r["course"], r["skill_id"], ids[r["course"]][r["closer"]]
            runs = [k for k in (1, 2, 3) if i in sug[c, k]]
            both = [k for k in runs if j in sug[c, k]]
            cases.append({"course": c, "row": r, "less": i, "closer": j, "runs": runs, "both": both})
    return cands, sug, {(r["course"], r["skill_id"]): r for r in rows}, cases


def diagnose(esco: Path) -> dict:
    import numpy as np
    import pandas as pd
    from esco_agent.suggest import JUDGE_BATCH
    with (esco / "broaderRelationsSkillPillar_en.csv").open(encoding="utf-8-sig", newline="") as f:
        tree = Hierarchy(csv.DictReader(f))
    cands, sug, label, cases = load()
    pairs = [x for x in cases if x["both"] == x["runs"]]
    others = [x for x in cases if x["both"] != x["runs"]]

    # the linker's own vectors: rows in URI order; names in (URI, kind, name) order
    uris = sorted(pd.read_parquet(ROOT / "data/skills.parquet").conceptUri)
    row_of = {u[len(SKILL):]: n for n, u in enumerate(uris)}
    names = pd.read_parquet(ROOT / "data/labels.parquet")
    names = names[(names.language == "en") & names.conceptUri.isin(set(uris))].sort_values(
        ["conceptUri", "labelType", "label"])
    name_of = {u[len(SKILL):]: n for n, (u, t) in enumerate(zip(names.conceptUri, names.labelType)) if t == "preferred"}
    full = np.load(ROOT / "data/embeddinggemma_en_labels_desc_e4d6efad9018.npy", mmap_mode="r")
    name = np.load(ROOT / "data/embeddinggemma_en_names_ffda2e52f1f3.npy", mmap_mode="r")
    assert len(full) == len(uris) and len(name) == len(names)

    def cos(i, j):
        return float(full[row_of[i]] @ full[row_of[j]])

    def name_cos(i, j):
        return float(name[name_of[i]] @ name[name_of[j]])

    def sentences(c, runs, i):
        return {e["sentence"] for k in runs for e in sug[c, k][i]["evidence"]}

    def relation(x):
        return tree.relation(SKILL + x["less"], SKILL + x["closer"])

    def citing(x):
        return cited(*(sentences(x["course"], x["both"], x[k]) for k in ("less", "closer")))

    def fate(x):
        out = set()
        for k in x["runs"]:
            order = cands[x["course"], k]
            if x["closer"] in sug[x["course"], k]:
                continue
            if x["closer"] not in order:
                out.add("not found by the linker")
            else:
                a, b = (order.index(x[w]) // JUDGE_BATCH if x[w] in order else None for w in ("less", "closer"))
                out.add(f"judged missing, {'same' if a == b else 'other'} batch")
        return " + ".join(sorted(out))

    def note(x):
        t = f"{x['row']['note']} {x['row']['reason_note']}".lower()
        wide = re.search(r"\bbroad|\bwider|\bgeneric|\btoo general|\bgeneral skill|\bmore general", t)
        narrow = re.search(r"\bnarrow|\btoo specific|\bmore specific", t)
        return "both words" if wide and narrow else "too broad" if wide else "too narrow" if narrow else "neither word"

    def table(of, what):
        n = defaultdict(Counter)
        for x in of:
            n[what(x)][x["course"][0]] += 1
        return {k: {**{a: n[k][a] for a in ARMS}, "all": sum(n[k].values())} for k in sorted(n)}

    def spread(v):
        q = np.percentile(v, [25, 50, 75])
        return {"n": len(v), "median": round(float(q[1]), 3), "quartiles": [round(float(q[0]), 3), round(float(q[2]), 3)],
                "at least 0.80": sum(x >= .8 for x in v)}

    # every other pair of skills suggested together, for comparison
    named = {(x["course"], frozenset((x["less"], x["closer"]))) for x in cases}
    of_course = defaultdict(list)
    for c, i in label:
        of_course[c].append(i)
    rest = []
    for c, ids in of_course.items():
        for i, j in itertools.combinations(ids, 2):
            runs = [k for k in (1, 2, 3) if i in sug[c, k] and j in sug[c, k]]
            if runs and (c, frozenset((i, j))) not in named:
                rest.append({"course": c, "less": i, "closer": j, "both": runs})

    # simple rules: drop a skill if, in every run that suggested it, another suggested one fits the rule
    above = {i: tree.above(SKILL + i) for _, i in label}

    def same(c, k, i, j):
        return sentences(c, [k], i) == sentences(c, [k], j)

    def inside(c, k, i, j):
        return sentences(c, [k], i) <= sentences(c, [k], j)
    rules = {
        "another is narrower, within 2 steps": lambda c, k, i, j: above[j].get(SKILL + i, 9) <= 2,
        **{f"cosine to another at least {t:.2f}": (lambda c, k, i, j, t=t: cos(i, j) >= t) for t in (.8, .75, .7)},
        "another cites exactly the same sentences": same,
        "another cites all its sentences": inside,
        "another cites all its sentences, and cosine at least 0.80":
            lambda c, k, i, j: inside(c, k, i, j) and cos(i, j) >= .8}
    in_pairs = {(x["course"], x["less"]) for x in pairs}

    def apply(rule):
        hit = [(c, i) for c, i in label if all(any(rule(c, k, i, j) for j in sug[c, k] if j != i)
                                               for k in (1, 2, 3) if i in sug[c, k])]
        right = Counter(c[0] for c, i in hit if label[c, i]["verdict"] == "right")
        return {"dropped": len(hit), "of the pairs' less fitting skills": sum(h in in_pairs for h in hit),
                "right suggestions lost": {**{a: right[a] for a in ARMS}, "all": sum(right.values())}}

    rng, examples = random.Random(SEED), []
    for a, n in EXAMPLES.items():
        for x in rng.sample([x for x in pairs if x["course"][0] == a], n):
            c, text = x["course"], {}
            for k in x["both"]:
                text.update({e["sentence"]: e["text"] for w in ("less", "closer") for e in sug[c, k][x[w]]["evidence"]})
            examples.append({"course": c, **{w: {
                "skill": label[c, x[w]]["skill"], "verdict": label[c, x[w]]["verdict"],
                "sentences": sorted(sentences(c, x["both"], x[w]))} for w in ("less", "closer")},
                "relation": relation(x), "cosine": round(cos(x["less"], x["closer"]), 2),
                "note": x["row"]["reason_note"], "text": {str(n): text[n] for n in sorted(text)}})
    by_arm = {a: [x for x in pairs if x["course"][0] == a] for a in ARMS}
    return {
        "source": "docs/subject_area_rule.md; labels " + sr.LABELS_OUT.name,
        "cases": len(cases), "suggestions": len(label),
        "not_suggested_together_in_every_run": {
            "n": len(others), "why": table(others, fate),
            "suggested together in another run": sum(bool(x["both"]) for x in others),
            "limit": "every candidate goes to the judge; the runs don't tell 'missing' from an invalid reply; "
                     "for A, C and H the batches come from the rebuilt lists"},
        "pairs_suggested_together": {
            "n": len(pairs), "hierarchy": table(pairs, relation), "cited_sentences": table(pairs, citing),
            "labels, less fitting to closer": table(
                pairs, lambda x: f"{x['row']['verdict']} to {label[x['course'], x['closer']]['verdict']}"),
            "labeller's notes on the less fitting skill (keywords, rough)": table(pairs, note),
            "cosine, name and definition": {**{a: spread([cos(x["less"], x["closer"]) for x in v]) for a, v in by_arm.items()},
                                            "all": spread([cos(x["less"], x["closer"]) for x in pairs])},
            "cosine, name only": {**{a: spread([name_cos(x["less"], x["closer"]) for x in v]) for a, v in by_arm.items()},
                                  "all": spread([name_cos(x["less"], x["closer"]) for x in pairs])}},
        "other_pairs_suggested_together": {
            "n": len(rest), "cited_sentences": dict(Counter(map(citing, rest))),
            "cosine, name and definition": spread([cos(x["less"], x["closer"]) for x in rest]),
            "cosine, name only": spread([name_cos(x["less"], x["closer"]) for x in rest])},
        "simple_rules": {n: apply(r) for n, r in rules.items()},
        "examples": examples}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--esco", type=Path, default=ESCO)
    res = diagnose(ap.parse_args().esco)
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "examples"}, indent=1, ensure_ascii=False))
