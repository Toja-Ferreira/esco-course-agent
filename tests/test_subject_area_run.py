import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import subject_area_run as sr  # noqa: E402

CLEAR, WIDE = [0.02, 0.3], [-0.05, 0.3]


def test_the_reading_rules():
    says = lambda *a: tuple(sr.verdict(*a).values())
    assert says(0.10, 0.09, CLEAR, WIDE) == ("H1 supported: subject area", False)
    assert says(0.09, 0.10, CLEAR, WIDE) == ("H2 supported: fit to the dev courses", True)
    assert says(0.2, 0.2, CLEAR, WIDE) == ("both supported", True)
    assert says(0.2, 0.2, CLEAR, CLEAR) == ("both supported", False)
    assert says(0.09, -0.3, WIDE, WIDE) == ("neither supported", False)


def test_gaps_and_the_sensitivity_analysis():
    n = lambda right, wrong: [{"right": right, "borderline": 0, "wrong": wrong}] * 3
    per = {"A/a": n(8, 2), "A/b": n(8, 2), "D/1": n(6, 4), "D/41445": n(6, 4), "E/2": n(5, 5), "E/42188": n(0, 10),
           "H/x": n(0, 9)}
    main, without = sr.gaps(per), sr.gaps(per, sr.LEFT_OUT)
    assert (main["D-E"]["strict"], main["A-D"]["strict"]) == (0.35, 0.2) and main["verdict"] == "both supported"
    assert without["D-E"] == {"strict": 0.1, "ci95": [0.1, 0.1]}


def test_a_turn_without_its_candidates_stops_the_test():
    turn = {"course": "D/1", "n_candidates": 2, "suggested": [{"id": "x"}]}
    cands = [{"id": "x", "label": "X", "score": 1}, {"id": "y", "label": "Y", "score": 1}]
    assert [c["id"] for c in sr.checked(turn, cands)["candidates"]] == ["x", "y"]
    for bad in (None, cands[:1], [cands[1], cands[1]]):
        with pytest.raises(SystemExit):
            sr.checked(turn, bad)


def test_the_42_pages_and_the_saved_runs():
    pages = sr.all_pages() if sr.audit.TEST.exists() else pytest.skip("the held-out pages are in the linker repo")
    assert {a: sum(k[0] == a for k in pages) for a in "ACDEH"} == {"A": 6, "C": 6, "D": 12, "E": 12, "H": 6}
    assert len(sr.old_runs()) == 54 and {x["course"] for x in sr.old_runs()} == {k for k in pages if k[0] in "ACH"}


def test_reasons_come_after_the_verdicts_and_are_checked(tmp_path, monkeypatch):
    folder = tmp_path / "pages"
    folder.mkdir()
    cand = {"id": "c", "label": "closer one", "description": "d", "found_by": []}
    for name in ("SHEET", "LABELS_OUT", "RUNS_OUT", "REBUILT"):
        monkeypatch.setattr(sr, name, tmp_path / name)
    with open(sr.SHEET, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["course", "row", "skill", "verdict", "note", "skill_id"])
        w.writerows([["D/1", 1, "good one", "", "", "g"], ["D/1", 2, "broad one", "", "", "b"]])
    sr.RUNS_OUT.write_text(json.dumps({"runs": [{"course": "D/1", "candidates": [cand]}]}))
    sr.REBUILT.write_text("[]")
    (tmp_path / "pages.key.json").write_text('["D/1"]')
    answers = folder / "page_01.answers.csv"
    answers.write_text("row,verdict,note\n1,right,\n")
    with pytest.raises(AssertionError):                     # a verdict is missing: no second part
        sr.reasons(folder)
    assert not (folder / "page_01.part2.md").exists()
    answers.write_text("row,verdict,note\n1,right,\n2,borderline,too broad\n")
    sr.reasons(folder)
    text = (folder / "page_01.part2.md").read_text()
    assert "2. broad one: borderline" in text and "good one" not in text and "- closer one: d" in text
    (folder / "page_01.reasons.csv").write_text("row,reason,closer,note\n2,2,not a candidate,\n")
    with pytest.raises(AssertionError):
        sr.collect_reasons(folder)
    (folder / "page_01.reasons.csv").write_text("row,reason,closer,note\n2,2,closer one,\n")
    sr.collect_reasons(folder)
    rows = sr.read(sr.LABELS_OUT)
    assert [(r["verdict"], r["reason"], r["closer"]) for r in rows] == [("right", "", ""), ("borderline", "2", "closer one")]
    assert sr.count_reasons(rows) == {"suggestions": 2, "not_right": 1, "topic only": 0, "other": 0,
                                      "no closer skill among the candidates": 0, "a closer candidate named": 1}


def test_closer_also_suggested_needs_every_run_that_made_the_suggestion():
    def run(*names):
        return {"course": "D/1", "suggested": [{"label": n} for n in names]}
    rows = [{"course": "D/1", "skill": "wide", "closer": "near"}, {"course": "D/1", "skill": "odd", "closer": "near"},
            {"course": "D/1", "skill": "near", "closer": ""}]
    runs = [run("wide", "near"), run("wide", "near", "odd"), run("odd")]
    assert sr.closer_also_suggested(rows, runs) == {"a closer candidate named": 2, "also suggested": 1}
