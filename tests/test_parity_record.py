import json

import pytest

import parity_record


def test_sections_merge_into_one_file(tmp_path, monkeypatch):
    monkeypatch.setattr(parity_record, "RESULTS", tmp_path)
    parity_record.record("default", query_a="exact")
    assert parity_record.record("default", query_b="differs") == {"query_a": "exact", "query_b": "differs"}
    parity_record.record("course_lines", exact=123, of=123)
    data = json.loads(parity_record.path().read_text())
    assert data["course_lines"] == {"exact": 123, "of": 123}
    assert "esco_version" in data["environment"]


def test_unwritable_results_only_warns(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(parity_record, "RESULTS", tmp_path / "missing")
    with pytest.warns(UserWarning, match="not written"):
        assert parity_record.record("default", exact=3) == {"exact": 3}
    assert "WARNING" in capsys.readouterr().out
