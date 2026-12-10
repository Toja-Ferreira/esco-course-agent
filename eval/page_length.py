"""Page-length test: the pages of its three arms (docs/page_length_rule.md).

  A  the 6 dev courses, full pages (courses/)
  B  the same 6 cut to a held-out length: sentences drawn at random, kept in page order,
     each section keeping its share
  C  6 unused units of POF's DPUC export, drawn at random

    python eval/page_length.py pages --export ~/Pof/dpuc.jsonl \\
        --out results/2026-12-10_page_length_pages.json
    python eval/page_length.py run        # the 54 first turns
    python eval/page_length.py sheets --dir DIR    # one blind file per page text
    python eval/page_length.py score --dir DIR     # their answers -> labels file and scores
    python eval/page_length.py score               # the scores again, from the labels file

From the export it reads the course code, year, semester, name and the two English text
fields, nothing else.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import random
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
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
RUNS = 3
DATE = "2026-12-10"
PAGES = ROOT / "results" / f"{DATE}_page_length_pages.json"
RUNS_OUT = ROOT / "results" / f"{DATE}_page_length_runs.json"
SHEET = ROOT / "results" / f"{DATE}_page_length_unlabelled.csv"
LABELS_OUT = ROOT / "results" / f"{DATE}_page_length_labels_claude.csv"
OUT = ROOT / "results" / f"{DATE}_page_length_test.json"
DROP, WRONG = 0.135, 2.0       # rule 1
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


def units(export: Path, used: set) -> list[dict]:
    """Per code not in used, the latest row with both English fields and 300 characters that
    the app accepts; not in Portuguese, exact duplicate texts once."""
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
        if code in used or any(map(looks_portuguese, u["sections"].values())):
            continue
        kept = intake(u["name"].title(), u["sections"])
        if not kept:
            continue
        text = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", "".join(kept.values())).lower())
        if text in texts:
            continue                                        # an exact duplicate of a lower code
        texts.add(text)
        pool.append({**u, "sections": kept})
    return pool


def eligible(export: Path) -> list[dict]:
    """Arm C's pool: unused units outside the dev areas (by name), of the dev pages' lengths."""
    def plain(name):
        return "".join(ch for ch in unicodedata.normalize("NFD", name.upper()) if not unicodedata.combining(ch))
    return [u for u in units(export, USED)
            if not DEV_AREAS.search(plain(u["name"])) and len(numbered_sentences(u["sections"])) in LENGTHS]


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


def cost_usd(usage: dict, at: datetime) -> float:
    from esco_agent.tracing import cost_details
    cached = usage["cached_input_tokens"]
    return cost_details({"input": usage["input_tokens"] - cached, "input_cached_tokens": cached,
                         "output": usage["output_tokens"]}, at)["total"]


def run(pages_file: Path = PAGES, out: Path = RUNS_OUT, arm_names: str = "ABC", first_turn=None) -> None:
    """3 first turns per page through the app, the arms taking turns. Stops on any fallback.
    first_turn: instead of heldout_replay's, to save more of a turn."""
    if out.exists():
        sys.exit(f"{out} exists")
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    os.environ.pop("ESCO_AUTH", None)
    os.environ.pop("LANGFUSE_TRACING", None)
    os.environ["LINKER_PROFILE"] = PROFILE = "course_lines_rerank"
    import heldout_replay
    from fastapi.testclient import TestClient

    from esco_agent.web.app import Sessions, app_version, create_app
    first_turn = first_turn or heldout_replay.first_turn
    pages = {f"{p['arm']}/{p['course']}": p for p in json.loads(pages_file.read_text(encoding="utf-8"))["pages"]}
    audit.page_of = lambda k: page(pages[k]["title"], pages[k]["sections"])     # what first_turn pastes
    audit.title = lambda k: pages[k]["title"]
    by_arm = [[k for k in pages if k.startswith(a)] for a in arm_names]
    order = [k for trio in zip(*by_arm) for k in trio]
    sessions = Sessions(results_dir=tempfile.mkdtemp(prefix="page_length_"))
    runs, failed = [], []

    def save():
        out.write_text(json.dumps(
            {"app_version": app_version(), "pages": pages_file.name, "llm_calls": sum(
                x["usage"]["calls"] for x in runs + failed if x.get("usage")),
             "cost_usd": round(sum(x["cost_usd"] for x in runs + failed if x.get("usage")), 4),
             "failed": failed, "runs": runs}, indent=1, ensure_ascii=False), encoding="utf-8")

    def turn(r, k) -> dict:
        at = datetime.now(timezone.utc)
        x = {"run": r, "course": k, "at": at.isoformat(timespec="seconds")}
        try:
            x.update(first_turn(c, sessions, k, pages[k]["language"]))
        except Exception as exc:
            x["error"] = f"{type(exc).__name__}: {exc}"
        saved = json.loads(Path(list(sessions.sessions.values())[-1]["path"]).read_text(encoding="utf-8"))
        lk = saved["linker"]
        x.update(model=saved["model"], usage=saved["usage"], llm_timeouts=saved["llm_timeouts"]["count"],
                 cost_usd=cost_usd(saved["usage"], at),
                 linker={n: lk.get(n) for n in ("profile", "degraded", "fallback_reason",
                                                "calls", "calls_with_fallback", "rerank")})
        x["failed"] = bool(x.get("error") or x["status"] != 200 or x["llm_timeouts"])
        return x

    with TestClient(create_app(sessions)) as c:
        for r in range(1, RUNS + 1):
            for k in order:
                for attempt in (1, 2):
                    x = turn(r, k)
                    lk = x["linker"]
                    fell_back = lk["degraded"] or lk["profile"] != PROFILE or not lk["rerank"]["ok"]
                    (failed if x["failed"] or fell_back else runs).append(x)
                    save()
                    if fell_back:
                        sys.exit(f"STOPPED: the reranker did not run for all of {k}, run {r}: {lk}")
                    if not x["failed"]:
                        break
                    print(f"run {r} {k}: FAILED ({x.get('error') or x['status']}, "
                          f"{x['llm_timeouts']} timeouts)", flush=True)
                else:
                    sys.exit(f"STOPPED: {k}, run {r} failed twice")
                sent = list(x["sections"])
                assert sent == list(pages[k]["sections"]), (k, sent)
                print(f"run {r} {k[:40]}: {len(x['suggested'])} of {x['n_candidates']} ({x['seconds']} s, "
                      f"{x['usage']['calls']} calls, ${x['cost_usd']:.4f})", flush=True)


def load() -> tuple[dict, dict, dict]:
    """(pages by "arm/course", "arm/course" -> the page its labels come from, the runs file).
    The uncut page is the same in A and B: one set of labels."""
    pages = {f"{p['arm']}/{p['course']}": p for p in json.loads(PAGES.read_text(encoding="utf-8"))["pages"]}
    same = {k: f"A/{p['course']}" if p.get("uncut") else k for k, p in pages.items()}
    return pages, same, json.loads(RUNS_OUT.read_text(encoding="utf-8"))


def sheets(folder: Path) -> None:
    pages, same, data = load()
    write_sheets([{**r, "course": same[r["course"]]} for r in data["runs"]], pages, SHEET, folder, SEED)


def write_sheets(runs: list[dict], pages: dict, sheet: Path, folder: Path, seed: int) -> None:
    """The blind sheet with its key, and one neutral file per page text for its subagent."""
    import heldout_replay
    import pandas as pd
    if sheet.exists():
        sys.exit(f"{sheet} exists")
    heldout_replay.LABELS = ()                  # every suggestion gets a new label
    print(heldout_replay.write_sheet(runs, sheet, seed))
    kind = pd.read_parquet(ROOT / "data" / "skills.parquet", columns=["conceptUri", "skillType"])
    kind = {u.rsplit("/", 1)[-1]: t for u, t in zip(kind["conceptUri"], kind["skillType"])}
    rows = list(csv.DictReader(open(sheet, newline="", encoding="utf-8-sig")))
    texts = sorted({r["course"] for r in rows})
    random.Random(f"{seed}:sheets").shuffle(texts)
    folder.mkdir(parents=True)
    for i, k in enumerate(texts, 1):
        items = [f"## {r['row']}. {r['skill']}\n- ESCO type: {kind[r['skill_id'].rsplit('/', 1)[-1]]}; reuse level: "
                 f"{r['reuse_level']}\n- Definition: {r['esco_definition']}\n- Cited sentences: {r['evidence']}\n"
                 for r in rows if r["course"] == k]
        (folder / f"page_{i:02d}.md").write_text(
            "# Course page\n\n" + page(pages[k]["title"], pages[k]["sections"]) + "\n\n# Suggested skills\n\n"
            + "\n".join(items), encoding="utf-8")
        print(f"page_{i:02d}: {len(items)} rows")
    (folder.parent / f"{folder.name}.key.json").write_text(json.dumps(texts), encoding="utf-8")


def collect(folder: Path, sheet: Path = SHEET, labels_out: Path = LABELS_OUT,
            labeller: str = "Claude Opus (blind subagent, 10 Dec 2026)") -> None:
    """The subagents' answers (row,verdict,note per page) joined to the sheet, all or nothing."""
    from score_profiles import VERDICTS
    texts = json.loads((folder.parent / f"{folder.name}.key.json").read_text(encoding="utf-8"))
    got = {}
    for i, k in enumerate(texts, 1):
        for a in csv.DictReader(open(folder / f"page_{i:02d}.answers.csv", newline="", encoding="utf-8-sig")):
            key = (k, a["row"].strip())
            assert key not in got and a["verdict"].strip() in VERDICTS, (i, a)
            got[key] = a
    rows = list(csv.DictReader(open(sheet, newline="", encoding="utf-8-sig")))
    assert {(r["course"], r["row"]) for r in rows} == set(got), "a row without a label, or a label without a row"
    for r in rows:
        a = got[r["course"], r["row"]]
        r.update(verdict=a["verdict"].strip(), note=(a["note"] or "").strip(),
                 labeller=labeller)
    with open(labels_out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def verdict(drop: float, more_wrong: float) -> str:
    """Rule 1 of docs/page_length_rule.md."""
    if drop < DROP:
        return "not shown that thin pages cause the drop"
    if more_wrong > WRONG:
        return "not the held-out pattern: precision falls through wrong suggestions"
    return "thin pages cause the drop (at least half the gap)"


def score(folder: Path | None) -> None:
    import numpy as np
    import score_final as sf
    from score_profiles import VERDICTS, counts, precision, read_labels
    if folder:
        collect(folder)
    pages, same, data = load()
    labels = read_labels(LABELS_OUT)
    labels = {(k, i): v for k, src in same.items() for (c, i), v in labels.items() if c == src}

    def runs_of(arm, only=None):
        return [[{"course": x["course"], "suggested": x["suggested"]} for x in data["runs"]
                 if x["run"] == r and x["course"][0] == arm and (only is None or x["course"][2:] in only)]
                for r in range(1, RUNS + 1)]

    def cell(arm, only=None):
        out = sf.score(runs_of(arm, only), labels)
        assert out["unlabelled"] == 0 and len(out["per_run"]) == RUNS
        for c, n in counts(runs_of(arm, only), labels).items():
            out["by_course"][c].update({f"{v}_per_run": round(sum(x[v] for x in n) / RUNS, 2) for v in VERDICTS})
            out["by_course"][c].update({k: pages[c].get(k) for k in (
                "title", "sentences", "real_sentences", "drawn", "uncut") if k in pages[c]})
        return out

    def compare(only):
        a, b = (counts(runs_of(x, only), labels) for x in "AB")
        strict = lambda cs: precision(a, [f"A/{c}" for c in cs])[0] - precision(b, [f"B/{c}" for c in cs])[0]
        rng = np.random.default_rng(0)
        draws = [strict(list(rng.choice(only, len(only)))) for _ in range(2000)]
        wrong = lambda per: sum(n["wrong"] for ns in per.values() for n in ns) / RUNS
        ci = [round(float(np.percentile(draws, q)), 3) for q in (2.5, 97.5)]
        drop, more = strict(only), wrong(b) - wrong(a)
        return {"strict_drop": round(drop, 4), "strict_drop_ci95": ci, "wrong_per_run_change": round(more, 2),
                "verdict": verdict(drop, more), "uncertain": ci[0] <= 0 <= ci[1]}
    cut_courses = [c for c in audit.DEV if not pages[f"B/{c}"]["uncut"]]
    old = read_labels(*sf.CLAUDE_DEV)
    both = [(labels[f"A/{c}", i], v) for (c, i), v in old.items() if (f"A/{c}", i) in labels]
    earlier = json.loads((ROOT / "results" / "2026-12-03_final_scores.json").read_text(encoding="utf-8"))
    out = {"rule": "docs/page_length_rule.md", "app_version": data["app_version"],
           "labels": LABELS_OUT.name, "runs_file": RUNS_OUT.name,
           "llm_calls": data["llm_calls"], "cost_usd": data["cost_usd"],
           "failed_turns": [{k: x.get(k) for k in ("run", "course", "error", "status", "llm_timeouts")}
                            for x in data["failed"]],
           "rule_1": compare(audit.DEV), "rule_1_five_cut_courses_not_deciding": compare(cut_courses),
           "arms": {a: cell(a) for a in "ABC"},
           "five_cut_courses_not_deciding": {a: cell(a, cut_courses) for a in "AB"},
           "earlier": {k: {m: earlier[k][m] for m in (
               "right_per_run", "borderline_per_run", "wrong_per_run", "precision_strict", "precision_strict_ci95",
               "precision_lenient", "precision_lenient_ci95")} for k in ("dev_claude", "held_out")},
           "labeller_check_arm_A_vs_3_dec": {
               "skills": len(both), "agreement": round(sum(x == y for x, y in both) / len(both), 3),
               "right_vs_not": round(sum((x == "right") == (y == "right") for x, y in both) / len(both), 3),
               "now_vs_3_dec": {f"{x} / {y}": both.count((x, y)) for x in VERDICTS for y in VERDICTS}}}
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=1, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["pages", "run", "sheets", "score"])
    ap.add_argument("--export", type=Path)
    ap.add_argument("--out", type=Path, default=PAGES)
    ap.add_argument("--dir", type=Path, help="the blind files, outside the repo")
    a = ap.parse_args()
    if a.command != "pages":
        return {"run": run, "sheets": lambda: sheets(a.dir), "score": lambda: score(a.dir)}[a.command]()
    out = arms(a.export)
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("pool", out["pool"])
    for p in out["pages"]:
        print({k: v for k, v in p.items() if k != "sections"})


if __name__ == "__main__":
    main()
