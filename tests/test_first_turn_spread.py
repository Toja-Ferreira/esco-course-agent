"""The spread figures in the findings and the README are the ones the results file gives
(eval/first_turn_spread.py report)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
RESULTS = ROOT / "results/2026-12-02_compiladores_spread.json"
sys.path.insert(0, str(ROOT / "eval"))


@pytest.fixture(scope="module")
def figures():
    if not RESULTS.exists():
        pytest.skip("no spread results")
    from first_turn_spread import report
    return report(json.loads(RESULTS.read_text(encoding="utf-8")))


def test_the_report_gives_the_recorded_figures(figures):
    assert figures["kept_per_run"] == [6, 5, 8, 5, 6, 4, 5, 4, 4, 4]
    assert figures["jaccard"] == {"phrases": 0.774, "candidates": 0.862, "kept": 0.74,
                                  "judge_only_fixed_input": 1.0}
    assert figures["core"] == ["algorithms", "computer programming", "utilise regular expressions"]
    assert figures["differences"] == {"total": 9, "judge": 5, "candidates": 4}
    assert figures["identical_input_runs_with_different_kept"] == [{"runs": [4, 7, 8, 10], "kept": [5, 5, 4, 4]}]


@pytest.mark.parametrize("doc", ["docs/findings.md", "README.md"])
def test_the_docs_quote_the_files_figures(figures, doc):
    text = (ROOT / doc).read_text(encoding="utf-8")
    assert ", ".join(map(str, figures["kept_per_run"])) in text
    j = figures["jaccard"]
    for v in (j["phrases"], j["candidates"], j["kept"]):
        assert f"{v:.3f}" in text
    if doc == "docs/findings.md":
        assert f"{j['judge_only_fixed_input']:.3f}" in text
        runs = ", ".join(map(str, figures["identical_input_runs_with_different_kept"][0]["runs"][:-1]))
        assert runs in text and "and 10" in text
        assert f"about **{figures['differences']['judge']}**" in text
        assert f"about **{figures['differences']['candidates']}**" in text


def test_the_tracing_findings_quote_the_traced_session():
    session = ROOT / "results/2026-12-02_traced_session_compiladores.json"
    if not session.exists():
        pytest.skip("no traced session")
    phrases = json.loads(session.read_text(encoding="utf-8"))["topic_translations"][0]["phrases"]
    assert f"{phrases}" in (ROOT / "docs/findings.md").read_text(encoding="utf-8")


def test_the_prompt_cache_findings_quote_the_files_figures():
    before, after = (ROOT / f"results/2026-12-03_prompt_cache_{v}.json" for v in ("before", "after"))
    if not (before.exists() and after.exists()):
        pytest.skip("no prompt-cache results")
    from prompt_cache import report
    r = report(*(json.loads(f.read_text(encoding="utf-8")) for f in (before, after)))
    text = (ROOT / "docs/findings.md").read_text(encoding="utf-8").split("## 3 Dec 2026 — Prompt caching")[1]
    for v in ("before", "after"):
        f = r[v]
        for key in ("mean_cache_hit_rate_per_session", "first_call_hit_rate_per_session",
                    "mean_uncached_input_per_session", "conversation_cost_per_session", "session_cost"):
            assert ", ".join(map(str, f[key])) in text, (v, key)
        for key in ("mean_cache_hit_rate", "pooled_cache_hit_rate", "mean_conversation_seconds",
                    "median_conversation_seconds"):
            assert str(f[key]) in text, (v, key)
        assert f["prices"] == ["off-peak"] and f["grounding_issues"] == [0, 0, 0]
        assert f["conversation_generations_per_session"] == [10, 10, 10]
    for key in ("mean_conversation_cost_per_session", "mean_session_cost"):
        assert all(f"**{x}**" in text for x in r["change"][key]), key


def test_the_tagged_courses_findings_quote_the_files_figures():
    before, after = (ROOT / f"results/2026-12-03_prompt_cache_courses_{v}.json" for v in ("before", "after"))
    if not (before.exists() and after.exists()):
        pytest.skip("no tagged prompt-cache results")
    from prompt_cache import report
    r = report(*(json.loads(f.read_text(encoding="utf-8")) for f in (before, after)))
    text = (ROOT / "docs/findings.md").read_text(encoding="utf-8").split(
        "## 3 Dec 2026 — Prompt caching, tagged")[1]
    b, a, ch = r["before"], r["after"], r["change"]
    assert b["first_call_hit_rate_per_session"] == a["first_call_hit_rate_per_session"] == [0.0] * 6
    assert b["prices"] == a["prices"] == ["off-peak"]
    for i, course in enumerate(b["courses"]):
        row = next(ln for ln in text.splitlines() if ln.startswith(f"| {course} |"))
        for key in ("first_turn_skills_per_session", "mean_cache_hit_rate_per_session",
                    "mean_uncached_input_per_session", "conversation_cost_per_session_off_peak",
                    "session_cost_off_peak", "mean_conversation_seconds_per_session"):
            assert f"{b[key][i]} / {a[key][i]}" in row, (course, key)
        assert f"| {ch['conversation_cost_drop_per_session_off_peak'][i]} |" in row
    total = next(ln for ln in text.splitlines() if ln.startswith("| **all 6** |"))
    for key in ("mean_cache_hit_rate", "mean_conversation_cost_per_session", "mean_session_cost",
                "mean_conversation_seconds"):
        assert f"**{ch[key][0]} / {ch[key][1]}**" in total, key
    assert f"**{ch['conversation_cost_drop_off_peak']}**" in total
    assert f"{-ch['conversation_cost_drop_off_peak']:.1%}" in text          # "21.2%"
    assert ch["grounding_issues"] == [0, 1] and "1 issue after against 0 before" in text
