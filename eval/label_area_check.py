"""Fill in the subject-area check sheet in the terminal (docs/subject_area_rule.md).

    python3 eval/label_area_check.py              # start, or go on at the first unanswered row
    python3 eval/label_area_check.py --dry-run    # print one screen, change nothing

Every answer is saved at once. The course name is shown only after the answer.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import pydoc
import re
import shutil
import sys
import termios
import textwrap
import tty
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHEET = ROOT / "results" / "2026-12-10_subject_area_check.csv"
UNITS = ROOT / "results" / "2026-12-10_subject_area_fields.json"
PROMPT = ROOT / "eval" / "subject_area.prompt.md"
COLUMNS = ["cod_uc", "name", "outcomes and contents", "field", "field name", "agree/disagree", "better field", "note"]
ANSWER, BETTER, NOTE = COLUMNS[5:]
PASS = {"dev-area": (8, 10), "others": (16, 20)}        # agreed, of how many
KEYS = "a agree   d disagree   s skip   b back   t text again   q save and quit"
# ISCED-F 2013's narrow fields, named as in ESCO's skillGroups_en.csv
NARROW = {
    "001": "basic programmes and qualifications",
    "002": "literacy and numeracy",
    "003": "personal skills and development",
    "011": "education",
    "021": "arts",
    "022": "humanities (except languages)",
    "023": "languages",
    "031": "social and behavioural sciences",
    "032": "journalism and information",
    "041": "business and administration",
    "042": "law",
    "051": "biological and related sciences",
    "052": "environment",
    "053": "physical sciences",
    "054": "mathematics and statistics",
    "061": "information and communication technologies (icts)",
    "071": "engineering and engineering trades",
    "072": "manufacturing and processing",
    "073": "architecture and construction",
    "081": "agriculture",
    "082": "forestry",
    "083": "fisheries",
    "084": "veterinary",
    "091": "health",
    "092": "welfare",
    "101": "personal services",
    "102": "hygiene and occupational health services",
    "103": "security services",
    "104": "transport services",
}


def fields() -> dict:
    """The 80 detailed fields the model chose from."""
    return dict(re.findall(r"^(\d{4}) (.+)$", PROMPT.read_text(encoding="utf-8"), re.M))


def read(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    if reader.fieldnames != COLUMNS:
        sys.exit(f"{path} doesn't have the expected columns (saved by Excel with another separator?)")
    return rows


def save(path: Path, rows: list[dict]) -> None:
    """Into a temporary file first, then renamed: the sheet is never half written."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def answer(row: dict) -> str:
    """"agree", "disagree" or "" (not answered)."""
    a = row[ANSWER].strip().lower()
    return a if a in ("agree", "disagree") else ""


def next_open(rows: list[dict], start: int = 0) -> int:
    """The first unanswered row from start on; len(rows) if there is none."""
    return next((i for i in range(start, len(rows)) if not answer(rows[i])), len(rows))


def screen(rows: list[dict], i: int, last: str = "") -> tuple[str, str, str]:
    """(top line, course text, assigned field). No course name of this row."""
    width = min(shutil.get_terminal_size().columns, 100)
    row, code = rows[i], rows[i]["field"]
    top = f"Row {i + 1} of {len(rows)}, {sum(bool(answer(r)) for r in rows)} answered" + (f"\nLast row: {last}" if last else "")
    clean = re.sub(r"[^\n\x20-\x7e\xa0-\U0010ffff]", " ", row["outcomes and contents"])     # no control characters
    text = "\n".join(textwrap.fill(line, width) for line in clean.split("\n"))
    field = f"Assigned field:  {code} {row['field name']}\nNarrow field:    {code[:3]}  {NARROW[code[:3]]}"
    if answer(row):
        field += f"\nYour answer:     {'; '.join(x for x in (answer(row), row[BETTER], row[NOTE]) if x)}"
    return top, text, field


def show(rows: list[dict], i: int, last: str) -> None:
    top, text, field = screen(rows, i, last)
    page = f"{top}\n\n{text}\n\n{'-' * 60}\n{field}\n"
    print("\033[H\033[2J", end="")
    if page.count("\n") + 3 > shutil.get_terminal_size().lines:
        pydoc.pager(page + "\n(q closes the text; then answer)\n")
        page = f"{top}\n\n{field}\n"
    print(page)


def read_key() -> str:
    """One key, without Enter."""
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        return sys.stdin.read(1).lower()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def search(text: str, assigned: str) -> list[str]:
    """The fields whose code starts with the text or whose name holds it, without the assigned one."""
    t = text.strip().lower()
    return [f"{c} {n}" for c, n in fields().items() if c != assigned and (c.startswith(t) or t in n.lower())]


def better_field(assigned: str, line) -> str:
    while text := line("Better field, part of its name or code (Enter for none): ").strip():
        found = search(text, assigned)
        for n, f in enumerate(found, 1):
            print(f"  {n:2}. {f}")
        if not found:
            print("  no match")
            continue
        choice = line("Its number in this list (Enter to search again): ").strip()
        if choice.isdecimal() and 1 <= int(choice) <= len(found):
            return found[int(choice) - 1]
    return ""


def summary(rows: list[dict]) -> str:
    units = json.loads(UNITS.read_text(encoding="utf-8"))["units"]
    dev = {u["field"][:3] for u in units.values() if u["group"] == "dev"}
    out, passed = [], True
    for group, (need, size) in PASS.items():
        mine = [r for r in rows if (r["field"][:3] in dev) == (group == "dev-area")]
        agreed = sum(answer(r) == "agree" for r in mine)
        assert len(mine) == size, (group, len(mine))
        passed &= agreed >= need
        out.append(f"{group:9} {agreed:2} of {size} agreed (pass mark {need})")
    empty = [f"  row {i}, {r['cod_uc']}" for i, r in enumerate(rows, 1) if not answer(r)]
    if empty:
        return "\n".join([*out, f"Not decided yet, {len(empty)} rows skipped or empty:", *empty, "Run it again to answer them."])
    return "\n".join([*out, "PASSED" if passed else "NOT PASSED: the test stops and you decide"])


def run(path: Path, key=read_key, line=input) -> None:
    rows = read(path)
    i, last = next_open(rows), ""
    while True:
        if i == len(rows):
            print("\033[H\033[2J" + (f"Last row: {last}\n\n" if last else "") + summary(rows))
            print("\nb goes back to the last row, any other key ends")
            if key() != "b":
                return
            i -= 1
        show(rows, i, last)
        print(KEYS)
        while (k := key()) not in tuple("adsbtq"):
            pass
        if k == "q":
            print(f"Saved, {sum(bool(answer(r)) for r in rows)} of {len(rows)} answered.")
            return
        if k == "b":
            i = max(0, i - 1)
        if k == "s":
            i, last = next_open(rows, i + 1), ""
        if k in "ad":
            row = rows[i]
            if k == "d" or answer(row) == "disagree":
                row[BETTER] = row[NOTE] = ""            # they belonged to the earlier answer
            row[ANSWER] = "agree" if k == "a" else "disagree"
            save(path, rows)
            if k == "d":
                row[BETTER] = better_field(row["field"], line)
                save(path, rows)
                row[NOTE] = line("Note (Enter for none): ").strip()
                save(path, rows)
            last = f"{row['cod_uc']} {row['name']} -> {row[ANSWER]}"
            i = next_open(rows, i + 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="print the next row's screen and stop")
    if ap.parse_args().dry_run:
        sheet = read(SHEET)
        print("\n\n".join(screen(sheet, min(next_open(sheet), len(sheet) - 1))) + f"\n\n{KEYS}")
    else:
        try:
            run(SHEET)
        except (KeyboardInterrupt, EOFError):
            print("\nStopped. Every answer so far is saved.")
