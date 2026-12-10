import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import label_area_check as la  # noqa: E402


def sheet(path, n=4):
    la.save(path, [dict.fromkeys(la.COLUMNS, "") | {"cod_uc": str(i), "name": f"SECRET {i}", "field": "0541",
                   "field name": "mathematics", "outcomes and contents": 'Sets, "logic"\nand proof'} for i in range(n)])


def feed(*items):
    """Gives the items one by one, then fails like a crash."""
    left = iter(items)

    def give(*_):
        try:
            return next(left)
        except StopIteration:
            raise RuntimeError("crash") from None
    return give


def test_answers_survive_a_crash_and_it_resumes_at_the_first_open_row(tmp_path):
    path = tmp_path / "s.csv"
    sheet(path)
    before = la.read(path)
    with pytest.raises(RuntimeError):                   # crashes while asking for the note of row 3
        la.run(path, key=feed("a", "s", "d"), line=feed("statis", "1"))
    rows = la.read(path)
    assert [r[la.ANSWER] for r in rows] == ["agree", "", "disagree", ""]
    assert rows[2][la.BETTER] == "0542 statistics"
    assert la.next_open(rows) == 1
    la.run(path, key=feed("a", "q"), line=feed())       # row 2, then straight to row 4
    rows = la.read(path)
    assert [r[la.ANSWER] for r in rows] == ["agree", "agree", "disagree", ""] and la.next_open(rows) == 3
    assert [[r[c] for c in la.COLUMNS[:5]] for r in rows] == [[r[c] for c in la.COLUMNS[:5]] for r in before]
    assert [p.name for p in tmp_path.iterdir()] == ["s.csv"]


def test_going_back_to_agree_clears_the_better_field(tmp_path):
    path = tmp_path / "s.csv"
    sheet(path)
    la.run(path, key=feed("d", "b", "a", "q"), line=feed("0542", "1", "a note"))
    assert [la.read(path)[0][c] for c in (la.ANSWER, la.BETTER, la.NOTE)] == ["agree", "", ""]


def test_the_name_is_not_on_the_screen_before_the_answer(tmp_path):
    path = tmp_path / "s.csv"
    sheet(path)
    assert "SECRET" not in "".join(la.screen(la.read(path), 0))


def test_every_listed_field_has_a_narrow_name():
    assert {c[:3] for c in la.fields()} == set(la.NARROW)
