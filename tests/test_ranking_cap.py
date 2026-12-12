"""The fresh test of the cap: the orders, the draw, the marks and the labelling tool. No API."""
import csv
import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import label_skills as ls  # noqa: E402
import ranking as rk  # noqa: E402
import ranking_cap as rt  # noqa: E402
import ranking_cap_report as rr  # noqa: E402


def test_v3_only_orders_and_ties_keep_the_shown_order():
    hits = [["c", "a"], ["c"], ["b", "x"]]                  # c: 2/11; b: 1/11; a: 1/12
    assert rk.v3_then_ranks(["a", "b", "c", "d", "e"], {"c"}, hits) == ["b", "a", "d", "e", "c"]


def test_the_frozen_prompt_is_v3():
    from esco_agent import contrast
    assert hashlib.sha256(contrast.PROMPT.encode()).hexdigest()[:12] == rt.V3


def test_the_draw_is_fixed_and_skips_shared_text():
    pool = {str(n): [f"{n} one", f"{n} two", "shared"] for n in range(20)}
    drawn, skipped = rt.pick(pool, set(), 5)
    assert (drawn, skipped) == rt.pick(pool, set(), 5) and len(set(drawn)) == 5 and not skipped
    again, skipped = rt.pick(pool, {f"{drawn[0]} one", f"{drawn[0]} two"}, 5)
    assert skipped == [drawn[0]] and again[:4] == drawn[1:]


def test_the_marks_of_each_label_set():
    claude = {"gain": 0.06, "gain_ci95": [0.01, 0.1], "below": 0.25, "lenient_change": -0.02, "filled": {"v3_ranks": 0.1}}
    author = {"gain": 0.001, "gain_ci95": [-0.1, 0.2], "below": 0.6, "lenient_change": -0.02, "filled": {"v3_ranks": 0.8, "current": 0.9}}
    assert rt.verdict(claude, author)["passed"]
    for bad in ({"gain": 0.059}, {"gain_ci95": [0.0, 0.1]}, {"below": 0.251}, {"lenient_change": -0.021}):
        assert not rt.verdict({**claude, **bad}, author)["passed"]
    for bad in ({"gain": 0.0}, {"filled": {"v3_ranks": 0.799}}, {"lenient_change": -0.021}):
        failed = rt.verdict(claude, {**author, **bad})
        assert not failed["passed"] and failed["review"].startswith("no cap")


def test_filled_is_of_the_most_twelve_can_hold():
    assert rt.filled([["right"] * 20, ["wrong"] * 12 + ["right"] * 4]) == 12 / 16


def test_measure_compares_the_two_orders():
    v = ["wrong", "right", "right"]
    per = {c: {"current": rk.tally(v, 2), "v3_ranks": rk.tally(v[::-1], 2)} for c in "ab"}
    m = rt.measure(per)
    assert (m["gain"], m["gain_ci95"], m["below"], m["lenient_change"]) == (0.5, [0.5, 0.5], 0, 0.5)
    assert m["current"]["right_below_share"] == 0.5


def test_unfinished_labels_are_not_scored(tmp_path):
    sheet(tmp_path / "s.csv")
    with pytest.raises(SystemExit):
        rt.labels(tmp_path / "s.csv")


PAGE = {"F/1": {"title": "Unit one", "sections": {"Contents": "Sets and proof"}}, "F/2": {"title": "Unit two", "sections": {"Contents": "x"}}}


def sheet(path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["course", "row", "skill", "esco_definition", "evidence", "verdict", "note", "skill_id", "esco_type"])
        w.writerows([[c, n, f"skill {n}", 'the "study" of it', "[Contents] a | [Contents] b", "", "", f"id{n}", "knowledge"]
                     for c, n in (("F/1", 1), ("F/1", 2), ("F/2", 1))])


def feed(*items):
    left = iter(items)
    return lambda *_: next(left)


def test_the_tool_saves_every_answer_and_goes_on_where_it_stopped(tmp_path):
    path, opened = tmp_path / "s.csv", []
    sheet(path)
    with pytest.raises(StopIteration):                      # a crash after one answer and a note
        ls.run(path, PAGE, key=feed("r", "n", "x"), line=feed("unsure"), pager=opened.append)
    assert [(r["verdict"], r["note"]) for r in ls.read(path)] == [("right", ""), ("", "unsure"), ("", "")]
    ls.run(path, PAGE, key=feed("w", "z", "b", "b"), line=feed(), pager=opened.append)
    assert [r["verdict"] for r in ls.read(path)] == ["right", "borderline", "borderline"]
    assert "Sets and proof" in opened[0] and [p.name for p in tmp_path.iterdir()] == ["s.csv"]
    assert "SKILL: skill 1   (knowledge)" in ls.screen(ls.read(path), 2, PAGE) and "- [Contents] b" in ls.screen(ls.read(path), 0, PAGE)


def test_not_sure_is_a_mark_beside_the_verdict(tmp_path):
    path = tmp_path / "s.csv"
    sheet(path)                                             # without the column, as on 10 Dec
    ls.run(path, PAGE, key=feed("u", "r", "u", "u", "b", "u", "q"), line=feed(), pager=lambda _: None)
    rows = ls.read(path)
    assert [(r["verdict"], r["not_sure"]) for r in rows] == [("right", "yes"), ("borderline", ""), ("", "yes")]
    assert "Marked as not sure" in ls.screen(rows, 0, PAGE) and "Marked as not sure" not in ls.screen(rows, 1, PAGE)


def test_outcomes_leave_out_labels_and_intro_lines():
    page = {"Learning outcomes": "Students should be able to:\nO1.\n- Prove theorems;\n- Use sets.", "Contents": "Sets"}
    assert rk.outcomes(page) == ["Prove theorems;", "Use sets."]


def test_the_report_counts_claude_first_and_the_author_second():
    r = rr.compared([("right", "right"), ("right", "borderline"), ("wrong", "wrong"), ("borderline", "borderline")])
    assert (r["n"], r["agreement"]) == (4, 0.75)
    assert r["claude / author"]["right / borderline"] == 1 and r["claude / author"]["borderline / right"] == 0


def test_the_app_picks_the_twelve_that_the_fresh_test_confirmed():
    import json

    from esco_agent import review
    said = {(t["course"], t["run"]): t for t in json.loads(rt.CONTRAST.read_text(encoding="utf-8"))["turns"]}
    turns = rt.turns()
    assert len(turns) == 36
    for t in turns:
        groups = said[t["course"], t["run"]]
        tested = rt.lists(t, set(groups["dropped"]))["v3_ranks"]
        got = review.choose([s["id"] for s in t["suggested"]], groups, t["hits"])["skills"]
        assert sorted(got, key=lambda i: got[i]["rank"]) == tested
