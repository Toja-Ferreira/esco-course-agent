"""Tracing is off by default: nothing imported, nothing sent."""

import subprocess
import sys

import pytest

from esco_agent import tracing

KEYS = ("LANGFUSE_TRACING", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST")


@pytest.fixture
def clean_env(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(tracing, "_client", None)
    return monkeypatch


def test_off_by_default(clean_env):
    assert not tracing.enabled() and tracing.client() is None


@pytest.mark.parametrize("missing", KEYS[1:])
def test_off_without_all_three_settings_even_when_asked(clean_env, missing):
    for k in KEYS:
        clean_env.setenv(k, "1" if k == "LANGFUSE_TRACING" else "x")
    clean_env.delenv(missing)
    assert not tracing.enabled() and tracing.client() is None


@pytest.mark.parametrize("value", ["", "0", "true", "yes"])
def test_only_the_value_1_switches_it_on(clean_env, value):
    for k in KEYS[1:]:
        clean_env.setenv(k, "x")
    clean_env.setenv("LANGFUSE_TRACING", value)
    assert not tracing.enabled()


def test_the_default_app_never_imports_langfuse_and_sets_up_no_exporter():
    """In a fresh interpreter with tracing off, importing the app and asking for the
    client loads no langfuse module and no OpenTelemetry exporter, and leaves
    OpenTelemetry's global tracer provider unset, so nothing can be sent. (FastAPI and
    LangSmith import OpenTelemetry's API when it is installed; they export nothing
    unless configured.)"""
    code = ("import os, sys\n"
            "for k in %r: os.environ.pop(k, None)\n"
            "import esco_agent.web.app, esco_agent.assistant, esco_agent.llm_calls\n"
            "from esco_agent import tracing\n"
            "assert tracing.client() is None\n"
            "loaded = sorted(m for m in sys.modules if m.split('.')[0] == 'langfuse'\n"
            "                or m.startswith('opentelemetry.exporter'))\n"
            "try:\n"
            "    from opentelemetry import trace\n"
            "    provider = type(trace.get_tracer_provider()).__name__\n"
            "except ImportError:\n"
            "    provider = 'none'\n"
            "print(loaded, provider)\n") % (KEYS,)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    loaded, provider = out.stdout.strip().rsplit(" ", 1)
    assert loaded == "[]" and provider in ("ProxyTracerProvider", "NoOpTracerProvider", "none")


def test_the_study_image_never_installs_the_tracing_packages():
    """The pins live in pyproject's optional "tracing" extra; the Dockerfile installs
    requirements.txt and the package itself with --no-deps, never the extra."""
    import re
    import tomllib
    from pathlib import Path
    root = Path(__file__).parent.parent
    extra = tomllib.loads((root / "pyproject.toml").read_text())["project"]["optional-dependencies"]["tracing"]
    assert "langfuse==5.3.0" in extra
    assert all(re.fullmatch(r"[a-z0-9-]+==[\w.]+", d) for d in extra)            # exact pins only
    assert any(d.startswith("opentelemetry-sdk==") for d in extra)
    tracing = {d.split("==")[0] for d in extra}
    requirements = (root / "requirements.txt").read_text()
    assert not [p for p in tracing if re.search(rf"^{p}\b", requirements, re.M)]
    docker = (root / "Dockerfile").read_text()
    assert "[tracing]" not in docker and "langfuse" not in docker
    installs = re.findall(r"pip install[^\n]*?(?<![\w-])\.(?:\[\w+\])?(?=\s|$)", docker)
    assert installs and all("--no-deps" in i for i in installs)


def test_on_creates_one_client_without_sending(clean_env):
    """With the switch and the settings, the client is created once (pointed at an
    address that is never contacted here)."""
    pytest.importorskip("langfuse")
    clean_env.setenv("LANGFUSE_TRACING", "1")
    clean_env.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    clean_env.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    clean_env.setenv("LANGFUSE_HOST", "http://127.0.0.1:9")
    c = tracing.client()
    assert c is not None and tracing.client() is c
    from opentelemetry import trace
    assert type(trace.get_tracer_provider()).__name__ in ("ProxyTracerProvider", "NoOpTracerProvider")
    c.shutdown()
