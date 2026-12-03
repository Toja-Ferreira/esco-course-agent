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
from esco_agent.suggest import course_text, gather_candidates
from esco_agent.web.app import Sessions, create_app
from esco_core.linker import SkillHit, SkillLinker
from esco_mcp import linker_runtime, server
from esco_mcp.linker_runtime import LinkerRuntime

URI = "http://data.europa.eu/esco/skill/"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for v in ("LINKER_TESTER_ROLES", "LINKER_RERANK_CALL_TIMEOUT_S", "LINKER_RERANK_TURN_BUDGET_S",
              "LINKER_RERANKER_PATH", "LINKER_NAMES_INDEX", "LINKER_RERANK_ALL_OR_NOTHING",
              "LINKER_RERANK_EST_S", "LINKER_RERANK_EST_MARGIN"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("LINKER_PROFILE", "course_lines_rerank")
    monkeypatch.setenv("LINKER_RERANK_WARMUP", "0")      # on in production; tests that need it turn it on
    linker_use._committed.clear()
    linker_use._times.clear()
    monkeypatch.setitem(linker_use._server_mean, "s", None)
    monkeypatch.setitem(linker_use._rerank_off, "why", None)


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

def test_no_gpu_turns_the_reranker_off_and_rerank_runs_as_default(monkeypatch):
    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    fake = FakeLinker()
    rt = LinkerRuntime(fake).load()
    assert "no CUDA GPU" in rt.unavailable["reranker"] and fake.loaded == ["names"]
    status = rt.status()
    assert status["active_profile"] == "default" and "reranker unavailable" in status["fallback_reason"]
    assert status["rerank_fallback_profile"] == "default"
    hits, info = link(rt)
    assert (info["profile"], info["rerank"]) == ("default", None) and "no CUDA" in info["fallback"]
    assert len(hits) == 3 and fake.reranked == 0


def test_no_gpu_and_no_names_index_runs_as_default(monkeypatch):
    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    rt = LinkerRuntime(FakeLinker(names_fail=FileNotFoundError("no names index"))).load()
    assert rt.runs_as("course_lines_rerank")[0] == "default"
    assert rt.status()["active_profile"] == "default"


def test_without_the_names_index_rerank_runs_as_default(monkeypatch):
    """Its whole-text call needs the names index (course_lines), so rerank is off too."""
    gpu_ok(monkeypatch)
    rt = LinkerRuntime(FakeLinker(names_fail=FileNotFoundError("no names index"))).load()
    assert rt.runs_as("course_lines_rerank") == ("default", "names unavailable: FileNotFoundError: no names index")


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
    assert info["profile"] == "default" and len(hits) == 3


def test_a_cuda_error_or_oom_while_loading_turns_the_reranker_off(monkeypatch):
    gpu_ok(monkeypatch)
    for exc in (RuntimeError("CUDA error: an illegal memory access"),
                MemoryError("CUDA out of memory")):
        rt = LinkerRuntime(FakeLinker(reranker_fail=exc)).load()
        assert type(exc).__name__ in rt.unavailable["reranker"]
        assert rt.runs_as("course_lines_rerank")[0] == "default"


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


class ProfileLinker(FakeLinker):
    """Its first stage says which profile it ran."""
    def ranked(self, text, profile):
        return [(f"{URI}{profile}-{i}", 1.0 - i / 100) for i in range(60)]


def test_per_call_timeout_runs_the_call_on_default(monkeypatch):
    gpu_ok(monkeypatch)
    monkeypatch.setenv("LINKER_RERANK_CALL_TIMEOUT_S", "0.1")
    rt = LinkerRuntime(ProfileLinker(latency=0.5)).load()
    hits, info = link(rt)
    assert info["rerank"] == "timeout" and hits[0].uri.endswith("default-0")   # not course_lines_rerank's
    assert (info["requested"], info["profile"], info["fallback"]) == (
        "course_lines_rerank", "default", "reranker timeout")
    assert rt.status()["counters"]["rerank_timeout"] == 1
    assert rt.status()["counters"]["rerank_to_default"] == 1


def test_first_turn_limit_runs_the_call_on_default(monkeypatch):
    gpu_ok(monkeypatch)
    fake = ProfileLinker(latency=0.5)
    rt = LinkerRuntime(fake).load()
    _, spent = link(rt, budget=0.0)
    assert (spent["rerank"], spent["rerank_s"]) == ("turn_limit", 0.0) and fake.reranked == 0
    hits, short = link(rt, budget=0.1)                 # less left than the reranker needs
    assert short["rerank"] == "turn_limit" and hits[0].uri.endswith("default-0")
    assert spent["profile"] == short["profile"] == "default"
    assert rt.status()["counters"]["rerank_turn_limit"] == 2


def test_a_failure_while_scoring_runs_the_call_on_default(monkeypatch):
    gpu_ok(monkeypatch)
    rt = LinkerRuntime(ProfileLinker(score_fail=RuntimeError("CUDA error"))).load()
    hits, info = link(rt)
    assert info["rerank"] == "error" and "CUDA error" in info["rerank_error"] and len(hits) == 3
    assert info["profile"] == "default" and hits[0].uri.endswith("default-0")


def test_a_fallback_during_a_first_turn_reruns_all_its_searches_on_default():
    """One phrase could not be reranked: the rest of the turn asks for default, and
    then every search runs again on default, so no candidate comes from another version."""
    asked = []

    async def flaky_link(text, k):
        p = linker_use.profile_for(text)
        asked.append(p)
        failed = p == "course_lines_rerank" and asked.count(p) == 1      # the first phrase
        linker_use.record({"requested": p, "profile": "default" if failed else p,
                           "fallback": "reranker timeout" if failed else None,
                           "rerank": "timeout" if failed else ("ok" if p == "course_lines_rerank" else None)})
        return []

    async def go():
        esco = Esco(flaky_link, search_occupations, get_occupation_skills)
        graph = build_assistant(esco, Agent(), Judge(), InMemorySaver())
        calls = linker_use.start("course_lines_rerank")
        await graph.ainvoke({"sections": SECTIONS, "language": "en",
                             "messages": [HumanMessage("course")]}, {"configurable": {"thread_id": "t"}})
        return calls, linker_use.turns()

    calls, turns = asyncio.run(go())
    # first pass: whole text (course_lines, part of the version), one phrase that fell back;
    # second pass: everything on default
    assert asked == ["course_lines", "course_lines_rerank", "default", "default"]
    assert turns[-1]["turn_profile"] == "default" and turns[-1]["redone"]
    assert "reranker timeout" in turns[-1]["reason"]
    choice = {"requested": "course_lines_rerank", "profile": "course_lines_rerank",
              "chosen_by": "server", "override_refused": None}
    assert linker_use.summary(choice, calls, turns)["degraded"]


def test_first_turn_sets_the_reranking_budget_and_spends_it():
    seen = []

    async def budget_link(text, k):
        seen.append(linker_use.budget())
        await asyncio.sleep(0.05)
        # rerank_s includes the wait behind the turn's other calls: not summed (a deadline)
        linker_use.record({"profile": "course_lines_rerank", "rerank": "ok", "rerank_s": 2.0})
        if seen[-1] is not None:
            seen.append(linker_use.budget())                 # after the call
        return []

    async def go():
        esco = Esco(budget_link, search_occupations, get_occupation_skills)
        graph = build_assistant(esco, Agent(), Judge(), InMemorySaver())
        linker_use.start("course_lines_rerank")
        await graph.ainvoke({"sections": SECTIONS, "language": "en",
                             "messages": [HumanMessage("course")]}, {"configurable": {"thread_id": "t"}})
        return linker_use.budget()

    after = asyncio.run(go())
    # spent as wall-clock time (calls run 4 at once), not as the sum of their rerank_s; cleared after
    assert seen[0] == pytest.approx(90.0, abs=0.02)
    during = [b for b in seen if b is not None]          # the searches' calls (not later lookups)
    # two calls of 0.05 s each with rerank_s 2.0: about 0.05 s spent, not 4 s
    assert len(during) == 4 and all(89.5 < b <= 90.0 for b in during) and min(during) < 89.96
    assert after is None
    assert linker_use._committed == {}                              # released after the searches


# --- all or nothing -----------------------------------------------------------------

def test_all_or_nothing_reranks_a_turn_that_fits_and_commits_its_phrases(monkeypatch):
    monkeypatch.setitem(linker_use._server_mean, "s", 1.5)     # 25 x 1.5 x 1.25 = 47 s <= 90 s
    linker_use.start("course_lines_rerank")
    d = linker_use.plan_rerank_turn(25, whole_text="the whole course")
    assert d["turn_profile"] == "course_lines_rerank" and d["per_phrase_s"] == 1.875
    assert linker_use.profile_for("a phrase") == "course_lines_rerank"
    assert linker_use.profile_for("the whole course") == "course_lines"   # only phrases are reranked
    assert sum(linker_use._committed.values()) == 25
    linker_use.record({"requested": "course_lines_rerank", "profile": "course_lines_rerank",
                       "rerank": "ok", "rerank_s": 1.5, "gpu_s": 1.5})
    assert sum(linker_use._committed.values()) == 24
    linker_use.end_turn()
    assert linker_use._committed == {} and linker_use.profile_for("the whole course") == "course_lines_rerank"


def test_all_or_nothing_runs_the_whole_turn_on_default_when_the_queue_is_too_long(monkeypatch):
    monkeypatch.setitem(linker_use._server_mean, "s", 1.5)
    linker_use._committed[999] = 25                    # another teacher's turn is reranking
    linker_use.start("course_lines_rerank")
    d = linker_use.plan_rerank_turn(25, whole_text="w")   # (25 + 25) x 1.875 s = 94 s > 90 s
    assert d["turn_profile"] == "default" and "94 s" in d["reason"]
    assert linker_use.profile() == "default" and 999 in linker_use._committed
    assert linker_use.profile_for("w") == "default"           # the whole text too
    linker_use.end_turn()
    assert linker_use.profile() == "course_lines_rerank"    # later turns ask for rerank again
    choice = {"requested": "course_lines_rerank", "profile": "course_lines_rerank",
              "chosen_by": "server", "override_refused": None}
    calls = [{"requested": "default", "profile": "default", "fallback": None}]
    log = linker_use.summary(choice, calls, [d])
    assert log["degraded"] and log["turns"][0]["turn_profile"] == "default" and log["active"] == "default"


def test_the_whole_text_call_on_course_lines_is_not_degraded():
    choice = {"requested": "course_lines_rerank", "profile": "course_lines_rerank",
              "chosen_by": "server", "override_refused": None}
    calls = [{"requested": "course_lines", "profile": "course_lines", "fallback": None, "whole_text": True},
             {"requested": "course_lines_rerank", "profile": "course_lines_rerank", "fallback": None,
              "rerank": "ok"}]
    turn = {"turn_profile": "course_lines_rerank"}
    log = linker_use.summary(choice, calls, [turn])
    assert log["degraded"] is False and log["active"] == "course_lines_rerank"   # one version


def test_all_or_nothing_can_be_turned_off_and_skips_other_profiles(monkeypatch):
    monkeypatch.setenv("LINKER_RERANK_ALL_OR_NOTHING", "0")
    linker_use.start("course_lines_rerank")
    assert linker_use.plan_rerank_turn(25, whole_text="w") is None
    assert linker_use.profile_for("w") == "course_lines"          # still: only phrases reranked
    monkeypatch.delenv("LINKER_RERANK_ALL_OR_NOTHING")
    linker_use.start("course_lines")
    assert linker_use.plan_rerank_turn(25, whole_text="w") is None and linker_use.profile_for("w") == "course_lines"


def test_the_estimate_uses_measured_call_times_with_a_margin():
    linker_use.start("course_lines_rerank")
    assert linker_use.per_phrase_s() == 2.0                   # no measurement at all: the stated prior
    linker_use.seed({"rerank_mean_s": 1.2})                   # the server's measurements (warm-up)
    assert linker_use.per_phrase_s() == 1.2
    for t in (3.0, 3.0, 3.0):                                 # then this process's own calls
        linker_use.record({"profile": "course_lines_rerank", "rerank": "ok", "rerank_s": 4.0, "gpu_s": t})
    assert linker_use.per_phrase_s() == 3.0                   # queue waits (rerank_s) are not counted
    assert linker_use.plan_rerank_turn(10, whole_text="w")["per_phrase_s"] == 3.75


def test_the_server_measures_reranker_calls_from_a_warm_up(monkeypatch):
    gpu_ok(monkeypatch)
    monkeypatch.setenv("LINKER_RERANK_WARMUP", "1")
    rt = LinkerRuntime(FakeLinker(latency=0.2)).load()
    assert rt.status()["rerank_measured_calls"] == 1 and 0.15 < rt.status()["rerank_mean_s"] < 0.5
    link(rt)
    assert rt.status()["rerank_measured_calls"] == 2


def test_a_failed_warm_up_turns_the_reranker_off(monkeypatch):
    gpu_ok(monkeypatch)
    monkeypatch.setenv("LINKER_RERANK_WARMUP", "1")
    rt = LinkerRuntime(FakeLinker(score_fail=RuntimeError("CUDA error"))).load()
    assert "CUDA error" in rt.unavailable["reranker"] and rt.runs_as("course_lines_rerank")[0] == "default"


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
    assert linker["server_profile"] == "course_lines_rerank" and linker["active_profile"] == "default"
    assert linker["rerank_fallback_profile"] == "default"
    assert "no CUDA GPU" in linker["fallback_reason"]


# --- three teachers at once ---------------------------------------------------------

def three_first_turns(monkeypatch, latency=1.5, n_phrases=25):
    """Each first turn: the whole course text plus 25 search phrases, through the
    MCP tool, the GPU queue and the agent's budget, as assistant.first_turn does.
    The mocked reranker takes 1.5 s per phrase; all three share one GPU queue."""
    gpu_ok(monkeypatch)
    monkeypatch.setenv("LINKER_RERANK_WARMUP", "1")          # as in production: measured 1.5 s
    fake = FakeLinker(latency=latency)
    monkeypatch.setattr(server, "_state", {"linker": fake, "runtime": LinkerRuntime(fake).load()})
    server._ready.set()

    async def mcp_link(text, k):     # what esco_from_mcp does, without the stdio hop
        call = {"text": text, "k": k, "profile": linker_use.profile_for(text)}
        if linker_use.budget() is not None:
            call["rerank_budget_s"] = linker_use.budget()
        out = await server.link_text(**call)
        linker_use.record(out["linker"])
        return [{"id": s["id"], "label": s["label"], "score": s["score"]} for s in out["skills"]]

    async def first_turn(n):
        calls = linker_use.start("course_lines_rerank")
        queries = [f"session {n} phrase {i:02d}" for i in range(n_phrases)]
        t0 = time.monotonic()
        linker_use.seed(server.linker_status())
        decision = linker_use.plan_rerank_turn(len(queries), whole_text=course_text(SECTIONS))
        linker_use.set_budget(linker_use.turn_budget_s())
        try:
            async with linker_use.gpu_turn():
                await gather_candidates(mcp_link, SECTIONS, queries)
            if linker_use.redo_on_default():
                linker_use.set_budget(None)
                await gather_candidates(mcp_link, SECTIONS, queries)
        finally:
            linker_use.set_budget(None)
            linker_use.end_turn()
        redone = any(t.get("redone") for t in linker_use.turns())
        if redone:                       # only the second pass gave the candidates
            calls = calls[len(calls) - n_phrases - 1:]
        phrases = [c for c in calls if not c.get("whole_text")]
        ran = sorted({c["profile"] for c in phrases})
        return {"session": n, "elapsed_s": round(time.monotonic() - t0, 1), "phrases": len(phrases),
                "finished": time.monotonic(),
                "queue_wait_s": (decision or {}).get("queue_wait_s"),
                "whole_text_ran": [c["profile"] for c in calls if c.get("whole_text")],
                "ran": ran[0] if len(ran) == 1 else ran,
                "why": (decision["reason"] if decision and decision["reason"] else
                        linker_use.turns()[-1]["reason"] if redone else None),
                "reranked": sum(c["rerank"] == "ok" for c in calls),
                "fell_back_at_limit": sum(c["rerank"] == "turn_limit" for c in calls),
                "per_call_timeouts": sum(c["rerank"] == "timeout" for c in calls)}

    async def go():
        return await asyncio.gather(*(first_turn(n) for n in (1, 2, 3)))

    return asyncio.run(go())


def show(title, results, capsys):
    with capsys.disabled():
        print(f"\n{title}:")
        for r in results:
            print(f"  session {r['session']}: phrases ran {r['ran']} (whole text: {r['whole_text_ran'] or '-'}), "
                  f"{r['elapsed_s']} s, {r['phrases']} phrases, "
                  f"{r['reranked']} reranked, {r['fell_back_at_limit']} fell back at the turn limit, "
                  f"{r['per_call_timeouts']} per-call timeouts" + (f" ({r['why']})" if r["why"] else ""))


def test_three_concurrent_first_turns_all_or_nothing(monkeypatch, capsys):
    """The default: the first turn to plan reranks all its phrases; the others,
    which could not finish within 90 s behind it, run whole on default."""
    results = three_first_turns(monkeypatch)
    show("three concurrent first turns, all or nothing (default), reranker mocked at 1.5 s/phrase",
         results, capsys)
    ran = sorted(r["ran"] for r in results)
    assert ran == ["course_lines_rerank", "default", "default"]
    for r in results:
        assert r["per_call_timeouts"] == 0
        if r["ran"] == "course_lines_rerank":
            assert r["phrases"] == 25 and r["reranked"] == 25 and r["fell_back_at_limit"] == 0
            assert r["whole_text_ran"] == ["course_lines"]
        else:
            assert r["phrases"] == 26 and r["reranked"] == 0 and r["elapsed_s"] < 5 and "turn limit" in r["why"]
            assert r["whole_text_ran"] == []                  # the whole text ran on default too


def test_three_concurrent_first_turns_without_all_or_nothing(monkeypatch, capsys):
    """With all or nothing off: each turn starts reranking; one that cannot finish
    (90 s spent, or a call over its limit) is run again whole on default. No turn
    ends with some phrases reranked and some not."""
    monkeypatch.setenv("LINKER_RERANK_ALL_OR_NOTHING", "0")
    results = three_first_turns(monkeypatch)
    show("three concurrent first turns, all or nothing off", results, capsys)
    for r in results:
        assert r["ran"] in ("course_lines_rerank", "default")
        if r["ran"] == "course_lines_rerank":
            assert r["reranked"] == 25 and r["whole_text_ran"] == ["course_lines"]
        else:
            assert r["reranked"] == 0 and r["phrases"] == 26 and "all searches run again on default" in r["why"]
        assert r["elapsed_s"] < 90 + 10 + 5
    assert "default" in [r["ran"] for r in results]


def test_only_a_reranked_first_turn_sends_the_slow_search_step(monkeypatch):
    """The page shows "may take up to a minute" only when the turn will be reranked:
    not on default, and not on a rerank turn all or nothing sent to default."""
    async def quiet_link(text, k):
        return []

    async def steps(profile, queued=0):
        linker_use._committed.clear()
        if queued:
            linker_use._committed[999] = queued
        esco = Esco(quiet_link, search_occupations, get_occupation_skills)
        graph = build_assistant(esco, Agent(), Judge(), InMemorySaver())
        linker_use.start(profile)
        out = []
        async for mode, chunk in graph.astream(
                {"sections": SECTIONS, "language": "en", "messages": [HumanMessage("course")]},
                {"configurable": {"thread_id": profile + str(queued)}}, stream_mode=["custom"]):
            out.append(chunk)
        return [c for c in out if c.get("stage") == "searching"]

    monkeypatch.setitem(linker_use._server_mean, "s", 1.0)
    alone = asyncio.run(steps("course_lines_rerank"))[0]
    assert alone.get("slow") is True and "queued" not in alone
    behind = asyncio.run(steps("course_lines_rerank", queued=10))[0]   # another turn's phrases first
    assert behind.get("slow") is True and behind.get("queued") is True
    assert "slow" not in asyncio.run(steps("default"))[0]
    assert "slow" not in asyncio.run(steps("course_lines_rerank", queued=100))[0]   # sent to default


def test_the_gpu_queue_serves_whole_turns_in_order_and_waiting_is_not_a_timeout(monkeypatch, capsys):
    """Three simultaneous first turns, reranker mocked at 0.2 s per phrase and a
    per-call limit of 0.3 s: each turn's calls run together, in the order the turns
    started, so all finish in order, fully reranked; the 2nd and 3rd wait for the GPU
    longer than 0.3 s and none of their calls times out (the wait counts only
    against the turn limit)."""
    monkeypatch.setenv("LINKER_RERANK_CALL_TIMEOUT_S", "0.3")
    results = three_first_turns(monkeypatch, latency=0.2, n_phrases=10)
    show("three simultaneous first turns, first come first served by turn", results, capsys)
    assert [r["session"] for r in sorted(results, key=lambda r: r["finished"])] == [1, 2, 3]
    for r in results:
        assert r["ran"] == "course_lines_rerank" and r["reranked"] == 10
        assert r["per_call_timeouts"] == 0 and r["fell_back_at_limit"] == 0
    assert results[0]["queue_wait_s"] == 0.0
    assert results[1]["queue_wait_s"] >= 1.5 and results[2]["queue_wait_s"] >= 3.5   # ~2 s per turn


def test_a_reranker_unavailable_from_startup_sends_the_turn_to_default_before_searching(monkeypatch):
    """No reranking planned, no searches run twice: every call asks for default."""
    import torch
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    rt = LinkerRuntime(FakeLinker()).load()                 # reranker off: no CUDA
    asked = []

    async def link_(text, k):
        p = linker_use.profile_for(text)
        asked.append(p)
        hits, info = await rt.link(text, k, p, linker_use.budget())
        linker_use.record(info)
        return []

    async def status():
        return rt.status()

    async def go():
        esco = Esco(link_, search_occupations, get_occupation_skills, status)
        graph = build_assistant(esco, Agent(), Judge(), InMemorySaver())
        linker_use.start("course_lines_rerank")
        await graph.ainvoke({"sections": SECTIONS, "language": "en",
                             "messages": [HumanMessage("course")]}, {"configurable": {"thread_id": "t"}})
        return linker_use.turns()

    turns = asyncio.run(go())
    assert asked == ["default", "default"]                  # whole text + one phrase, once each
    assert len(turns) == 1 and turns[0]["turn_profile"] == "default"
    assert "the server can't rerank" in turns[0]["reason"] and "no CUDA" in turns[0]["reason"]
    assert linker_use._committed == {}
    rt.unavailable.clear()                                  # the server reranks again
    linker_use.seed(rt.status())
    assert linker_use._rerank_off["why"] is None



def test_a_first_turns_searches_run_four_at_once_and_keep_their_order(monkeypatch):
    """3 Dec audit, finding 3: the calls never overlapped. Up to 4 in flight; the
    candidates (order, found_by, best score) are those of one call at a time."""
    import random
    rng = random.Random(1)
    running, most = [0], [0]

    async def link(text, k):
        running[0] += 1
        most[0] = max(most[0], running[0])
        await asyncio.sleep(rng.uniform(0.001, 0.02))      # finish in another order
        running[0] -= 1
        return [{"id": f"s{(len(text) + i) % 7}", "label": "x", "score": (len(text) % 5 + i) / 10}
                for i in range(k)]
    queries = [f"phrase {'x' * i}" for i in range(12)]
    together = asyncio.run(gather_candidates(link, SECTIONS, queries))
    assert most[0] == 4
    most[0] = 0
    one_by_one = asyncio.run(gather_candidates(link, SECTIONS, queries, concurrency=1))
    assert most[0] == 1 and together == one_by_one
    monkeypatch.setenv("LINKER_SEARCH_CONCURRENCY", "2")
    most[0] = 0
    asyncio.run(gather_candidates(link, SECTIONS, queries))
    assert most[0] == 2
