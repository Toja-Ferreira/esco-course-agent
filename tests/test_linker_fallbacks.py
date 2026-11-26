"""The new linker must never fail a request: every fallback path of the profiles,
the health endpoint, and three concurrent first turns on course_lines_rerank
with the reranker's latency mocked at 1.5 s per phrase. No data, models or GPU."""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from test_assistant import SECTIONS, Agent, Judge, get_occupation_skills, search_occupations

from esco_agent import linker_use
from esco_agent.assistant import Esco, build_assistant
from esco_agent.suggest import gather_candidates
from esco_agent.web.app import Sessions, create_app
from esco_core.linker import SkillHit, SkillLinker
from esco_mcp import linker_runtime, server
from esco_mcp.linker_runtime import LinkerRuntime

URI = "http://data.europa.eu/esco/skill/"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for v in ("LINKER_TESTER_ROLES", "LINKER_RERANK_CALL_TIMEOUT_S", "LINKER_RERANK_TURN_BUDGET_S",
              "LINKER_RERANKER_PATH", "LINKER_NAMES_INDEX"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("LINKER_PROFILE", "course_lines_rerank")


class FakeLinker:
    """Like SkillLinker: ranked() is the first stage, rerank() the GPU step
    (reverses the top `depth`, after `latency` seconds), hits() the output."""

    def __init__(self, latency=0.0, names_fail=None, reranker_fail=None, score_fail=None):
        self.latency, self.names_fail, self.reranker_fail, self.score_fail = (
            latency, names_fail, reranker_fail, score_fail)
        self.loaded = []
        self.reranked = 0

    def load_names(self, path=None):
        if self.names_fail:
            raise self.names_fail
        self.loaded.append("names")

    def load_reranker(self, device="cuda:0", path=None):
        if self.reranker_fail:
            raise self.reranker_fail
        self.loaded.append("reranker")

    def ranked(self, text, profile):
        return [(f"{URI}{text[:8]}-{i}", 1.0 - i / 100) for i in range(60)]

    def rerank(self, text, ranked, depth):
        time.sleep(self.latency)
        if self.score_fail:
            raise self.score_fail
        self.reranked += 1
        head = list(reversed(ranked[:depth]))
        return [(u, 0.9) for u, _ in head] + ranked[depth:]

    def hits(self, ranked, k):
        return [SkillHit(u, u.rsplit("/", 1)[-1], "knowledge", s) for u, s in ranked[:k]]


def gpu_ok(monkeypatch):
    monkeypatch.setattr(linker_runtime, "reranker_preflight", lambda device, mib: None)


def link(rt, text="design databases", profile=None, budget=None, k=3):
    return asyncio.run(rt.link(text, k, profile, budget))


# --- startup decisions --------------------------------------------------------

def test_no_gpu_turns_the_reranker_off_and_rerank_runs_as_course_lines(monkeypatch):
    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    fake = FakeLinker()
    rt = LinkerRuntime(fake).load()
    assert "no CUDA GPU" in rt.unavailable["reranker"] and fake.loaded == ["names"]
    status = rt.status()
    assert status["active_profile"] == "course_lines" and "reranker unavailable" in status["fallback_reason"]
    hits, info = link(rt)
    assert (info["profile"], info["rerank"]) == ("course_lines", None) and "no CUDA" in info["fallback"]
    assert len(hits) == 3 and fake.reranked == 0


def test_no_gpu_and_no_names_index_runs_as_default(monkeypatch):
    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    rt = LinkerRuntime(FakeLinker(names_fail=FileNotFoundError("no names index"))).load()
    assert rt.runs_as("course_lines_rerank")[0] == "default"
    assert rt.status()["active_profile"] == "default"


def test_memory_guard_refuses_a_busy_gpu_before_loading(monkeypatch):
    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "device_count", lambda: 1)
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda i: (2 * 2**30, 10 * 2**30))
    fake = FakeLinker()
    rt = LinkerRuntime(fake).load()
    assert "MiB free" in rt.unavailable["reranker"] and "reranker" not in fake.loaded


def test_missing_weights_never_stop_startup_and_requests_fall_back(monkeypatch, tmp_path):
    """The real reranker load, pointed at a directory with no weights."""
    gpu_ok(monkeypatch)
    monkeypatch.setenv("LINKER_RERANKER_PATH", str(tmp_path / "no-weights-here"))
    fake = FakeLinker()
    fake.load_reranker = lambda device, path: SkillLinker.load_reranker(fake, "cpu", path)
    rt = LinkerRuntime(fake).load()                    # does not raise
    assert "reranker" in rt.unavailable
    hits, info = link(rt)
    assert info["profile"] == "course_lines" and len(hits) == 3


def test_a_cuda_error_or_oom_while_loading_turns_the_reranker_off(monkeypatch):
    gpu_ok(monkeypatch)
    for exc in (RuntimeError("CUDA error: an illegal memory access"),
                MemoryError("CUDA out of memory")):
        rt = LinkerRuntime(FakeLinker(reranker_fail=exc)).load()
        assert type(exc).__name__ in rt.unavailable["reranker"]
        assert rt.runs_as("course_lines_rerank")[0] == "course_lines"


def test_reranker_is_not_loaded_unless_some_setting_makes_it_usable(monkeypatch):
    gpu_ok(monkeypatch)
    monkeypatch.setenv("LINKER_PROFILE", "course_lines")
    fake = FakeLinker()
    LinkerRuntime(fake).load()
    assert fake.loaded == ["names"]


# --- per call -------------------------------------------------------------------

def test_reranker_reorders_when_it_answers_in_time(monkeypatch):
    gpu_ok(monkeypatch)
    rt = LinkerRuntime(FakeLinker()).load()
    hits, info = link(rt)
    assert info["rerank"] == "ok" and hits[0].uri.endswith("-49")    # top 50 reversed


def test_per_call_timeout_returns_the_fused_order(monkeypatch):
    gpu_ok(monkeypatch)
    monkeypatch.setenv("LINKER_RERANK_CALL_TIMEOUT_S", "0.1")
    rt = LinkerRuntime(FakeLinker(latency=0.5)).load()
    hits, info = link(rt)
    assert info["rerank"] == "timeout" and hits[0].uri.endswith("-0")  # first-stage order
    assert rt.status()["counters"]["rerank_timeout"] == 1


def test_first_turn_limit_returns_the_fused_order(monkeypatch):
    gpu_ok(monkeypatch)
    fake = FakeLinker(latency=0.5)
    rt = LinkerRuntime(fake).load()
    _, spent = link(rt, budget=0.0)
    assert (spent["rerank"], spent["rerank_s"]) == ("turn_limit", 0.0) and fake.reranked == 0
    hits, short = link(rt, budget=0.1)                 # less left than the reranker needs
    assert short["rerank"] == "turn_limit" and hits[0].uri.endswith("-0")
    assert rt.status()["counters"]["rerank_turn_limit"] == 2


def test_a_failure_while_scoring_returns_the_fused_order(monkeypatch):
    gpu_ok(monkeypatch)
    rt = LinkerRuntime(FakeLinker(score_fail=RuntimeError("CUDA error"))).load()
    hits, info = link(rt)
    assert info["rerank"] == "error" and "CUDA error" in info["rerank_error"] and len(hits) == 3


def test_first_turn_sets_the_reranking_budget_and_spends_it():
    seen = []

    async def budget_link(text, k):
        seen.append(linker_use.budget())
        linker_use.record({"profile": "course_lines_rerank", "rerank": "ok", "rerank_s": 2.0})
        return []

    async def go():
        esco = Esco(budget_link, search_occupations, get_occupation_skills)
        graph = build_assistant(esco, Agent(), Judge(), InMemorySaver())
        linker_use.start("course_lines_rerank")
        await graph.ainvoke({"sections": SECTIONS, "language": "en",
                             "messages": [HumanMessage("course")]}, {"configurable": {"thread_id": "t"}})
        return linker_use.budget()

    after = asyncio.run(go())
    assert seen[0] == 60.0 and seen[1] == 58.0 and after is None   # spent per call, cleared after


# --- health ------------------------------------------------------------------------

def test_health_reports_the_active_profile_and_fallback_reason(tmp_path, monkeypatch):
    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    rt = LinkerRuntime(FakeLinker()).load()

    async def status():
        return rt.status()

    sessions = Sessions(graph=object(), model="m", results_dir=str(tmp_path))
    sessions.esco = Esco(None, None, None, status)
    r = TestClient(create_app(sessions)).get("/api/health")
    assert r.status_code == 200
    linker = r.json()["linker"]
    assert linker["server_profile"] == "course_lines_rerank" and linker["active_profile"] == "course_lines"
    assert "no CUDA GPU" in linker["fallback_reason"]


# --- three teachers at once ---------------------------------------------------------

def test_three_concurrent_first_turns_on_the_rerank_profile(monkeypatch, capsys):
    """Each first turn: the whole course text plus 25 search phrases, through the
    MCP tool, the GPU queue and the agent's budget. The mocked reranker takes
    1.5 s per phrase; all three share one GPU queue."""
    gpu_ok(monkeypatch)
    fake = FakeLinker(latency=1.5)
    monkeypatch.setattr(server, "_state", {"linker": fake, "runtime": LinkerRuntime(fake).load()})
    server._ready.set()

    async def mcp_link(text, k):     # what esco_from_mcp does, without the stdio hop
        call = {"text": text, "k": k, "profile": linker_use.profile()}
        if linker_use.budget() is not None:
            call["rerank_budget_s"] = linker_use.budget()
        out = await server.link_text(**call)
        linker_use.record(out["linker"])
        return [{"id": s["id"], "label": s["label"], "score": s["score"]} for s in out["skills"]]

    async def first_turn(n):
        calls = linker_use.start("course_lines_rerank")
        linker_use.set_budget(linker_use.turn_budget_s())
        queries = [f"session {n} phrase {i:02d}" for i in range(25)]
        t0 = time.monotonic()
        await gather_candidates(mcp_link, SECTIONS, queries)
        return {"session": n, "elapsed_s": round(time.monotonic() - t0, 1), "phrases": len(calls),
                "reranked": sum(c["rerank"] == "ok" for c in calls),
                "fell_back_at_60s": sum(c["rerank"] == "turn_limit" for c in calls),
                "per_call_timeouts": sum(c["rerank"] == "timeout" for c in calls)}

    async def go():
        return await asyncio.gather(*(first_turn(n) for n in (1, 2, 3)))

    results = asyncio.run(go())
    with capsys.disabled():
        print("\nthree concurrent first turns, reranker mocked at 1.5 s per phrase:")
        for r in results:
            print(f"  session {r['session']}: {r['elapsed_s']} s, {r['phrases']} phrases, "
                  f"{r['reranked']} reranked, {r['fell_back_at_60s']} fell back at the 60 s limit, "
                  f"{r['per_call_timeouts']} per-call timeouts")
    for r in results:
        assert r["phrases"] == 26 and r["reranked"] + r["fell_back_at_60s"] + r["per_call_timeouts"] == 26
        assert r["elapsed_s"] < 60 + 10 + 5      # the budget, one call's limit, slack
        assert r["fell_back_at_60s"] > 0         # 3 x 26 x 1.5 s of GPU work cannot fit in 60 s
