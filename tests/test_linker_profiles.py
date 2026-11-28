"""Linker profiles in the agent: the per-session choice (backend role check),
what the session log records, which resources the MCP server loads, and how a
call falls back when a profile's resources are missing. No data or models."""

import asyncio
import json
import logging

import pytest
from test_web import begin, client, saved

from esco_agent import linker_use
from esco_agent.assistant import esco_from_mcp
from esco_core import linker_settings
from esco_core.linker import PROFILES, needs
from esco_mcp import server


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("LINKER_PROFILE", raising=False)
    monkeypatch.delenv("LINKER_TESTER_ROLES", raising=False)


# --- settings and the per-session choice -------------------------------------

def test_server_profile_defaults_to_default_and_rejects_unknown(monkeypatch):
    assert linker_settings.server_profile() == ("default", None)
    monkeypatch.setenv("LINKER_PROFILE", "course_lines")
    assert linker_settings.server_profile() == ("course_lines", None)
    monkeypatch.setenv("LINKER_PROFILE", "fast")
    profile, warning = linker_settings.server_profile()
    assert profile == "default" and "fast" in warning


def test_empty_tester_roles_means_no_override():
    c = linker_settings.choose("course_lines_rerank", "administrator")
    assert (c["profile"], c["chosen_by"]) == ("default", "server")
    assert c["requested"] == "course_lines_rerank" and c["override_refused"] == "LINKER_TESTER_ROLES is empty"


def test_tester_override_is_honoured_for_a_listed_role_only(monkeypatch):
    monkeypatch.setenv("LINKER_TESTER_ROLES", "esco_test, administrator")
    ok = linker_settings.choose("course_lines", "esco_test")
    assert (ok["profile"], ok["chosen_by"], ok["override_refused"]) == ("course_lines", "tester override", None)
    no = linker_settings.choose("course_lines", "teacher")
    assert (no["profile"], no["chosen_by"]) == ("default", "server") and "teacher" in no["override_refused"]
    assert linker_settings.choose("course_lines", None)["profile"] == "default"   # no POF login
    assert "unknown" in linker_settings.choose("turbo", "esco_test")["override_refused"]


def test_no_parameter_uses_the_server_profile(monkeypatch):
    monkeypatch.setenv("LINKER_PROFILE", "course_lines")
    c = linker_settings.choose(None, "esco_test")
    assert c == {"requested": "course_lines", "profile": "course_lines", "chosen_by": "server",
                 "override_refused": None}


def test_reranker_is_loaded_only_when_some_setting_makes_it_usable(monkeypatch):
    assert linker_settings.resources_needed() == set()            # default: nothing extra
    monkeypatch.setenv("LINKER_PROFILE", "course_lines")
    assert linker_settings.resources_needed() == {"names"}
    monkeypatch.setenv("LINKER_PROFILE", "course_lines_rerank")   # + its fallback, course_lines
    assert linker_settings.resources_needed() == {"names", "reranker"}
    monkeypatch.setenv("LINKER_PROFILE", "default")
    monkeypatch.setenv("LINKER_TESTER_ROLES", "esco_test")       # testers may pick any profile
    assert linker_settings.resources_needed() == {"names", "reranker"}


def test_profiles_mirror_the_linker():
    assert PROFILES["course_lines"] == {"bm25_weight": 0.2, "name_weight": 0.4}
    assert PROFILES["course_lines_rerank"] == {"bm25_weight": 0.1, "cross_rerank": "qwen3-4b",
                                               "cross_depth": 50}
    assert needs("default") == set()


# --- the web session ------------------------------------------------------------

def _pof_session(sessions, role, linker):
    return sessions.create("t@ua.pt", "pt", "programar em C", True, "pof", role, "", None, linker)


def test_tester_session_records_the_override(tmp_path, monkeypatch):
    monkeypatch.setenv("LINKER_TESTER_ROLES", "esco_test")
    _, sessions = client(tmp_path)
    sid = _pof_session(sessions, "esco_test", "course_lines")["session"]
    log = saved(sessions, sid)["linker"]
    assert (log["requested"], log["profile"], log["chosen_by"]) == ("course_lines", "course_lines",
                                                                    "tester override")


def test_non_tester_override_is_ignored_and_logged(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("LINKER_TESTER_ROLES", "esco_test")
    _, sessions = client(tmp_path)
    with caplog.at_level(logging.WARNING, logger="esco_agent.web"):
        sid = _pof_session(sessions, "teacher", "course_lines_rerank")["session"]
    log = saved(sessions, sid)["linker"]
    assert (log["profile"], log["chosen_by"]) == ("default", "server")
    assert "teacher" in log["override_refused"]
    assert "ignored" in caplog.text


def test_override_needs_a_pof_login_whatever_the_page_sends(tmp_path, monkeypatch):
    """The role comes from the backend's POF check; a typed or UA login never overrides."""
    monkeypatch.setenv("LINKER_TESTER_ROLES", "esco_test")
    c, sessions = client(tmp_path)
    r = c.post("/api/session", json={"email": "t@ua.pt", "language": "pt", "expected": "programar em C",
                                     "linker": "course_lines"})
    assert r.status_code == 200
    log = saved(sessions, r.json()["session"])["linker"]
    assert log["profile"] == "default" and log["override_refused"]


def test_ordinary_session_logs_the_server_profile_and_no_calls(tmp_path):
    c, sessions = client(tmp_path)
    sid, _ = begin(c)
    log = saved(sessions, sid)["linker"]
    assert (log["requested"], log["profile"], log["chosen_by"]) == ("default", "default", "server")
    assert log["override_refused"] is None and log["degraded"] is False


# --- per call: the MCP tool and the agent's wrapper -----------------------------

def test_summary_marks_degraded_sessions():
    choice = {"requested": "course_lines_rerank", "profile": "course_lines_rerank",
              "chosen_by": "tester override", "override_refused": None}
    calls = [{"profile": "course_lines_rerank", "fallback": None},
             {"profile": "default", "fallback": "reranker unavailable: no GPU"}]
    s = linker_use.summary(choice, calls)
    assert s["degraded"] and s["fallback_reason"] == "reranker unavailable: no GPU"
    assert s["active"] == ["course_lines_rerank", "default"] and s["calls_with_fallback"] == 1
    assert linker_use.summary(choice, calls[:1])["degraded"] is False


class FakeLinker:
    """ranked/rerank/hits like esco_core.SkillLinker, without data or models."""
    def __init__(self):
        self.profiles = []

    def ranked(self, text, profile):
        self.profiles.append(profile)
        return [("http://data.europa.eu/esco/skill/x", 0.5)]

    def hits(self, ranked, k):
        from esco_core.linker import SkillHit
        return [SkillHit(u, "x", "knowledge", s) for u, s in ranked[:k]]


@pytest.fixture
def fake_server(monkeypatch):
    from esco_mcp.linker_runtime import LinkerRuntime
    linker = FakeLinker()
    monkeypatch.setattr(server, "_state", {"linker": linker, "runtime": LinkerRuntime(linker)})
    server._ready.set()
    return linker


def link_text(**kw):
    return asyncio.run(server.link_text(**kw))


def test_link_text_runs_the_requested_profile(fake_server, monkeypatch):
    monkeypatch.setenv("LINKER_PROFILE", "course_lines")
    out = link_text(text="C programming", k=1)
    assert (out["linker"]["requested"], out["linker"]["profile"], out["linker"]["fallback"]) == (
        "course_lines", "course_lines", None)
    assert fake_server.profiles == ["course_lines"]


def test_link_text_falls_back_to_default_when_resources_failed(fake_server, monkeypatch):
    monkeypatch.setenv("LINKER_PROFILE", "course_lines")
    server._state["runtime"].unavailable["names"] = "FileNotFoundError: no names index"
    out = link_text(text="C programming", k=1)
    assert out["linker"]["profile"] == "default" and "names unavailable" in out["linker"]["fallback"]
    assert len(out["skills"]) == 1                       # the request still succeeds


def test_link_text_refuses_profiles_not_enabled_here(fake_server):
    out = link_text(text="C programming", k=1, profile="course_lines_rerank")
    assert out["linker"]["profile"] == "default" and "not enabled" in out["linker"]["fallback"]


def test_agent_passes_the_session_profile_and_records_each_call():
    asyncio.run(_agent_passes_profile())


async def _agent_passes_profile():
    seen = []

    class Tool:
        name = "link_text"

        async def ainvoke(self, args):
            seen.append(args)
            return json.dumps({"skills": [], "linker": {"requested": args.get("profile"),
                                                        "profile": "default", "fallback": "x"}})

    esco = esco_from_mcp([Tool()])
    calls = linker_use.start("course_lines")
    await esco.link("C programming", 4)
    assert seen[0]["profile"] == "course_lines"
    assert [(c["requested"], c["profile"], c["fallback"]) for c in calls] == [("course_lines", "default", "x")]


# --- the LLM's tools do not change --------------------------------------------

def test_llm_sees_the_same_mcp_tools_as_before_the_profiles():
    """graph.py (the CLI agent) binds MCP tools to its LLM: names, descriptions
    and argument schemas must equal what master's server exposes (1d79c42; the
    snapshot before was 5e3f41a, and master has since added include_descriptions
    to get_occupation_skills)."""
    from pathlib import Path

    from langchain_mcp_adapters.tools import load_mcp_tools
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client
    from test_mcp_server import SERVER

    from esco_agent.graph import llm_tools

    async def tools():
        async with stdio_client(SERVER) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await load_mcp_tools(s)

    before = json.loads((Path(__file__).parent / "reference" / "mcp_tool_schemas_1d79c42.json").read_text())
    now = {t.name: {"description": t.description, "args_schema": t.args_schema}
           for t in llm_tools(asyncio.run(tools()))}
    assert now == before


def test_web_assistant_tools_have_no_linker_tool():
    from esco_agent.assistant import TOOLS
    names = {t["function"]["name"] for t in TOOLS}
    assert not any("link" in n and "status" in n for n in names) and "linker_status" not in names


def test_a_server_profile_enables_its_fallbacks(monkeypatch):
    monkeypatch.setenv("LINKER_PROFILE", "course_lines_rerank")
    assert linker_settings.usable_profiles() == {"course_lines_rerank", "course_lines", "default"}
    monkeypatch.setenv("LINKER_PROFILE", "course_lines")
    assert linker_settings.usable_profiles() == {"course_lines", "default"}
    monkeypatch.setenv("LINKER_PROFILE", "default")
    assert linker_settings.usable_profiles() == {"default"}
