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


@pytest.fixture
def recorded(clean_env):
    """Tracing on, with the real SDK, but spans go to memory instead of a server."""
    import uuid
    pytest.importorskip("langfuse")
    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    key = "pk-test-" + uuid.uuid4().hex          # a client per test (the SDK keeps one per key)
    for k, v in (("LANGFUSE_TRACING", "1"), ("LANGFUSE_PUBLIC_KEY", key),
                 ("LANGFUSE_SECRET_KEY", "sk-test"), ("LANGFUSE_HOST", "http://127.0.0.1:9")):
        clean_env.setenv(k, v)
    exporter = InMemorySpanExporter()
    c = Langfuse(public_key=key, secret_key="sk-test", base_url="http://127.0.0.1:9",
                 tracer_provider=TracerProvider(), span_exporter=exporter)
    clean_env.setattr(tracing, "_client", c)

    def spans():
        c.flush()
        return exporter.get_finished_spans()
    yield spans
    c.shutdown()


def by_trace(spans) -> dict:
    out: dict = {}
    for sp in spans:
        out.setdefault(sp.context.trace_id, []).append(sp)
    return out


def test_one_trace_per_turn_with_session_user_tags_and_the_graph_run_inside(recorded, tmp_path):
    from langchain_core.messages import AIMessage
    from test_web import begin, client
    c, sessions = client(tmp_path, AIMessage("Mantive."))
    sid, _ = begin(c)                                   # the first turn
    c.post("/api/message", json={"session": sid, "text": "ok"})     # a chat turn
    s = sessions.sessions[sid]
    traces = by_trace(recorded())
    roots = {sp.name: sp for spans in traces.values() for sp in spans if sp.parent is None}
    assert set(roots) == {"first turn", "chat turn"} and len(traces) == 2
    for name, root in roots.items():
        a = root.attributes
        assert a["session.id"] == sid and a["user.id"] == s["participant"]       # hashed, not the email
        assert "Teacher@ua.pt".lower() not in str(a).lower()
        tags = set(a["langfuse.trace.tags"])
        assert {"linker:default", "lang:pt"} <= tags and any(t.startswith("app:") for t in tags)
        assert a["langfuse.trace.metadata.linker_profile"] == '"default"'
        # the graph run is inside the same trace, under the root
        inside = [sp for sp in traces[root.context.trace_id] if sp is not root]
        assert any(sp.name == "LangGraph" and sp.parent.span_id == root.context.span_id for sp in inside)
    assert any(sp.name == "first_turn" for sp in traces[roots["first turn"].context.trace_id])
    assert any(sp.name == "agent" for sp in traces[roots["chat turn"].context.trace_id])
    assert "Mantive." in roots["chat turn"].attributes["langfuse.observation.output"]
    assert s["trace_id"] == format(roots["chat turn"].context.trace_id, "032x")


def test_off_the_graph_runs_without_callbacks(clean_env, tmp_path):
    from langchain_core.messages import AIMessage
    from test_web import begin, client
    c, sessions = client(tmp_path, AIMessage("Mantive."))
    configs, real = [], sessions._graph.astream

    def spy(graph_input, config, **kw):
        configs.append(config)
        return real(graph_input, config, **kw)
    sessions._graph.astream = spy
    sid, _ = begin(c)
    c.post("/api/message", json={"session": sid, "text": "ok"})
    assert len(configs) == 2 and not any("callbacks" in cfg for cfg in configs)
    assert sessions.sessions[sid]["trace_id"] is None
