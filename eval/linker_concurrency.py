"""A first turn's candidate search, one linker call at a time against 4 at once (3 Dec
audit, finding 3): wall time and parity of the candidates, on the real ESCO server.

Each course's text and search phrases are those of its 3 Dec audit session (the
phrases are an LLM's, so they are fixed here: only the search runs). The search runs
as assistant.first_turn runs it on course_lines_rerank: the all-or-nothing plan, the
turn budget, the GPU queue. Arms alternate, so neither gets a warmer machine.

    python eval/linker_concurrency.py --sessions <audit session dir> --rounds 2 \\
        --out results/<date>_linker_concurrency.json
"""

from __future__ import annotations

import argparse
import asyncio
import glob
import json
import os
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COURSES = ("metodologias-de-avaliacao-em-fisioterapia", "legislacao-e-administracao-urbanistica",
           "energia-nos-edificios")


def load(session_dir: str) -> dict:
    out = {}
    for f in glob.glob(f"{session_dir}/*.json"):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        course = d["session"].removeprefix("audit-")
        if course in COURSES:
            ev = next(e for e in d["agent"]["events"] if e.get("type") == "suggested")
            out[course] = {"sections": d["agent"]["course"], "queries": ev["queries"]}
    return {c: out[c] for c in COURSES}


async def run(courses: dict, rounds: int) -> dict:
    from langchain_mcp_adapters.client import MultiServerMCPClient
    from langchain_mcp_adapters.tools import load_mcp_tools

    from esco_agent import linker_use
    from esco_agent.assistant import esco_from_mcp
    from esco_agent.mcp_client import server_config
    from esco_agent.suggest import course_text, gather_candidates
    from esco_core.run_info import environment

    out = {"environment": environment(), "profile": linker_use.RERANK, "runs": []}
    async with MultiServerMCPClient(server_config()).session("esco") as session:
        esco = esco_from_mcp(await load_mcp_tools(session))
        status = await esco.linker_status()
        while status.get("loading"):
            await asyncio.sleep(2)
            status = await esco.linker_status()
        await esco.link("warm up the server", 5)

        async def search(course: str, concurrency: int) -> dict:
            c = courses[course]
            calls = linker_use.start(linker_use.RERANK)
            linker_use.seed(await esco.linker_status())
            plan = linker_use.plan_rerank_turn(len(c["queries"]), whole_text=course_text(c["sections"]))
            t0 = time.monotonic()
            linker_use.set_budget(linker_use.turn_budget_s())
            try:
                async with linker_use.gpu_turn():
                    cands = await gather_candidates(esco.link, c["sections"], c["queries"],
                                                    concurrency=concurrency)
                redone = linker_use.redo_on_default()
            finally:
                linker_use.set_budget(None)
                linker_use.end_turn()
            wall = time.monotonic() - t0
            log = linker_use.summary({"requested": linker_use.RERANK, "profile": linker_use.RERANK},
                                     calls, linker_use.turns())
            return {"course": course, "concurrency": concurrency, "phrases": len(c["queries"]),
                    "wall_s": round(wall, 2), "estimate_s": (plan or {}).get("estimate_s"),
                    "per_phrase_s": (plan or {}).get("per_phrase_s"),
                    "gpu_s_sum": round(sum(x.get("gpu_s") or 0 for x in calls), 2),
                    "rerank_s_sum": round(sum(x.get("rerank_s") or 0 for x in calls), 2),
                    "degraded": log["degraded"], "rerank": log["rerank"], "redone": redone,
                    "candidates": [[x["id"], x["score"], x["found_by"]] for x in cands]}

        for r in range(rounds):
            for course in courses:
                for concurrency in ((1, 4) if r % 2 == 0 else (4, 1)):
                    res = await search(course, concurrency)
                    out["runs"].append({"round": r + 1, **res})
                    print(f"round {r + 1} {course[:20]} x{concurrency}: {res['wall_s']} s "
                          f"(estimate {res['estimate_s']}), degraded {res['degraded']}", flush=True)
    return out


def summarise(out: dict) -> dict:
    by = {}
    for r in out["runs"]:
        by.setdefault(r["course"], {}).setdefault(r["concurrency"], []).append(r)
    summary = {}
    for course, arms in by.items():
        ref = arms[1][0]["candidates"]
        same = all(r["candidates"] == ref for runs in arms.values() for r in runs)
        summary[course] = {
            "phrases": arms[1][0]["phrases"],
            **{f"wall_s_x{c}": [r["wall_s"] for r in runs] for c, runs in sorted(arms.items())},
            "speedup": round(statistics.fmean(r["wall_s"] for r in arms[1])
                             / statistics.fmean(r["wall_s"] for r in arms[4]), 2),
            "estimate_s": arms[1][0]["estimate_s"],
            "parity": same, "candidates": len(ref),
            "degraded": any(r["degraded"] for runs in arms.values() for r in runs)}
    return summary


def main() -> None:
    from dotenv import load_dotenv
    a = argparse.ArgumentParser()
    a.add_argument("--sessions", required=True)
    a.add_argument("--rounds", type=int, default=2)
    a.add_argument("--out", type=Path, required=True)
    args = a.parse_args()
    load_dotenv(ROOT / ".env")
    os.environ["LINKER_PROFILE"] = "course_lines_rerank"
    out = asyncio.run(run(load(args.sessions), args.rounds))
    out["summary"] = summarise(out)
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out["summary"], indent=1))


if __name__ == "__main__":
    main()
