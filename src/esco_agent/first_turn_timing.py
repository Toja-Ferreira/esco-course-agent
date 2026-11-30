"""Time real first turns: 1, then 3 at once, for each linker profile.

For the VM, before the server-wide linker is chosen (deploy/LINKER_PROFILES.md,
step 6): the real graph (assistant.build_assistant), DeepSeek for the phrases and
the judge, and its own MCP server subprocess with every profile usable
(LINKER_TESTER_ROLES set for this process only), so the reranker is the real one
on the real GPU. Each session's profile is set as the web app sets it
(linker_use.start); the session log fields are reported per session.

    python -m esco_agent.first_turn_timing courses/a.json courses/b.json courses/c.json \\
        --out results/<date>_vm_first_turn_timing.json

The first course is the single turn; the three run at once. Profiles in order:
default, course_lines, course_lines_rerank (--profiles to change). Needs
DEEPSEEK_API_KEY, the data, and for the rerank profile the GPU and the weights.
It loads its own copy of the reranker: run it while the app does not hold one
(the app on LINKER_PROFILE=default with LINKER_TESTER_ROLES empty).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from pathlib import Path

PROFILES = ("default", "course_lines", "course_lines_rerank")


async def run(courses: list[str], profiles: list[str]) -> dict:
    from langchain_core.messages import HumanMessage
    from langchain_mcp_adapters.client import MultiServerMCPClient
    from langchain_mcp_adapters.tools import load_mcp_tools
    from langgraph.checkpoint.memory import InMemorySaver

    from esco_agent import linker_use, usage
    from esco_agent.assistant import build_assistant, deepseek_models, esco_from_mcp
    from esco_agent.mcp_client import server_config
    from esco_agent.suggest import load_sections

    from esco_core.run_info import environment

    sections = {Path(c).stem: load_sections(c) for c in courses}
    names = list(sections)
    # ESCO_VERSION (the commit), torch, CUDA, GPU name, and when it ran
    out = {"environment": environment(), "courses": names, "runs": []}
    async with MultiServerMCPClient(server_config()).session("esco") as session:
        model, llm, judge = deepseek_models()
        esco = esco_from_mcp(await load_mcp_tools(session))
        graph = build_assistant(esco, llm, judge, InMemorySaver())
        out["judge_model"] = model
        t0 = time.monotonic()                 # wait for the server's models (and the warm-up),
        status = await esco.linker_status()   # so no turn below pays for the start-up
        while status.get("loading"):
            await asyncio.sleep(2)
            status = await esco.linker_status()
        out["server_start_s"] = round(time.monotonic() - t0, 1)
        out["linker_status_start"] = status

        async def first_turn(profile: str, course: str, tag: str) -> dict:
            calls = linker_use.start(profile)
            tokens = usage.start()
            t0 = time.monotonic()
            state = await graph.ainvoke(
                {"sections": sections[course], "language": "en", "messages": [HumanMessage("course")]},
                {"configurable": {"thread_id": f"{tag}-{profile}-{course}"}})
            elapsed = time.monotonic() - t0
            log = linker_use.summary({"requested": profile, "profile": profile, "chosen_by": "timing run",
                                      "override_refused": None}, calls, linker_use.turns())
            # the version the turn ran: a rerank turn's last decision (all or nothing, or a
            # fallback that ran it again on default), else what its calls ran
            ran = log["turns"][-1]["turn_profile"] if log["turns"] else log["active"]
            return {"profile": profile, "ran": ran, "course": course, "elapsed_s": round(elapsed, 1),
                    "suggestions": len(state.get("known", [])),
                    "rerank_s_total": round(sum(c.get("rerank_s") or 0 for c in calls), 1),
                    "degraded": log["degraded"], "rerank": log["rerank"], "turns": log["turns"],
                    "whole_text_call": [c["profile"] for c in calls if c.get("whole_text")],
                    "calls": log["calls"], "llm_calls": tokens.get("calls")}

        for profile in profiles:
            single = await first_turn(profile, names[0], "single")
            print(f"{profile} single: {single['elapsed_s']} s, degraded {single['degraded']}", flush=True)
            together = await asyncio.gather(*(first_turn(profile, c, "three") for c in names[:3]))
            for r in together:
                print(f"{profile} 3 at once, {r['course']}: ran {r['ran']}, {r['elapsed_s']} s, degraded {r['degraded']}, "
                      f"rerank {r['rerank']}", flush=True)
            out["runs"].append({"profile": profile, "single": single, "three_at_once": together})
        out["linker_status_end"] = await esco.linker_status()
    return out


def main() -> None:
    from dotenv import load_dotenv
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("courses", nargs="+", help="course .json files; the first is the single turn")
    ap.add_argument("--profiles", nargs="+", choices=PROFILES, default=list(PROFILES))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if len(a.courses) < 3:
        ap.error("give 3 courses (the three that run at once)")
    load_dotenv()
    # this process's MCP server only: every profile usable, so its resources load
    os.environ["LINKER_TESTER_ROLES"] = "first_turn_timing"
    res = asyncio.run(run(a.courses, a.profiles))
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"written: {a.out}")


if __name__ == "__main__":
    main()
