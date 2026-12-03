"""Optional Langfuse tracing (docs/tracing.md). Off unless switched on.

On only when LANGFUSE_TRACING=1 and LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and
LANGFUSE_HOST are all set. Otherwise the langfuse package is never imported: no
OpenTelemetry setup, no background threads, nothing sent. The study app on the VM runs
with tracing off.

The SDK (langfuse==5.3.0, the "tracing" extra in pyproject.toml; OpenTelemetry-based) reads
LANGFUSE_BASE_URL for the server; this project's .env names it LANGFUSE_HOST, so the host
is passed explicitly. It gets a tracer provider of its own, so spans that other libraries
make through OpenTelemetry's global provider (FastAPI, LangSmith) never reach Langfuse.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

_client = None
_step: ContextVar = ContextVar("esco_tracing_step", default=None)   # the open step(), if any


def enabled() -> bool:
    """Tracing is wanted and configured. Never imports langfuse."""
    return (os.environ.get("LANGFUSE_TRACING", "").strip() == "1"
            and all(os.environ.get(k, "").strip()
                    for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST")))


def client():
    """The Langfuse client, created on first use; None when tracing is off."""
    global _client
    if not enabled():
        return None
    if _client is None:
        from langfuse import Langfuse      # imported only when tracing is on
        from opentelemetry.sdk.trace import TracerProvider
        _client = Langfuse(public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
                           secret_key=os.environ["LANGFUSE_SECRET_KEY"],
                           base_url=os.environ["LANGFUSE_HOST"],
                           tracer_provider=TracerProvider())   # isolated, not the global one
    return _client


@contextmanager
def turn(name: str, *, session_id: str, user_id: str, tags: list[str], metadata: dict,
         input=None):
    """One trace per chat turn: a root span, with the session, the user (hashed
    participant), tags and metadata propagated to every span inside it. Yields the root
    span (to set its output), or None when tracing is off."""
    c = client()
    if c is None:
        yield None
        return
    from langfuse import propagate_attributes
    with c.start_as_current_observation(as_type="span", name=name, input=input) as root, \
            propagate_attributes(session_id=session_id, user_id=user_id, tags=tags, trace_name=name,
                                 metadata={k: str(v)[:200] for k, v in metadata.items()}):
        yield root


def callbacks() -> list:
    """LangChain/LangGraph callbacks for a graph run: Langfuse's handler, which nests the
    run's nodes and model calls under the current span (create it inside turn())."""
    if client() is None:
        return []
    from langfuse.langchain import CallbackHandler

    class GraphHandler(CallbackHandler):
        """The graph's nodes, chains and tools; not its model calls, which
        llm_calls.call() records itself as generations (with our cost), so none is
        counted twice; nor the graph's start and routers (SKIPPED_RUNS: about half the
        observations, each lasting ~0 s; 3 Dec audit, finding 7), whose children, if
        any, nest under the skipped run's parent."""
        def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, **k):
            if (parent_run_id in self._runs
                    and self.get_langchain_run_name(serialized, **k) in SKIPPED_RUNS):
                self._track_run(run_id=run_id, parent_run_id=parent_run_id, metadata=k.get("metadata"))
                self._runs[run_id] = self._runs[parent_run_id]
                self._skipped.add(run_id)
                return None
            return super().on_chain_start(serialized, inputs, run_id=run_id,
                                          parent_run_id=parent_run_id, **k)

        def on_chain_end(self, outputs, *, run_id, **k):
            if run_id in self._skipped:
                self._skipped.discard(run_id)
                self._runs.pop(run_id, None)
                return None
            return super().on_chain_end(outputs, run_id=run_id, **k)

        def on_chain_error(self, error, *, run_id, **k):
            if run_id in self._skipped:
                self._skipped.discard(run_id)
                self._runs.pop(run_id, None)
                return None
            return super().on_chain_error(error, run_id=run_id, **k)

        def on_chat_model_start(self, *a, **k): return None
        def on_llm_start(self, *a, **k): return None
        def on_llm_new_token(self, *a, **k): return None
        def on_llm_end(self, *a, **k): return None
        def on_llm_error(self, *a, **k): return None
    handler = GraphHandler(public_key=os.environ["LANGFUSE_PUBLIC_KEY"])
    handler._skipped = set()
    return [handler]


SKIPPED_RUNS = {"__start__", "route_start", "route_agent", "tools_condition"}   # graph.py's routers


# --- LLM calls as generations (llm_calls.call) ------------------------------------------

# deepseek-flash, US$ per million tokens at peak; off-peak is half. Source:
# https://api-docs.deepseek.com/quick_start/pricing (read 2 Dec 2026): peak is 01:00-04:00
# and 06:00-10:00 UTC, Monday to Friday, except Chinese public holidays (not known here,
# so counted as peak: an overestimate on those days); every other hour is off-peak.
PEAK_PRICES = {"input_cached_tokens": 0.006, "input": 0.30, "output": 1.20}


def peak(at: datetime) -> bool:
    at = at.astimezone(timezone.utc)
    return at.weekday() < 5 and (1 <= at.hour < 4 or 6 <= at.hour < 10)


def usage_details(reply) -> dict:
    """Tokens by price: input not served from DeepSeek's cache, input served from it, and
    output. LangChain's input_tokens includes the cached ones."""
    u = getattr(reply, "usage_metadata", None) or {}
    cached = (u.get("input_token_details") or {}).get("cache_read", 0) or 0
    return {"input": max(0, (u.get("input_tokens") or 0) - cached),
            "input_cached_tokens": cached, "output": u.get("output_tokens") or 0}


def cost_details(usage: dict, at: datetime) -> dict:
    """US$ per token type at deepseek-flash's price for that time, and the total."""
    factor = 1.0 if peak(at) else 0.5
    out = {k: usage.get(k, 0) * PEAK_PRICES[k] * factor / 1e6 for k in PEAK_PRICES}
    return {**out, "total": sum(out.values())}


def _model_of(llm) -> str | None:
    for x in (llm, getattr(llm, "bound", None)):       # .bind() wraps the model
        name = getattr(x, "model_name", None) or getattr(x, "model", None)
        if isinstance(name, str):
            return name
    return None


ROLES = {"human": "user", "ai": "assistant", "tool": "tool", "system": "system"}   # LangChain's → Langfuse's


def _as_messages(messages) -> list:
    out = []
    for m in messages:
        if isinstance(m, tuple):
            out.append({"role": ROLES.get(m[0], m[0]), "content": m[1]})
        else:
            role = getattr(m, "type", "?")
            item = {"role": ROLES.get(role, role), "content": getattr(m, "content", str(m))}
            if getattr(m, "tool_calls", None):
                item["tool_calls"] = m.tool_calls
            out.append(item)
    return out


def _graph_node():
    """The span of the graph node running now, if any: LangChain keeps the running run's
    config in a context variable, and the handler maps run ids to its spans. (The
    handler's spans are not OpenTelemetry's current span inside the node's code.) Uses
    the handler's private run map, pinned with langfuse==5.3.0; tests/test_tracing.py
    checks the nesting."""
    try:
        from langchain_core.runnables.config import var_child_runnable_config
        cfg = var_child_runnable_config.get() or {}
        manager = cfg.get("callbacks")
        run = getattr(manager, "parent_run_id", None)
        for h in getattr(manager, "handlers", None) or []:
            runs = getattr(h, "_runs", None)
            if run is not None and isinstance(runs, dict) and run in runs:
                return runs[run]
    except Exception:
        pass
    return None


@contextmanager
def generation(name: str, llm, messages):
    """One LLM call as a generation, under the graph node that makes it (or else the
    current span: the turn, or a span like the topic translation). Yields the
    generation, or None when tracing is off."""
    c = client()
    if c is None:
        yield None
        return
    fields = {"as_type": "generation", "name": name, "model": _model_of(llm),
              "input": _as_messages(messages)}
    node = _step.get() or _graph_node()
    if node is None:
        with c.start_as_current_observation(**fields) as gen:
            yield gen
        return
    gen = node.start_observation(**fields)
    try:
        yield gen
    finally:
        gen.end()


@contextmanager
def step(name: str, as_type: str = "tool", input=None):
    """A span for one step of a graph node (a tool call, the first turn's candidate
    search), under that node; generations made inside it nest under it. Yields the span,
    or None when tracing is off."""
    c = client()
    if c is None:
        yield None
        return
    parent = _step.get() or _graph_node()
    fields = {"as_type": as_type, "name": name, "input": input}
    span = parent.start_observation(**fields) if parent is not None else c.start_observation(**fields)
    token = _step.set(span)
    try:
        yield span
    except BaseException as exc:
        span.update(level="ERROR", status_message=f"{type(exc).__name__}: {exc}"[:300])
        raise
    finally:
        _step.reset(token)
        span.end()


def summarise_args(args: dict, limit: int = 80) -> dict:
    """A tool call's arguments, short: long text cut, lists as their length and start."""
    out = {}
    for k, v in (args or {}).items():
        if isinstance(v, str):
            out[k] = v if len(v) <= limit else v[:limit] + "…"
        elif isinstance(v, (list, tuple)):
            out[k] = {"n": len(v), "first": [str(x)[:40] for x in v[:3]]}
        else:
            out[k] = v
    return out


def linker_summary(calls: list[dict]) -> dict:
    """What the linker did for these link_text calls, from the agent's call log (the MCP
    server reports profile, rerank outcome and times with every result)."""
    if not calls:
        return {"linker_calls": 0}
    profiles, outcomes = {}, {}
    for c in calls:
        profiles[c.get("profile")] = profiles.get(c.get("profile"), 0) + 1
        if c.get("rerank"):
            outcomes[c["rerank"]] = outcomes.get(c["rerank"], 0) + 1
    return {"linker_calls": len(calls), "profiles": profiles, "rerank": outcomes,
            "rerank_s": round(sum(c.get("rerank_s") or 0 for c in calls), 2),
            "gpu_s": round(sum(c.get("gpu_s") or 0 for c in calls), 2),
            "fallbacks": sorted({c["fallback"] for c in calls if c.get("fallback")})}


def step_done(span, result, linker_calls: list[dict], extra: dict | None = None) -> None:
    """A tool's outcome: its result's size (and error, if any), and the linker's work."""
    if span is None:
        return
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
    out = {"chars": len(text)}
    if isinstance(result, dict):
        out.update({k: len(v) for k, v in result.items() if isinstance(v, (list, dict))})
        if result.get("error"):
            out["error"] = str(result["error"])[:200]
    span.update(output=out, metadata={**linker_summary(linker_calls), **(extra or {})},
                **({"level": "WARNING", "status_message": out["error"]} if "error" in out else {}))


def generation_done(gen, reply, started: datetime, retries: list,
                    first_chunk: datetime | None = None) -> None:
    """first_chunk: when a streamed reply's first piece reached the page (Langfuse's
    completion start: the time to first token is from the generation's start to it)."""
    if gen is None:
        return
    usage = usage_details(reply)
    output = {"role": "assistant", "content": reply.content}
    if getattr(reply, "tool_calls", None):
        output["tool_calls"] = reply.tool_calls
    served = (getattr(reply, "response_metadata", None) or {}).get("model_name")
    gen.update(output=output, usage_details=usage, cost_details=cost_details(usage, started),
               **({"model": served} if served else {}),
               **({"completion_start_time": first_chunk} if first_chunk else {}),
               metadata={"price": "peak" if peak(started) else "off-peak", "retries": retries})


def generation_failed(gen, exc: BaseException, retries: list) -> None:
    if gen is not None:
        gen.update(level="ERROR", status_message=f"{type(exc).__name__}: {exc}"[:300],
                   metadata={"retries": retries})


@contextmanager
def within(trace_id: str | None, name: str, *, session_id: str, user_id: str, tags: list[str],
           metadata: dict, parent_id: str | None = None):
    """A span added to a turn's trace after the turn's own span has ended (e.g. the topic
    translation, made while the reply is sent), with the same session, user, tags and
    metadata as the turn's spans (without them, filtering by session misses it). It is a
    child of parent_id (the turn's root span); without one the SDK makes up a parent id
    that is no observation (3 Dec audit, finding 6). Nothing when tracing is off."""
    c = client()
    if c is None or not trace_id:
        yield None
        return
    from langfuse import propagate_attributes
    context = {"trace_id": trace_id, **({"parent_span_id": parent_id} if parent_id else {})}
    with c.start_as_current_observation(trace_context=context, name=name,
                                        as_type="span") as span, \
            propagate_attributes(session_id=session_id, user_id=user_id, tags=tags,
                                 metadata={k: str(v)[:200] for k, v in metadata.items()}):
        yield span


# --- scores on a turn's trace -------------------------------------------------------------

def score(trace_id: str | None, name: str, value, data_type: str, comment: str | None = None,
          metadata: dict | None = None) -> None:
    """A score on a turn's trace; nothing when tracing is off or there is no trace."""
    c = client()
    if c is None or not trace_id:
        return
    c.create_score(trace_id=trace_id, name=name, value=value, data_type=data_type,
                   comment=comment, metadata=metadata)


def score_grounding(trace_id: str | None, issues: list[dict]) -> None:
    """The reply's grounding check (grounding.check_reply): 1 if no issue, else 0, with the
    issue kinds (all of them, the log-only ones included) as the comment."""
    kinds = sorted({i.get("kind", "?") for i in issues})
    score(trace_id, "grounded", 0 if issues else 1, "BOOLEAN",
          comment=", ".join(kinds) or "no issues", metadata={"issues": issues[:20]} if issues else None)


def score_turn(trace_id: str | None, timeouts: list[dict], linker: dict) -> None:
    """A turn's LLM timeouts (llm_calls' log) and whether its linker ran degraded (the
    session log's definition: linker_use.summary on this turn's calls)."""
    outcomes = sorted({t.get("outcome", "?") for t in timeouts})
    score(trace_id, "llm_timeouts", len(timeouts), "NUMERIC",
          comment=", ".join(f"{t.get('call')}: {t.get('outcome')}" for t in timeouts) or None,
          metadata={"outcomes": outcomes} if timeouts else None)
    score(trace_id, "linker_degraded", 1 if linker.get("degraded") else 0, "BOOLEAN",
          comment=linker.get("fallback_reason") or f"ran {linker.get('active')}",
          metadata={"profile": linker.get("profile"), "calls": linker.get("calls"),
                    "rerank": linker.get("rerank")})


# --- sending: after each turn, and on exit -----------------------------------------------

_flushing = None        # the flush running in a worker thread, if any


def flush_soon() -> None:
    """Send what the turn queued, in a worker thread, without waiting: the reply is not
    held up by Langfuse. One flush at a time (the SDK also sends on its own schedule).
    Call from the event loop; nothing when tracing is off."""
    global _flushing
    c = client()
    if c is None or (_flushing is not None and not _flushing.done()):
        return
    import asyncio
    _flushing = asyncio.get_running_loop().run_in_executor(None, c.flush)


def shutdown() -> None:
    """Send what is queued and stop the SDK's threads (on the app's exit). Blocking:
    call it off the event loop. Nothing if no client was ever made."""
    if _client is not None:
        _client.shutdown()
