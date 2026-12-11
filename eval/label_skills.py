"""Label the suggested skills of the ranking test in the terminal (docs/ranking_cap_rule.md).

    python3 eval/label_skills.py              # start, or go on at the first unanswered row
    python3 eval/label_skills.py --dry-run    # print one screen, change nothing

Every answer is saved at once. No rank, v3 verdict or Claude label is in the sheet.
"""

from __future__ import annotations

import argparse
import json
import pydoc
import re
import shutil
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
import label_area_check as la  # noqa: E402  (its keys and its safe save)

SHEET = ROOT / "results" / "2026-12-10_ranking_test_labels_author.csv"
PAGES = ROOT / "results" / "2026-12-10_ranking_test_pages.json"
RULE = ROOT / "results" / "2026-12-03_heldout_labels_claude.prompt.md"
VERDICTS = {"r": "right", "b": "borderline", "w": "wrong"}
UNSURE = "not_sure"          # a mark beside the verdict, so a result can be given with and without these
KEYS = "r right   b borderline   w wrong   |   u not sure (then your best guess)\nt page text   h rule   n note   s skip   z back   q save and quit"


def read(path: Path) -> list[dict]:
    import csv
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows or not {"course", "skill", "esco_definition", "evidence", "verdict", "note", "esco_type"} <= set(rows[0]):
        sys.exit(f"{path} doesn't have the expected columns (saved by Excel with another separator?)")
    for row in rows:
        row.setdefault(UNSURE, "")                    # the 10 Dec sheet has no such column
    return rows


def next_open(rows: list[dict], start: int = 0) -> int:
    return next((i for i in range(start, len(rows)) if not rows[i]["verdict"]), len(rows))


def wrap(text: str) -> str:
    clean = re.sub(r"[^\n\x20-\x7e\xa0-\U0010ffff]", " ", text)                    # no control characters
    width = min(shutil.get_terminal_size().columns, 100)
    return "\n".join(textwrap.fill(line, width, subsequent_indent="  ") for line in clean.split("\n"))


def page_text(page: dict) -> str:
    return wrap(page["title"] + "\n\n" + "\n\n".join(f"{k.upper()}\n{v}" for k, v in page["sections"].items()))


def screen(rows: list[dict], i: int, pages: dict) -> str:
    row = rows[i]
    units = list(dict.fromkeys(r["course"] for r in rows))
    out = [f"Skill {i + 1} of {len(rows)}, {sum(bool(r['verdict']) for r in rows)} answered. "
           f"Unit {units.index(row['course']) + 1} of {len(units)}: {pages[row['course']]['title']}", "",
           wrap(f"SKILL: {row['skill']}   ({row['esco_type']})"), wrap(f"ESCO definition: {row['esco_definition'] or '(none)'}"), "",
           "Cited sentences:", *(wrap(f"- {e}") for e in row["evidence"].split(" | "))]
    if row[UNSURE]:
        out += ["", "Marked as not sure (u removes it)"]
    if row["verdict"]:
        out += ["", f"Your answer: {row['verdict']}" + (f" ({row['note']})" if row["note"] else "")]
    return "\n".join(out)


def run(path: Path, pages: dict, key=la.read_key, line=input, pager=pydoc.pager) -> None:
    rows, i, seen = read(path), 0, None
    i = next_open(rows)
    while i < len(rows):
        row = rows[i]
        if row["course"] != seen:                                    # a new unit: its page first
            seen = row["course"]
            pager(page_text(pages[seen]) + "\n\n(q closes the page; t opens it again)\n")
        print("\033[H\033[2J" + screen(rows, i, pages) + f"\n\n{KEYS}")
        while (k := key()) not in tuple("rbwuthnszq"):
            pass
        if k == "q":
            break
        if k == "t":
            pager(page_text(pages[seen]))
        elif k == "h":
            pager(RULE.read_text(encoding="utf-8"))
        elif k == "n":
            row["note"] = line("Note (Enter for none): ").strip()
            la.save(path, rows)
        elif k == "u":
            row[UNSURE] = "" if row[UNSURE] else "yes"
            la.save(path, rows)
        elif k == "z":
            i = max(0, i - 1)
        elif k == "s":
            i = next_open(rows, i + 1)
        else:
            row["verdict"] = VERDICTS[k]
            la.save(path, rows)
            i = next_open(rows, i + 1)
    left = [str(n) for n, r in enumerate(rows, 1) if not r["verdict"]]
    print(f"\nSaved. {len(rows) - len(left)} of {len(rows)} answered, {sum(bool(r[UNSURE]) for r in rows)} marked not sure." + (
        f" Run it again for the rest: {', '.join(left[:20])}{'...' if len(left) > 20 else ''}" if left else " All done, thank you."))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print the next row's screen and stop")
    a = ap.parse_args()
    if not SHEET.exists():
        sys.exit(f"{SHEET.name} isn't there yet: it is made after the runs")
    every = {f"F/{p['course']}": p for p in json.loads(PAGES.read_text(encoding="utf-8"))["pages"]}
    if a.dry_run:
        sheet = read(SHEET)
        print(screen(sheet, min(next_open(sheet), len(sheet) - 1), every) + f"\n\n{KEYS}")
    else:
        try:
            run(SHEET, every)
        except (KeyboardInterrupt, EOFError):
            print("\nStopped. Every answer so far is saved.")
