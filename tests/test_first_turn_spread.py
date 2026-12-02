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
