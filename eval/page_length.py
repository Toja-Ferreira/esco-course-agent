"""Page-length test: the pages of its three arms (docs/page_length_rule.md).

  A  the 6 dev courses, full pages (courses/)
  B  the same 6 cut to a held-out length: sentences drawn at random, kept in page order,
     each section keeping its share
  C  6 unused units of POF's DPUC export, drawn at random

    python eval/page_length.py pages --export ~/Pof/dpuc.jsonl \\
        --out results/2026-12-10_page_length_pages.json

From the export it reads the course code, year, semester, name and the two English text
fields, nothing else.
"""

from __future__ import annotations

import argparse
import html
import json
import random
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
import audit  # noqa: E402
from esco_agent.coverage import _SPLIT, split_sentences  # noqa: E402
from esco_agent.suggest import numbered_sentences  # noqa: E402
from esco_agent.web.intake import looks_portuguese, step  # noqa: E402

SEED = 20261210
THIN = (4, 9, 11, 13, 16)      # the held-out pages' lengths, without Energia nos Edifícios (30)
LENGTHS = range(15, 31)        # arm C: the dev pages' lengths
N_NEW = 6
# dev, held-out, spare and pre-study units, with their recodings, same-name units and
# units sharing text with them (found on 10 Dec 2026; docs/page_length_rule.md)
USED = set("""
    17548 17560 18007 18022 18050 18102 18114 18146 40131 40308 40379 40383 40512 40820 41274
    41469 41680 41732 41977 41988 42026 42464 42552 43255 43343 44850 47409 47653 90240 90363
""".split())
# the dev subject areas, as in the held-out selection (SELECTION.md in the linker repo)
DEV_AREAS = re.compile(r"ELETR|ELECTR|MATEM|ESTATIST|CELULAR|MOLECULAR|PROGRAMA|TURIS|ECONOM|"
                       r"PLURIL|LINGUA|DIDATICA")


def clean(text: str) -> str:
    """Tags, entities and DPUC's "';" artefact out; blank lines and runs of spaces collapsed."""
    text = re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = text.replace("';", " ").replace("\xa0", " ").replace("\r", "\n")
    lines = (re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n"))
    return "\n".join(ln for ln in lines if ln)


def page(title: str, sections: dict) -> str:
    """As audit.page_of pastes it."""
    return "\n".join([title] + [f"{h}\n{t}" for h, t in sections.items()])


def intake(title: str, sections: dict) -> dict | None:
    """The sections the app keeps of the pasted page, or None if it refuses it."""
    return step("outcomes", page(title, sections), "en").get("sections")


def eligible(export: Path) -> list[dict]:
    """Arm C's pool: per code the latest row with both English fields and 300 characters."""
    latest: dict = {}
    with open(export, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            o, c = clean(r["objetivosEN"]), clean(r["conteudosEN"])
            when = (r["ano"], r["semestre"])
            if not (o and c and len(o) + len(c) >= 300):
                continue
            if r["cod_uc"] not in latest or when > latest[r["cod_uc"]]["when"]:
                latest[r["cod_uc"]] = {"cod_uc": r["cod_uc"], "when": when, "name": r["nome_uc"].strip(),
                                       "sections": {"Learning outcomes": o, "Contents": c}}
    pool, texts = [], set()
    for code in sorted(latest):
        u = latest[code]
        if code in USED or any(map(looks_portuguese, u["sections"].values())):
            continue
        kept = intake(u["name"].title(), u["sections"])
        if not kept:
            continue
        text = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", "".join(kept.values())).lower())
        if text in texts:
            continue                                        # an exact duplicate of a lower code
        texts.add(text)
        plain = "".join(ch for ch in unicodedata.normalize("NFD", u["name"].upper())
                        if not unicodedata.combining(ch))
        if not DEV_AREAS.search(plain) and len(numbered_sentences(kept)) in LENGTHS:
            pool.append({**u, "sections": kept})
    return pool


def label(sentence: str) -> bool:
    """A bare number or code ("C5.", "II.") that the app's splitter counts as a sentence."""
    return bool(re.fullmatch(r"[ivxIVX]+[.)]?", sentence) or not re.search(r"[^\W\d_]{3,}", sentence))


def real(sections: dict) -> list[dict]:
    """The page's sentences without bare labels. The held-out pages have no such labels."""
    return [s for s in numbered_sentences(sections) if not label(s["text"])]


def cut(sections: dict, n: int, rng: random.Random) -> dict:
    """n of the page's real sentences, in page order; each section keeps its share (largest
    remainder, at least one). A label goes with the sentence it numbers. Everything else
    about the text stays as it is."""
    sents = real(sections)
    if len(sents) <= n:
        return sections
    by = {name: [s["text"] for s in sents if s["section"] == name] for name in sections}
    by = {name: ss for name, ss in by.items() if ss}
    share = {name: n * len(ss) / len(sents) for name, ss in by.items()}
    take = {name: max(1, int(x)) for name, x in share.items()}
    for name in sorted(share, key=lambda k: take[k] - share[k])[:n - sum(take.values())]:
        take[name] += 1
    out = {}
    for name, ss in by.items():
        keep = {ss[i] for i in rng.sample(range(len(ss)), take[name])}
        parts = re.split(f"({_SPLIT.pattern})", sections[name])     # text, separator, text, ...
        text, marker = "", ""
        for part, sep in zip(parts[::2], parts[1::2] + [""]):
            one = split_sentences(part)
            if not one or label(one[0]):
                marker += part + sep
                continue
            if one[0] in keep:
                keep.remove(one[0])                         # a repeated sentence: the first only
                text += marker + part + sep
            marker = ""
        out[name] = text.strip()
    assert len(real(out)) == n, (n, out)
    return out


def arms(export: Path) -> dict:
    lang = {p["course"]: p["language"] for p in audit.plan()}
    pages = []

    def add(arm, course, title, language, sections, **more):
        kept = intake(title, sections)
        assert kept == sections, (arm, course)              # the app uses exactly this text
        pages.append({"arm": arm, "course": course, "title": title, "language": language,
                      "sentences": len(numbered_sentences(kept)), "real_sentences": len(real(kept)),
                      **more, "sections": sections})
    full = {c: json.loads((ROOT / "courses" / f"{c}.json").read_text(encoding="utf-8")) for c in audit.DEV}
    rng = random.Random(f"{SEED}:lengths")
    drawn = [*THIN, rng.choice(THIN)]                       # each thin length once, one of them twice
    rng.shuffle(drawn)
    for c in audit.DEV:
        add("A", c, audit.title(c), lang[c], full[c])
    for c, n in zip(audit.DEV, drawn):
        short = cut(full[c], n, random.Random(f"{SEED}:{c}"))
        add("B", c, audit.title(c), lang[c], short, drawn=n, uncut=short == full[c])
    pool = eligible(export)
    for i, u in enumerate(random.Random(f"{SEED}:new").sample(pool, N_NEW)):
        add("C", u["cod_uc"], u["name"].title(), "pt" if i % 2 == 0 else "en", u["sections"],
            year=u["when"][0], semester=u["when"][1])
    return {"seed": SEED, "pool": len(pool), "pages": pages}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["pages"])
    ap.add_argument("--export", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    out = arms(a.export)
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("pool", out["pool"])
    for p in out["pages"]:
        print({k: v for k, v in p.items() if k != "sections"})


if __name__ == "__main__":
    main()
