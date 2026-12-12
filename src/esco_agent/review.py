"""The study's review design (docs/study_analysis_plan.md, amendment of 11 Dec 2026). Off by default:
REVIEW_DESIGN=1 turns all of it on.

After the first turn the teacher answers one question per card before the conversation starts. The cards
are the 12 best suggestions by the order confirmed on fresh units (docs/ranking_cap_rule.md), 4 drawn at
random from ranks 13-20 and 1 from rank 21 on, shown together in the page's order.
"""

from __future__ import annotations

import os
import random
import secrets
from collections import defaultdict

TOP = 12
DRAWS = {"13-20": (12, 20, 4), "21+": (20, None, 1)}      # ranks: the slice of the order, and how many to draw
SMOOTH = 10                   # combined ranks: the sum of 1 / (SMOOTH + rank) over the searches
# answer -> whether the skill goes on the list, unless the teacher changes that
ANSWERS = {"yes_shown": True, "yes_not_shown": True, "partly": False, "no": False, "not_sure": False}


def enabled() -> bool:
    return (os.environ.get("REVIEW_DESIGN") or "").strip().lower() in ("1", "true", "yes", "on")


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


def v3_verdicts(contrasted: dict | None) -> dict[str, str]:
    """skill id -> "shown", "related" or "failed" (its group got no valid reply: it counts as kept)."""
    return {i: v for g in (contrasted or {}).get("groups", [])
            for i, v in zip(g["skills"], g["verdicts"] or ["failed"] * len(g["skills"]))}


def choose(shown: list[str], contrasted: dict | None, hits: list[list[str]], seed: str | None = None) -> dict:
    """shown: the suggestions' ids in the app's order. contrasted: contrast.contrast's result, or None if
    it failed (then the ranks alone). Returns the seed, what v3 did, and for every suggestion its rank,
    its probability of being a card, v3's verdict, and whether it is a card."""
    seed = seed or secrets.token_hex(8)
    verdict = v3_verdicts(contrasted)
    order = v3_then_ranks(shown, {i for i, v in verdict.items() if v == "related"}, hits)
    p, drawn, rng = dict.fromkeys(order[:TOP], 1.0), {}, random.Random(seed)
    for name, (start, end, k) in DRAWS.items():
        band = order[start:end]
        drawn[name] = rng.sample(band, min(k, len(band)))
        p.update({i: len(drawn[name]) / len(band) for i in band})
    cards = set(order[:TOP]).union(*drawn.values())
    other = "not judged" if contrasted is None else "no shared sentence"
    return {"seed": seed, "top": TOP, "drawn": {name: len(ids) for name, ids in drawn.items()},
            "v3": "failed" if contrasted is None else "partly failed" if "failed" in verdict.values() else "ok",
            "skills": {i: {"rank": n, "p": p[i], "v3": verdict.get(i, other), "card": i in cards}
                       for n, i in enumerate(order, 1)}}
