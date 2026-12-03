"""The ESCO server's cold start, as a teacher meets it (3 Dec audit, finding 4).

One fresh process per run: start the app as uvicorn would (its lifespan), then make the
first link_text call a teacher's first turn would make, and a second one. Reports
  startup_s   the lifespan's start (the app accepts requests after it),
  first_s     the first link_text after that (what the first teacher waits for),
  second_s    the next one (warm).
Run it with PYTHONPATH pointing at another checkout's src to measure that version.

    python eval/cold_start.py --runs 2 --out results/<date>_cold_start_<arm>.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT = "Students build a lexical analyser with regular expressions and finite automata."


async def once() -> dict:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    os.environ["LINKER_PROFILE"] = "course_lines_rerank"      # the study's, as in the audit
    os.environ.pop("LANGFUSE_TRACING", None)
    import esco_agent
    from esco_agent.web.app import Sessions, create_app
    sessions = Sessions(results_dir=tempfile.mkdtemp(prefix="cold_start_"))
    app = create_app(sessions, oauth_config=False, pof_config=False)
    t0 = time.monotonic()
    async with app.router.lifespan_context(app):
        startup = time.monotonic() - t0
        times = []
        for _ in range(2):
            t = time.monotonic()
            await sessions.graph()
            await sessions.esco.link(TEXT, 40)
            times.append(time.monotonic() - t)
        sessions._holder.cancel()
    return {"code": str(Path(esco_agent.__file__).parent), "startup_s": round(startup, 2),
            "first_s": round(times[0], 2), "second_s": round(times[1], 2),
            "ready_to_first_result_s": round(startup + times[0], 2),
            "warm_up": getattr(sessions, "warmed", None)}


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--runs", type=int, default=2)
    a.add_argument("--out", type=Path)
    a.add_argument("--once", action="store_true", help=argparse.SUPPRESS)
    args = a.parse_args()
    if args.once:
        print(json.dumps(asyncio.run(once())), flush=True)
        os._exit(0)                       # the MCP server's subprocess: don't wait for it
    runs = []
    for i in range(args.runs):            # each in a fresh process: a real cold start
        out = subprocess.run([sys.executable, __file__, "--once"], capture_output=True, text=True,
                             env=os.environ, timeout=900)
        line = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else ""
        if not line.startswith("{"):
            sys.exit(f"run {i + 1} failed:\n{out.stderr[-2000:]}")
        runs.append(json.loads(line))
        print(runs[-1], flush=True)
    if args.out:
        args.out.write_text(json.dumps({"text": TEXT, "profile": "course_lines_rerank", "runs": runs},
                                       indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
