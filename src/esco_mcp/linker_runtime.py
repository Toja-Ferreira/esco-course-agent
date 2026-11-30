"""The linker profiles at run time: what loaded, what each profile runs as, one
queue for the GPU, and time limits. The agent must never fail a request because
of the new linker, so every failure here degrades instead of raising.

At startup (load):
  - names index (course_lines): read and sha256-checked; on failure course_lines
    runs as default;
  - reranker (course_lines_rerank): first a check of the configured GPU (CUDA
    present, enough free memory: LINKER_RERANK_MIN_FREE_MIB), then the load; any
    failure (no GPU, CUDA error, out of memory, missing weights) turns the
    profile off: it runs as default (never course_lines: a study session runs
    only default or course_lines_rerank). It also runs as default without the
    names index, which its whole-text call (course_lines) needs.
  A clear warning is logged; status() reports it (health endpoint), and every
  call's result says which profile ran and why.

Per call (link):
  - the first stage runs on one CPU worker (the models are not shared across
    threads), the reranker on one GPU worker: a single queue for all sessions;
  - a reranker call that takes longer than its limit (LINKER_RERANK_CALL_TIMEOUT_S,
    default 10 s, counted from when it starts on the GPU; waiting in the queue
    counts only against the first turn's limit) runs on default instead;
    so does a call when the first turn's reranking budget is spent (the agent
    passes what is left: LINKER_RERANK_TURN_BUDGET_S, default 90 s), and one whose
    scoring fails. Each is logged in the result (profile "default", fallback and
    rerank say why) and counted. The agent then runs the rest of that turn, and
    a first turn's searches all over again, on default (linker_use).
"""

from __future__ import annotations

import asyncio
import logging
import os
import statistics
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor

from esco_core import linker_settings
from esco_core.linker import PROFILES
from esco_core.linker_settings import DEFAULT, FALLBACK, needs_for
from esco_core.retrieval import clean

log = logging.getLogger("esco_mcp.linker")


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        log.warning("%s=%r is not a number; using %s", name, os.environ.get(name), default)
        return default


def reranker_preflight(device: str, min_free_mib: float) -> str | None:
    """Why the reranker must not be loaded on `device`, or None. Checked before
    loading, so a busy or missing GPU is refused instead of risking an OOM."""
    try:
        import torch
    except Exception as exc:   # pragma: no cover - torch is a dependency
        return f"torch not importable: {exc}"
    if not torch.cuda.is_available():
        return f"no CUDA GPU (torch {torch.__version__})"
    try:
        idx = torch.device(device).index or 0
        if idx >= torch.cuda.device_count():
            return f"{device} not present ({torch.cuda.device_count()} GPU(s) visible)"
        free, total = torch.cuda.mem_get_info(idx)
    except Exception as exc:
        return f"CUDA error checking {device}: {type(exc).__name__}: {exc}"
    if free < min_free_mib * 2**20:
        return (f"only {free / 2**20:.0f} MiB free of {total / 2**20:.0f} on {device}; "
                f"the reranker needs {min_free_mib:.0f} MiB (LINKER_RERANK_MIN_FREE_MIB)")
    return None


class LinkerRuntime:
    def __init__(self, linker):
        self.linker = linker
        self.unavailable: dict[str, str] = {}
        self.counters: Counter = Counter()
        self.call_timeout = _env_float("LINKER_RERANK_CALL_TIMEOUT_S", 10.0)
        self.device = os.environ.get("LINKER_RERANK_DEVICE") or "cuda:0"
        self.min_free_mib = _env_float("LINKER_RERANK_MIN_FREE_MIB", 9400.0)   # VM peak reserved 9098 MiB (results/2026-11-30_parity_odyssey-server.json) + margin
        self.rerank_times: deque = deque(maxlen=50)   # measured scoring time per call (s)
        self.cpu = ThreadPoolExecutor(1, thread_name_prefix="linker-cpu")
        self.gpu = ThreadPoolExecutor(1, thread_name_prefix="linker-gpu")   # the GPU queue

    # --- startup --------------------------------------------------------------

    def load(self) -> "LinkerRuntime":
        server, warning = linker_settings.server_profile()
        if warning:
            log.warning(warning)
        needed = linker_settings.resources_needed()
        if "names" in needed:
            try:
                self.linker.load_names(os.environ.get("LINKER_NAMES_INDEX") or None)
            except Exception as exc:
                self._off("names", exc)
        if "reranker" in needed:
            reason = reranker_preflight(self.device, self.min_free_mib)
            if reason:
                self._off("reranker", reason)
            else:
                try:
                    self.linker.load_reranker(self.device,
                                              os.environ.get("LINKER_RERANKER_PATH") or None)
                    self._warm_up()
                except Exception as exc:   # missing weights, CUDA error, OOM, a failed warm-up
                    self._off("reranker", exc)
                    self.linker.cross = None
                    self._free_gpu()
        runs_as, why = self.runs_as(server)
        if why:
            log.warning("LINKER_PROFILE=%s runs as %s: %s", server, runs_as, why)
        return self

    def _warm_up(self) -> None:
        """Two reranker calls at startup (LINKER_RERANK_WARMUP, default on): the
        first pays CUDA's start-up cost instead of a teacher's first turn; the second
        is the first measured call time, so the all-or-nothing estimate has data."""
        if (os.environ.get("LINKER_RERANK_WARMUP") or "1").strip().lower() in ("0", "false", "no", "off"):
            return
        q = "work in teams on a programming project"
        ranked = self.linker.ranked(q, "course_lines_rerank")
        depth = PROFILES["course_lines_rerank"]["cross_depth"]
        self.linker.rerank(q, ranked, depth)
        t = time.monotonic()
        self.linker.rerank(q, ranked, depth)
        self.rerank_times.append(time.monotonic() - t)

    def rerank_mean_s(self) -> float | None:
        return statistics.fmean(self.rerank_times) if self.rerank_times else None

    def _off(self, resource: str, why) -> None:
        text = why if isinstance(why, str) else f"{type(why).__name__}: {why}"
        self.unavailable[resource] = text[:300]
        log.warning("linker %s not loaded; profiles needing it fall back: %s",
                    resource, self.unavailable[resource])

    @staticmethod
    def _free_gpu() -> None:
        try:
            import gc

            import torch
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    def runs_as(self, profile: str) -> tuple[str, str | None]:
        """(the profile that runs for a request of `profile`, why it differs or None)."""
        if profile not in PROFILES:
            return "default", f"unknown profile {profile!r}"
        if profile not in linker_settings.usable_profiles():
            return "default", f"profile {profile!r} is not enabled on this server"
        reason, p = None, profile
        while True:
            missing = [r for r in sorted(needs_for(p)) if r in self.unavailable]
            if not missing:
                return p, reason
            reason = reason or f"{missing[0]} unavailable: {self.unavailable[missing[0]]}"
            p = FALLBACK[p]

    def status(self) -> dict:
        server, warning = linker_settings.server_profile()
        runs_as, why = self.runs_as(server)
        return {"server_profile": server, "setting_warning": warning,
                "active_profile": runs_as, "fallback_reason": why,
                "profiles": {p: dict(zip(("runs_as", "fallback_reason"), self.runs_as(p)))
                             for p in sorted(linker_settings.usable_profiles())},
                "unavailable": dict(self.unavailable),
                # what any rerank fallback runs (startup, call limit, turn limit, error)
                "rerank_fallback_profile": FALLBACK["course_lines_rerank"],
                "tester_override": bool(linker_settings.tester_roles()),
                "limits": {"rerank_call_timeout_s": self.call_timeout,
                           "rerank_turn_budget_s": _env_float("LINKER_RERANK_TURN_BUDGET_S", 90.0),
                           "rerank_min_free_mib": self.min_free_mib, "rerank_device": self.device},
                "rerank_mean_s": self.rerank_mean_s(), "rerank_measured_calls": len(self.rerank_times),
                "counters": dict(self.counters)}

    # --- per call ---------------------------------------------------------------

    async def link(self, text: str, k: int, profile: str | None = None,
                   rerank_budget_s: float | None = None) -> tuple[list, dict]:
        """(hits, info). info: requested, profile (that ran), fallback (why it
        differs), rerank (None, "ok", "timeout", "turn_limit", "error"), rerank_s."""
        requested = profile or linker_settings.server_profile()[0]
        active, fallback = self.runs_as(requested)
        if fallback:
            self.counters["profile_fallback"] += 1
        info = {"requested": requested, "profile": active, "fallback": fallback,
                "rerank": None, "rerank_s": None, "gpu_s": None}
        loop = asyncio.get_running_loop()
        q = clean(text)
        ranked = await loop.run_in_executor(self.cpu, self.linker.ranked, q, active)
        opts = PROFILES[active]
        if opts.get("cross_rerank"):
            ranked = await self._rerank(loop, q, ranked, opts["cross_depth"], rerank_budget_s, info)
            if info["rerank"] != "ok":
                # not the first stage of course_lines_rerank on its own: that is neither
                # study version. The call runs on default.
                info["profile"] = DEFAULT
                info["fallback"] = f"reranker {info['rerank']}" + (
                    f": {info['rerank_error']}" if info.get("rerank_error") else "")
                self.counters["rerank_to_default"] += 1
                ranked = await loop.run_in_executor(self.cpu, self.linker.ranked, q, DEFAULT)
        return self.linker.hits(ranked, k), info

    async def _rerank(self, loop, q, ranked, depth, budget, info):
        if budget is not None and budget <= 0:
            info["rerank"], info["rerank_s"] = "turn_limit", 0.0
            self.counters["rerank_turn_limit"] += 1
            return ranked
        t0 = time.monotonic()
        started = asyncio.Event()

        def scored():   # on the GPU worker: the scoring time alone, without the queue
            loop.call_soon_threadsafe(started.set)
            t = time.monotonic()
            return self.linker.rerank(q, ranked, depth), time.monotonic() - t

        job = loop.run_in_executor(self.gpu, scored)
        by_turn, limit = True, budget          # while waiting: only the turn limit applies
        try:
            # waiting for the GPU counts only against the turn's limit (if any) ...
            await asyncio.wait_for(started.wait(), budget)
            # ... the call's own limit starts when it runs
            left = None if budget is None else budget - (time.monotonic() - t0)
            limit = self.call_timeout if left is None else max(0.0, min(self.call_timeout, left))
            by_turn = left is not None and left < self.call_timeout
            out, gpu_s = await asyncio.wait_for(job, limit)
            info["rerank"], info["gpu_s"] = "ok", round(gpu_s, 3)
            self.rerank_times.append(gpu_s)
        except asyncio.TimeoutError:
            # a job still waiting in the queue is cancelled; one already running finishes
            # on the GPU and its result is dropped
            job.cancel()
            info["rerank"] = "turn_limit" if by_turn else "timeout"
            self.counters[f"rerank_{info['rerank']}"] += 1
            log.warning("reranker %s after %.1f s; the call runs on default", info["rerank"], limit)
            out = ranked
        except Exception as exc:   # CUDA error, OOM while scoring, ...
            info["rerank"] = "error"
            info["rerank_error"] = f"{type(exc).__name__}: {exc}"[:200]
            self.counters["rerank_error"] += 1
            log.warning("reranker failed (%s); the call runs on default", info["rerank_error"])
            out = ranked
        info["rerank_s"] = round(time.monotonic() - t0, 3)
        return out
