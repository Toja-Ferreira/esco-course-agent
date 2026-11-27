"""eval/score_profiles.py on a small fixture (no real labels): counts per course
and run, precision with intervals, paired differences, known skills lost."""

import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "score_profiles", Path(__file__).resolve().parents[1] / "eval" / "score_profiles.py")
sp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sp)

FIELDS = ["course", "row", "skill", "esco_definition", "evidence", "verdict", "note", "skill_id", "reuse_level"]


def run(course_skills: dict) -> list[dict]:
    return [{"course": c, "suggested": [{"id": i} for i in ids]} for c, ids in course_skills.items()]


# default suggests a, b (course A) and x (course B) in every run;
# course_lines drops b, adds c (unlabelled in the 93, labelled in v3);
# course_lines_rerank drops x in one run.
RUNS = {
    "default": [run({"A": ["a", "b"], "B": ["x"]})] * 3,
    "course_lines": [run({"A": ["a", "c"], "B": ["x"]})] * 3,
    "course_lines_rerank": [run({"A": ["a", "b"], "B": ["x"]}), run({"A": ["a", "b"], "B": []}),
                            run({"A": ["a", "b"], "B": ["x", "z"]})],
}
L93 = {("A", "a"): "right", ("A", "b"): "right", ("B", "x"): "borderline"}
LV3 = {("A", "c"): "wrong"}                       # z stays unlabelled


def write_labels(path, labels):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for (c, s), v in labels.items():
            w.writerow({"course": c, "row": 1, "skill": s, "verdict": v, "skill_id": s})


def test_score_counts_precision_differences_and_lost_skills():
    labels = {**L93, **LV3}
    res = sp.score(RUNS, labels, set(L93), n_boot=200)
    d, cl, rr = (res["profiles"][p] for p in ("default", "course_lines", "course_lines_rerank"))
    assert d["per_course"]["A"] == [{"right": 2, "borderline": 0, "wrong": 0, "unlabelled": 0}] * 3
    assert d["precision_strict"] == pytest.approx(6 / 9) and d["precision_lenient"] == 1.0
    assert cl["precision_strict"] == pytest.approx(3 / 9) and cl["precision_lenient"] == pytest.approx(6 / 9)
    assert cl["vs_default"]["precision_strict"] == pytest.approx(-1 / 3)
    assert cl["vs_default"]["right_per_run"] == pytest.approx(-1.0)
    assert cl["known_right_lost_vs_default"] == [["A", "b"]]
    assert cl["of_the_93_not_found"] == {"right": [["A", "b"]], "borderline": [], "wrong": []}
    assert rr["unlabelled_suggestions"] == 1           # z: counted, not in precision
    assert rr["known_right_lost_vs_default"] == []      # x is found in some run
    lo, hi = d["precision_strict_ci95"]
    assert lo <= d["precision_strict"] <= hi
    lo, hi = cl["vs_default"]["precision_strict_ci95"]
    assert lo <= -1 / 3 <= hi


def test_command_line_on_fixture_files(tmp_path, monkeypatch, capsys):
    for p, runs in RUNS.items():
        (tmp_path / f"2026-11-27_replay_k6_{p}.json").write_text(json.dumps({"runs": runs}))
    write_labels(tmp_path / "l93.csv", L93)
    write_labels(tmp_path / "lv3.csv", LV3)
    out = tmp_path / "scores.json"
    monkeypatch.setattr(sys, "argv", ["score_profiles", "--runs-dir", str(tmp_path), "--labels93",
                                      str(tmp_path / "l93.csv"), "--labels-v3", str(tmp_path / "lv3.csv"),
                                      "--out", str(out)])
    sp.main()
    res = json.loads(out.read_text())
    assert set(res["profiles"]) == {"default", "course_lines", "course_lines_rerank"}
    assert "vs default" in capsys.readouterr().out
