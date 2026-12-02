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

import os
from contextlib import contextmanager

_client = None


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
    return [CallbackHandler(public_key=os.environ["LANGFUSE_PUBLIC_KEY"])]
