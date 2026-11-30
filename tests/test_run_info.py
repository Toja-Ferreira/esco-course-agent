from esco_core import run_info


def test_environment_records_version_and_time(monkeypatch):
    monkeypatch.setenv("ESCO_VERSION", "abc123")
    env = run_info.environment()
    assert env["esco_version"] == "abc123"
    assert set(env) == {"esco_version", "torch", "cuda", "gpu", "timestamp"}
    assert env["timestamp"].endswith("+00:00")


def test_esco_version_falls_back_to_git(monkeypatch):
    monkeypatch.delenv("ESCO_VERSION", raising=False)
    v = run_info.esco_version()
    assert v is None or len(v) == 40
