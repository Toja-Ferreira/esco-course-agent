import json

import pytest

import parity_record


def test_sections_merge_into_one_file(tmp_path, monkeypatch):
    monkeypatch.setenv("PARITY_WRITE", "1")
    monkeypatch.setattr(parity_record, "RESULTS", tmp_path)
    parity_record.record("default", query_a="exact")
    sec = parity_record.record("default", query_b="differs")
    assert (sec["query_a"], sec["query_b"]) == ("exact", "differs")
    monkeypatch.setenv("ESCO_VERSION", "newer")
    parity_record.record("course_lines", exact=123, of=123)
    data = json.loads(parity_record.path().read_text())
    assert "environment" not in data
    assert data["course_lines"]["exact"] == 123
    assert data["course_lines"]["environment"]["esco_version"] == "newer"
    assert data["default"]["environment"]["esco_version"] != "newer"   # not overwritten


def test_file_named_by_parity_host(monkeypatch):
    monkeypatch.setenv("PARITY_HOST", "odyssey-server")
    assert parity_record.path().name.endswith("_parity_odyssey-server.json")
    monkeypatch.delenv("PARITY_HOST")
    assert parity_record.path().name.endswith(f"_parity_{parity_record.socket.gethostname()}.json")


def test_unwritable_results_only_warns(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PARITY_WRITE", "1")
    monkeypatch.setattr(parity_record, "RESULTS", tmp_path / "missing")
    with pytest.warns(UserWarning, match="not written"):
        assert parity_record.record("default", exact=3)["exact"] == 3
    assert "WARNING" in capsys.readouterr().out


def test_nothing_written_without_parity_write(tmp_path, monkeypatch):
    monkeypatch.delenv("PARITY_WRITE", raising=False)
    monkeypatch.setattr(parity_record, "RESULTS", tmp_path)
    monkeypatch.setattr(parity_record, "_unwritten", {})
    parity_record.record("default", query_a="exact")
    assert parity_record.record("default", exact=1)["query_a"] == "exact"   # still merged
    assert list(tmp_path.iterdir()) == []
