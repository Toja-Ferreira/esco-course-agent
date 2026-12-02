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


# --- part 3: LLM calls as generations -------------------------------------------------

from datetime import datetime, timezone  # noqa: E402


@pytest.mark.parametrize("at,is_peak", [
    ("2026-12-01T07:30:00+00:00", True),     # Tuesday, 06:00-10:00 UTC
    ("2026-12-01T02:00:00+00:00", True),     # Tuesday, 01:00-04:00 UTC
    ("2026-12-01T05:00:00+00:00", False),    # between the two windows
    ("2026-12-01T10:00:00+00:00", False),    # the window ends at 10:00
    ("2026-12-05T07:30:00+00:00", False),    # Saturday
    ("2026-12-01T08:30:00+01:00", True),     # 07:30 UTC, given in another zone
])
def test_peak_hours_are_deepseeks(at, is_peak):
    assert tracing.peak(datetime.fromisoformat(at)) is is_peak


def test_cost_splits_cached_and_uncached_input_at_deepseek_flash_prices():
    from langchain_core.messages import AIMessage
    reply = AIMessage("x", usage_metadata={"input_tokens": 10000, "output_tokens": 500, "total_tokens": 10500,
                                           "input_token_details": {"cache_read": 9000}})
    usage = tracing.usage_details(reply)
    assert usage == {"input": 1000, "input_cached_tokens": 9000, "output": 500}
    peak = tracing.cost_details(usage, datetime(2026, 12, 1, 7, 30, tzinfo=timezone.utc))
    assert peak["input"] == pytest.approx(1000 * 0.30 / 1e6)
    assert peak["input_cached_tokens"] == pytest.approx(9000 * 0.006 / 1e6)
    assert peak["output"] == pytest.approx(500 * 1.20 / 1e6)
    assert peak["total"] == pytest.approx(0.000954)
    off = tracing.cost_details(usage, datetime(2026, 12, 5, 7, 30, tzinfo=timezone.utc))
    assert off["total"] == pytest.approx(peak["total"] / 2)


def spans_of(spans, name):
    return [sp for sp in spans if sp.name == name]


def test_every_direct_call_is_a_generation_under_its_graph_node(recorded, tmp_path):
    import json

    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from test_assistant import FAKE_ESCO, Agent, Judge
    from test_web import begin, client

    from esco_agent.assistant import build_assistant, translate_topics

    class Billed(Judge):                 # the fake judge, reporting token use as DeepSeek does
        async def ainvoke(self, messages):
            reply = await super().ainvoke(messages)
            if "translations" in messages[0][1]:
                reply = AIMessage(json.dumps({"translations": ["PT"]}))
            reply.usage_metadata = {"input_tokens": 1200, "output_tokens": 40, "total_tokens": 1240,
                                    "input_token_details": {"cache_read": 1000}}
            reply.response_metadata = {"model_name": "deepseek-flash"}
            return reply
    c, sessions = client(tmp_path, AIMessage("Mantive."))
    judge = Billed()
    sessions._graph = build_assistant(FAKE_ESCO, Agent(AIMessage("Mantive.")), judge, InMemorySaver())
    sessions.translate = lambda phrases: translate_topics(judge, phrases)
    sid, _ = begin(c)
    c.post("/api/message", json={"session": sid, "text": "ok"})
    spans = recorded()
    by_id = {sp.context.span_id: sp for sp in spans}
    parent = lambda sp: by_id.get(sp.parent.span_id).name if sp.parent else None
    gens = [sp for sp in spans if sp.attributes.get("langfuse.observation.type") == "generation"]
    # the first turn's phrases and judge under its node; the conversation under "agent"
    assert {parent(g) for g in spans_of(gens, "queries") + spans_of(gens, "judge")} == {"first_turn"}
    assert [parent(g) for g in spans_of(gens, "conversation")] == ["agent"]
    # the topic translation, made after the turn's span ended, is in that turn's trace
    tr = spans_of(gens, "translate topics")
    assert tr and parent(tr[0]) == "topic translation"
    turn_of = {sp.context.trace_id: sp.name for sp in spans if sp.parent is None}
    assert turn_of[tr[0].context.trace_id] == "first turn"
    # model, input, output, tokens (cached apart) and cost
    g = spans_of(gens, "judge")[0].attributes
    assert g["langfuse.observation.model.name"] == "deepseek-flash"
    assert json.loads(g["langfuse.observation.usage_details"]) == {"input": 200, "input_cached_tokens": 1000, "output": 40}
    cost = json.loads(g["langfuse.observation.cost_details"])
    assert cost["total"] > 0
    assert cost["total"] == pytest.approx(cost["input"] + cost["input_cached_tokens"] + cost["output"])
    assert "For EVERY candidate" in g["langfuse.observation.input"]
    assert "judgements" in g["langfuse.observation.output"]


def test_a_model_call_in_the_graph_is_one_generation_not_two(recorded):
    """The handler skips model calls; llm_calls.call() records them, once."""
    import asyncio

    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    from langgraph.graph import END, START, MessagesState, StateGraph

    from esco_agent import llm_calls
    llm = FakeListChatModel(responses=["hello"])

    async def node(state):
        return {"messages": [await llm_calls.call(llm, [("user", "hi")], "conversation")]}
    g = StateGraph(MessagesState)
    g.add_node("agent", node)
    g.add_edge(START, "agent")
    g.add_edge("agent", END)
    graph = g.compile()

    async def go():
        with tracing.turn("chat turn", session_id="s", user_id="u", tags=[], metadata={}):
            await graph.ainvoke({"messages": []}, {"callbacks": tracing.callbacks()})
    asyncio.run(go())
    gens = [sp for sp in recorded() if sp.attributes.get("langfuse.observation.type") == "generation"]
    assert [sp.name for sp in gens] == ["conversation"]


def test_a_failed_call_is_an_error_generation(recorded):
    import asyncio

    from esco_agent import llm_calls

    class Broken:
        model_name = "deepseek-flash"

        async def ainvoke(self, messages):
            raise ValueError("bad request")

    async def go():
        with tracing.turn("chat turn", session_id="s", user_id="u", tags=[], metadata={}):
            await llm_calls.call(Broken(), [("user", "hi")], "judge")
    with pytest.raises(ValueError):
        asyncio.run(go())
    g = [sp for sp in recorded() if sp.name == "judge"][0].attributes
    assert g["langfuse.observation.level"] == "ERROR" and "bad request" in g["langfuse.observation.status_message"]
