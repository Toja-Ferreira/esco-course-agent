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
