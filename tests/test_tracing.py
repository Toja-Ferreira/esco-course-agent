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


def test_the_image_installs_the_pinned_tracing_extra_and_nothing_else_of_it():
    """The pins live in pyproject's optional "tracing" extra, which the Dockerfile installs with the package;
    requirements.txt has none of them, and the image sets no tracing variable: off unless the .env says so."""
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
    assert 'pip install ".[tracing]"' in docker and "LANGFUSE" not in re.sub(r"^#.*", "", docker, flags=re.M)
    compose = "".join((root / f).read_text() for f in ("docker-compose.yml", "docker-compose.gpu.yml"))
    assert "LANGFUSE" not in compose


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
    # scores go to Langfuse's API, not as spans: keep them here, so no test sends anything
    sent_scores = []
    clean_env.setattr(c, "create_score", lambda **kw: sent_scores.append(kw))

    def spans():
        c.flush()
        return exporter.get_finished_spans()
    spans.scores = sent_scores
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
            if '{"queries"' in messages[0][1]:      # a phrase that finds no skill: a topic chip
                reply = AIMessage(json.dumps({"queries": ["test code", "manipulate DNA"]}))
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
    # ... as a child of that turn's root span: every parent is a span of the trace (audit, finding 6)
    assert parent(spans_of(spans, "topic translation")[0]) == "first turn"
    assert all(sp.parent is None or sp.parent.span_id in by_id for sp in spans)
    # no graph plumbing: the start and the routers are skipped, the nodes stay (finding 7)
    assert not {sp.name for sp in spans} & tracing.SKIPPED_RUNS
    assert {parent(sp) for sp in spans_of(spans, "agent")} == {"LangGraph"}
    # with the session's attributes, like every other span (found by session in Langfuse)
    for sp in spans_of(spans, "topic translation") + tr:
        assert sp.attributes["session.id"] == sid and "lang:pt" in sp.attributes["langfuse.trace.tags"]
    # model, input, output, tokens (cached apart) and cost
    g = spans_of(gens, "judge")[0].attributes
    assert g["langfuse.observation.model.name"] == "deepseek-flash"
    assert json.loads(g["langfuse.observation.usage_details"]) == {"input": 200, "input_cached_tokens": 1000, "output": 40}
    cost = json.loads(g["langfuse.observation.cost_details"])
    assert cost["total"] > 0
    assert cost["total"] == pytest.approx(cost["input"] + cost["input_cached_tokens"] + cost["output"])
    assert "For EVERY candidate" in g["langfuse.observation.input"]
    assert "judgements" in g["langfuse.observation.output"]
    # the conversation's messages in Langfuse's roles: the rules and state, the course, the history
    conv = json.loads(spans_of(gens, "conversation")[0].attributes["langfuse.observation.input"])
    assert [m["role"] for m in conv] == ["system", "user", "assistant", "user"]
    assert "CURRENT STATE\n" in conv[0]["content"]


def test_langchain_roles_become_langfuses():
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
    msgs = [SystemMessage("s"), HumanMessage("h"), AIMessage("a"), ToolMessage("t", tool_call_id="1"),
            ("user", "u")]
    assert [m["role"] for m in tracing._as_messages(msgs)] == ["system", "user", "assistant", "tool", "user"]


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


# --- part 4: tool calls as spans, with the linker's own log --------------------------

def test_each_tool_call_is_a_span_with_args_result_size_and_the_linkers_work(recorded):
    import asyncio
    import json

    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from test_assistant import FAKE_ESCO, SECTIONS, Agent, Judge, call

    from esco_agent import linker_use
    from esco_agent.assistant import Esco, build_assistant

    async def link(text, k):              # the fake linker, reporting as link_text does
        linker_use.record({"requested": "course_lines_rerank", "profile": "course_lines_rerank",
                           "rerank": "ok", "rerank_s": 1.25, "gpu_s": 1.0, "fallback": None})
        return await FAKE_ESCO.link(text, k)
    esco = Esco(link, FAKE_ESCO.search_occupations, FAKE_ESCO.get_occupation_skills)
    agent = Agent(call("update_skill_list", accept=[1]), AIMessage("."),
                  call("find_skills", topic="operating systems"), AIMessage("."),
                  call("find_occupations"), AIMessage("."),
                  call("check_occupation_gap", occupation=1), AIMessage("."),
                  call("find_skills"), AIMessage("."))         # no topic: the tool says so
    graph = build_assistant(esco, agent, Judge(), InMemorySaver())

    async def go():
        cfg = {"configurable": {"thread_id": "t"}}
        for i, msg in enumerate([None, "keep 1", "anything on OS?", "jobs?", "gap?", "search"]):
            linker_use.start("course_lines_rerank")
            with tracing.turn("first turn" if msg is None else "chat turn", session_id="s", user_id="u",
                              tags=[], metadata={}):
                inp = ({"sections": SECTIONS, "language": "en", "messages": [HumanMessage("course")]}
                       if msg is None else {"messages": [HumanMessage(msg)]})
                await graph.ainvoke(inp, {**cfg, "callbacks": tracing.callbacks()})
    asyncio.run(go())
    spans = recorded()
    by_id = {sp.context.span_id: sp for sp in spans}
    parent = lambda sp: by_id[sp.parent.span_id] if sp.parent else None
    tools = [sp for sp in spans if sp.attributes.get("langfuse.observation.type") == "tool"
             and parent(sp).name == "tools"]
    assert sorted(sp.name for sp in tools) == ["check_occupation_gap", "find_occupations", "find_skills",
                                               "find_skills", "update_skill_list"]
    attr = lambda sp, k: json.loads(sp.attributes[f"langfuse.observation.{k}"])
    search = next(sp for sp in tools if sp.name == "find_skills"
                  and attr(sp, "input") == {"topic": "operating systems"})
    out, meta = attr(search, "output"), {k[len("langfuse.observation.metadata."):]: v
                                         for k, v in search.attributes.items()
                                         if k.startswith("langfuse.observation.metadata.")}
    assert out["chars"] > 0 and "supported_by_course_text" in out
    assert json.loads(meta["linker_calls"]) == 1 and json.loads(meta["rerank_s"]) == 1.25
    assert json.loads(meta["profiles"]) == {"course_lines_rerank": 1}
    # the judge call that search made nests under the tool's span
    assert any(sp.name == "judge" and parent(sp) is search for sp in spans)
    # a tool that refused its call is a warning, with the error
    bad = next(sp for sp in tools if sp.name == "find_skills" and sp is not search)
    assert bad.attributes["langfuse.observation.level"] == "WARNING"
    assert "topic is empty" in attr(bad, "output")["error"]
    # the first turn's candidate search: under its node, with the linker's work
    cand = next(sp for sp in spans if sp.name == "candidate search")
    assert parent(cand).name == "first_turn"
    assert attr(cand, "output")["candidates"] > 0
    assert json.loads(cand.attributes["langfuse.observation.metadata.linker_calls"]) == 2   # whole text + 1 phrase


def test_linker_summary_counts_profiles_outcomes_times_and_fallbacks():
    calls = [{"profile": "course_lines_rerank", "rerank": "ok", "rerank_s": 1.2, "gpu_s": 1.0, "fallback": None},
             {"profile": "default", "rerank": "timeout", "rerank_s": 10.0, "gpu_s": None,
              "fallback": "reranker timeout"},
             {"profile": "course_lines", "rerank": None, "rerank_s": None, "gpu_s": None, "fallback": None}]
    assert tracing.linker_summary(calls) == {
        "linker_calls": 3, "profiles": {"course_lines_rerank": 1, "default": 1, "course_lines": 1},
        "rerank": {"ok": 1, "timeout": 1}, "rerank_s": 11.2, "gpu_s": 1.0, "fallbacks": ["reranker timeout"]}
    assert tracing.linker_summary([]) == {"linker_calls": 0}


def test_tool_arguments_are_summarised():
    long = "x" * 200
    assert tracing.summarise_args({"topic": "OS", "edited_text": long, "accept": [1, 2, 3, 4], "change": 2}) == {
        "topic": "OS", "edited_text": "x" * 80 + "…", "accept": {"n": 4, "first": ["1", "2", "3"]}, "change": 2}


def test_two_sessions_at_once_each_tool_span_gets_only_its_own_linker_calls(recorded):
    """linker_use's call log is a context variable set by start() in each turn's own task
    (as Sessions does), so two turns running at the same time keep separate logs, and
    each tool span summarises only its own session's link_text calls."""
    import asyncio
    import json

    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from test_assistant import FAKE_ESCO, SECTIONS, Agent, Judge, call

    from esco_agent import linker_use
    from esco_agent.assistant import Esco, build_assistant

    async def link(text, k):     # reports the session's own profile; yields so the turns interleave
        await asyncio.sleep(0.01)
        linker_use.record({"requested": linker_use.profile(), "profile": linker_use.profile(),
                           "rerank": None, "rerank_s": None, "gpu_s": None, "fallback": None})
        await asyncio.sleep(0.01)
        return await FAKE_ESCO.link(text, k)
    esco = Esco(link, FAKE_ESCO.search_occupations, FAKE_ESCO.get_occupation_skills)

    def graph():
        agent = Agent(call("find_skills", topic="operating systems"), AIMessage("."))
        return build_assistant(esco, agent, Judge(), InMemorySaver())

    async def session(name, profile):
        g, cfg = graph(), {"configurable": {"thread_id": name}}
        for msg in (None, "anything on OS?"):
            async def turn():
                linker_use.start(profile)           # as Sessions._run does, inside the task
                with tracing.turn("chat turn", session_id=name, user_id=name, tags=[], metadata={}):
                    inp = ({"sections": SECTIONS, "language": "en", "messages": [HumanMessage("course")]}
                           if msg is None else {"messages": [HumanMessage(msg)]})
                    await g.ainvoke(inp, {**cfg, "callbacks": tracing.callbacks()})
                return list(linker_use.calls())
            log = await asyncio.create_task(turn())  # each turn its own task, as in the app
        return log

    async def both():
        return await asyncio.gather(session("A", "default"), session("B", "course_lines_rerank"))
    log_a, log_b = asyncio.run(both())
    assert {c["profile"] for c in log_a} == {"default"} and {c["profile"] for c in log_b} == {"course_lines_rerank"}

    spans = recorded()
    session_of = {sp.context.trace_id: sp.attributes["session.id"] for sp in spans if sp.parent is None}
    searches = [sp for sp in spans if sp.name == "find_skills"]
    assert sorted(session_of[sp.context.trace_id] for sp in searches) == ["A", "B"]
    for sp in searches:
        own = {"A": "default", "B": "course_lines_rerank"}[session_of[sp.context.trace_id]]
        meta = lambda k: json.loads(sp.attributes[f"langfuse.observation.metadata.{k}"])
        assert meta("profiles") == {own: 1} and meta("linker_calls") == 1     # its one search, nothing of the other


# --- part 5: scores --------------------------------------------------------------------

@pytest.fixture
def scores(recorded):
    """The scores the client was asked to send (recorded keeps them instead of sending)."""
    return recorded.scores


def test_each_reply_gets_a_grounding_score_and_each_turn_timeout_and_linker_scores(scores, tmp_path):
    import asyncio

    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from test_assistant import FAKE_ESCO, Agent, Judge
    from test_web import begin, client

    from esco_agent.assistant import build_assistant

    class Slow(Agent):                    # the model times out once in the last turn, then answers
        timed_out = False

        async def ainvoke(self, messages):
            if len(self.replies) == 1 and not self.timed_out:
                self.timed_out = True
                raise asyncio.TimeoutError()
            return await super().ainvoke(messages)
    agent = Slow(AIMessage("A número 1 está na lista."),
                 AIMessage('O texto diz "Students design compilers for robots in space."'),
                 AIMessage("Feito."))
    c, sessions = client(tmp_path)
    sessions._graph = build_assistant(FAKE_ESCO, agent, Judge(), InMemorySaver())
    sid, _ = begin(c)
    traces = [sessions.sessions[sid]["trace_id"]]                    # the first turn
    for text in ("e a 1?", "mostra-me", "ok"):
        c.post("/api/message", json={"session": sid, "text": text})
        traces.append(sessions.sessions[sid]["trace_id"])
    assert len(set(traces)) == 4
    by = lambda name: [(s["trace_id"], s["value"], s.get("comment")) for s in scores if s["name"] == name]
    # grounding: chat replies only (the first answer is grounded by construction)
    assert by("grounded") == [(traces[1], 1, "no issues"), (traces[2], 0, "quote_not_found"),
                              (traces[3], 1, "no issues")]
    assert all(s["data_type"] == "BOOLEAN" for s in scores if s["name"] == "grounded")
    # every turn: its timeouts and whether its linker ran degraded
    assert [(t, v) for t, v, _ in by("llm_timeouts")] == [(traces[0], 0), (traces[1], 0), (traces[2], 0), (traces[3], 1)]
    assert by("llm_timeouts")[3][2] == "conversation: retried"
    assert [v for _, v, _ in by("linker_degraded")] == [0, 0, 0, 0]


def test_a_turn_whose_linker_fell_back_scores_degraded(scores):
    from esco_agent import linker_use
    choice = {"requested": "course_lines_rerank", "profile": "course_lines_rerank", "chosen_by": "server",
              "override_refused": None}
    calls = [{"requested": "course_lines_rerank", "profile": "default", "fallback": "reranker timeout",
              "rerank": "timeout", "rerank_s": 10.0, "gpu_s": None, "whole_text": False}]
    tracing.score_turn("t1", [], linker_use.summary(choice, calls, []))
    deg = next(s for s in scores if s["name"] == "linker_degraded")
    assert (deg["trace_id"], deg["value"], deg["comment"]) == ("t1", 1, "reranker timeout")


def test_no_scores_without_a_trace_or_with_tracing_off(clean_env):
    sent = []

    class Spy:
        def create_score(self, **kw):
            sent.append(kw)
    tracing.score_grounding("t1", [])                      # tracing off: nothing
    clean_env.setattr(tracing, "client", lambda: Spy())
    tracing.score_grounding(None, [])                      # on, but no trace: nothing
    assert sent == []


# --- part 6: sending after each turn and on exit -----------------------------------------

def test_flush_after_a_turn_runs_in_a_thread_and_does_not_hold_up_the_caller(recorded, clean_env):
    import asyncio
    import threading
    import time
    started, release = threading.Event(), threading.Event()

    def slow_flush():                  # Langfuse taking its time
        started.set()
        release.wait(5)
    clean_env.setattr(tracing._client, "flush", slow_flush)
    clean_env.setattr(tracing, "_flushing", None)

    async def go():
        t0 = time.monotonic()
        tracing.flush_soon()
        tracing.flush_soon()           # one at a time: the second does nothing
        waited = time.monotonic() - t0
        await asyncio.to_thread(started.wait, 5)
        first = tracing._flushing
        release.set()
        await asyncio.to_thread(first.join, 5)
        return waited
    assert asyncio.run(go()) < 0.05            # returned at once, though the flush took longer
    clean_env.setattr(tracing, "_flushing", None)


def test_the_app_flushes_after_each_turn_and_shuts_tracing_down_on_exit(recorded, clean_env, tmp_path):
    import time

    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage
    from test_web import begin, client
    flushed, shut = [], []
    clean_env.setattr(tracing._client, "flush", lambda: flushed.append(1))
    clean_env.setattr(tracing._client, "shutdown", lambda: shut.append(1))
    clean_env.setattr(tracing, "_flushing", None)
    _, sessions = client(tmp_path, AIMessage("Mantive."))
    from esco_agent.web.app import create_app
    with TestClient(create_app(sessions)) as c:
        sid, _ = begin(c)
        for _ in range(100):           # the flush runs in a worker thread after the reply
            if flushed:
                break
            time.sleep(0.01)
        assert flushed and not shut
    assert shut == [1]                 # on exit


def test_with_tracing_off_exit_makes_no_client(clean_env, tmp_path):
    from fastapi.testclient import TestClient
    from langchain_core.messages import AIMessage
    from test_web import begin, client

    from esco_agent.web.app import create_app
    _, sessions = client(tmp_path, AIMessage("Mantive."))
    with TestClient(create_app(sessions)) as c:
        begin(c)
    assert tracing._client is None


def test_a_streamed_generation_records_when_its_first_piece_reached_the_page(recorded):
    """Time to first token (3 Dec audit, finding 5): the completion start is the first
    piece the app streamed (llm_calls.shown); a call in one piece has none."""
    import asyncio
    import json
    from datetime import datetime

    from langchain_core.messages import AIMessage

    from esco_agent import llm_calls

    class Streams:
        async def ainvoke(self, messages):
            await asyncio.sleep(0.05)
            llm_calls.shown("")            # a tool call's first piece: no text, but the model started
            llm_calls.shown("Hello")
            await asyncio.sleep(0.05)
            return AIMessage("Hello there")

    async def turn():
        llm_calls.start()
        await llm_calls.call(Streams(), [("user", "hi")], "conversation", streamed=True)
        await llm_calls.call(Streams(), [("user", "hi")], "judge")
    asyncio.run(turn())
    gens = {sp.name: sp for sp in recorded()
            if sp.attributes.get("langfuse.observation.type") == "generation"}
    first = gens["conversation"].attributes["langfuse.observation.completion_start_time"]
    at = datetime.fromisoformat(json.loads(first)).timestamp() * 1e9
    span = gens["conversation"]
    assert span.start_time + 0.04e9 < at < span.end_time - 0.04e9
    assert "langfuse.observation.completion_start_time" not in gens["judge"].attributes


# --- part 7: a tracing failure never reaches a session -----------------------------------

def talk(tmp_path):
    """A first turn and a chat turn; the session file they leave."""
    import json

    from langchain_core.messages import AIMessage
    from test_web import begin, client
    c, sessions = client(tmp_path, AIMessage("Mantive."))
    sid, _ = begin(c)
    r = c.post("/api/message", json={"session": sid, "text": "ok"})
    assert r.status_code == 200 and r.json()["new"][-1]["content"] == "Mantive."
    return json.loads(sessions.sessions[sid]["path"].read_text(encoding="utf-8")), c


def test_the_session_file_lists_its_traces_and_only_with_tracing_on(recorded, clean_env, tmp_path):
    d, _ = talk(tmp_path / "on")
    roots = {format(sp.context.trace_id, "032x"): sp.attributes for sp in recorded() if sp.parent is None}
    assert set(d["traces"]) == set(roots) and len(d["traces"]) == 2
    assert {(a["session.id"], a["user.id"]) for a in roots.values()} == {(d["session"], d["participant"])}
    everything = str([dict(sp.attributes) for sp in recorded()]).lower()
    assert "teacher@ua.pt" not in everything
    clean_env.delenv("LANGFUSE_TRACING")
    assert "traces" not in talk(tmp_path / "off")[0]


@pytest.mark.parametrize("broken", ["the client", "opening a span", "closing a span", "writing a span", "scores", "the handler"])
def test_a_failure_in_tracing_never_reaches_the_session(recorded, clean_env, tmp_path, broken):
    def fail(*a, **k):
        raise RuntimeError("tracing is broken")
    from langfuse._client import span as spans
    if broken == "the client":
        import langfuse
        clean_env.setattr(tracing, "_client", None)
        clean_env.setattr(tracing, "_broken", False)
        clean_env.setattr(langfuse, "Langfuse", fail)
    elif broken == "opening a span":
        clean_env.setattr(tracing._client, "start_as_current_observation", fail)
        clean_env.setattr(tracing._client, "start_observation", fail)
    elif broken == "closing a span":
        clean_env.setattr(spans.LangfuseObservationWrapper, "end", fail)
    elif broken == "writing a span":
        for name in ("LangfuseSpan", "LangfuseGeneration", "LangfuseTool", "LangfuseRetriever", "LangfuseObservationWrapper"):
            clean_env.setattr(getattr(spans, name), "update", fail, raising=False)
    elif broken == "scores":
        clean_env.setattr(tracing._client, "create_score", fail)
    else:
        import langfuse.langchain
        clean_env.setattr(langfuse.langchain.CallbackHandler, "__init__", fail)
    d, c = talk(tmp_path)
    assert d["agent"]["skills"] is not None and d["first_turn"] == [] or d["first_turn"][-1]["event"] == "ok"
    if broken == "the client":
        assert "failed" in tracing.status()


def test_the_work_inside_a_broken_trace_keeps_its_own_error(recorded, clean_env):
    def fail(*a, **k):
        raise RuntimeError("tracing is broken")
    for open_fails in (False, True):
        if open_fails:
            clean_env.setattr(tracing._client, "start_as_current_observation", fail)
        with pytest.raises(ValueError, match="the work's"):
            with tracing.turn("t", session_id="s", user_id="u", tags=[], metadata={}) as root:
                assert (root is None) == open_fails
                raise ValueError("the work's")


def test_langfuse_out_of_reach_holds_up_neither_the_turn_nor_the_exit(clean_env, tmp_path):
    """A server that accepts the connection and never answers, the slowest way to be down. In a process of its
    own, with the real exporter: the turns take no longer, and the process ends within the exit's limit."""
    import socket
    import time
    from pathlib import Path
    pytest.importorskip("langfuse")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(50)
        code = ("import sys, time, pathlib; sys.path.insert(0, 'tests')\n"
                "from fastapi.testclient import TestClient\n"
                "from langchain_core.messages import AIMessage\n"
                "from test_web import begin, client\n"
                "from esco_agent import tracing\n"
                "from esco_agent.web.app import create_app\n"
                "_, sessions = client(pathlib.Path(sys.argv[1]), *[AIMessage('Mantive.') for _ in range(3)])\n"
                "with TestClient(create_app(sessions)) as c:\n"
                "    assert tracing.status() == 'on'\n"
                "    t = time.monotonic()\n"
                "    sid, _ = begin(c)\n"
                "    for _ in range(3):\n"
                "        assert c.post('/api/message', json={'session': sid, 'text': 'ok'}).json()['new'][-1]['content'] == 'Mantive.'\n"
                "    print(time.monotonic() - t)\n")
        import os
        env = {**os.environ, "LANGFUSE_TRACING": "1", "LANGFUSE_PUBLIC_KEY": "pk-test", "LANGFUSE_SECRET_KEY": "sk-test",
               "LANGFUSE_HOST": f"http://127.0.0.1:{s.getsockname()[1]}"}
        t0 = time.monotonic()
        out = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=Path(__file__).parent.parent, env=env,
                             capture_output=True, text=True, timeout=60)
        total = time.monotonic() - t0
    assert out.returncode == 0, out.stderr[-3000:]
    assert float(out.stdout.split()[-1]) < 3
    assert tracing.EXIT_S <= total < 25
