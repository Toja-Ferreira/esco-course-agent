"""Does Langfuse have the traces of every session? For docs/study_runbook.md; reads only, prints no text or email.

Runs on the VM, inside the app's container:
    docker exec -i esco-assistant python -c "$(cat deploy/check_traces.py)"
Each session file lists its traces ("traces", one per turn of the assistant). Each must be in Langfuse, with the
file's session id and participant code. Wait a minute after the last message: traces are sent in the background.
"""

import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

from esco_agent import tracing

logging.getLogger("langfuse").setLevel(logging.CRITICAL)        # its errors can hold the request's details
lf = tracing.client()
if lf is None:
    sys.exit(f"tracing is {tracing.status()}")
try:
    project = lf.api.projects.get().data[0].name
except Exception as exc:
    sys.exit(f"Langfuse doesn't answer, or refuses the keys: {type(exc).__name__}")
print(f"Langfuse answers; project: {project}")
missing = total = 0
for path in sorted(Path(sys.argv[1] if len(sys.argv) > 1 else "results/sessions").glob("*.json")):
    d = json.loads(path.read_text(encoding="utf-8"))
    wanted, found, cursor = set(d.get("traces") or []), {}, None
    if not wanted:
        if any(t.get("event") == "ok" for t in d.get("first_turn") or []) or d.get("agent"):
            print(d["session"][:8], "ran with no trace")
        continue
    while True:
        page = lf.api.observations.get_many(session_id=d["session"], is_root_observation=True, fields="core,basic",
                                            from_start_time=datetime.fromisoformat(d["started"]) - timedelta(hours=1),
                                            limit=100, cursor=cursor)
        found.update({o.trace_id: o.user_id for o in page.data})
        cursor = page.meta.cursor
        if not cursor:
            break
    lost = wanted - set(found)
    total, missing = total + len(wanted), missing + len(lost)
    if lost:
        print(d["session"][:8], f"{len(lost)} of {len(wanted)} traces missing")
    if any(u != d["participant"] for u in found.values()):
        print(d["session"][:8], "another participant code in Langfuse")
print(f"{total} traces expected, {missing} missing")
