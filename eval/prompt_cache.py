"""Prompt caching of the conversation: the same Compiladores session, N times, read back
from Langfuse (docs/findings.md, 3 Dec 2026).

The session is the 2 Dec live check's (docs/tracing.md): the first turn on the page in
~/compiladores_session.json (Portuguese, course_lines_rerank), then keep the suggestions,
occupations, the gap check for the first occupation, the missed-topic chip, and a search.
It runs through the real app (TestClient) with tracing on; every generation of each
session is then read back from Langfuse, with tokens, cost and time.

    python eval/prompt_cache.py run --session ~/compiladores_session.json \\
        --out results/<date>_prompt_cache_before.json [--sessions 3]
    python eval/prompt_cache.py report results/<before>.json results/<after>.json

report prints every figure the findings entry quotes, from the files.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

OFF_PEAK = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)    # a Wednesday, 12:00 UTC


# --- the figures ---------------------------------------------------------------------

def conversation(gens: list[dict]) -> list[dict]:
    return [g for g in gens if g["name"] == "conversation"]


def _input(g: dict) -> int:
    return g["usage"].get("input", 0) + g["usage"].get("input_cached_tokens", 0)


def figures(data: dict) -> dict:
    from esco_agent.tracing import cost_details
    off_peak = lambda gs: sum(cost_details(g["usage"], OFF_PEAK)["total"] for g in gs)
    sessions = data["sessions"]
    conv = [conversation(s["generations"]) for s in sessions]
    every = [g for c in conv for g in c]
    return {
        "app_version": data["app_version"],
        "conversation_generations_per_session": [len(c) for c in conv],
        "per_generation": [[{"input": _input(g), "cached": g["usage"].get("input_cached_tokens", 0),
                             "hit": round(g["usage"].get("input_cached_tokens", 0) / _input(g), 3),
                             "cost": round(g["cost"], 7), "seconds": g["seconds"]} for g in c]
                           for c in conv],
        # the mean of the generations' hit rates, and all cached over all input tokens
        "mean_cache_hit_rate": round(statistics.mean(
            g["usage"].get("input_cached_tokens", 0) / _input(g) for g in every), 3),
        # per session: identical sessions can hit the cache of an earlier one (same prompt)
        "mean_cache_hit_rate_per_session": [round(statistics.mean(
            g["usage"].get("input_cached_tokens", 0) / _input(g) for g in c), 3) for c in conv],
        "first_call_hit_rate_per_session": [round(c[0]["usage"].get("input_cached_tokens", 0)
                                                  / _input(c[0]), 3) for c in conv],
        "mean_uncached_input_per_session": [round(statistics.mean(g["usage"].get("input", 0) for g in c))
                                            for c in conv],
        "pooled_cache_hit_rate": round(sum(g["usage"].get("input_cached_tokens", 0) for g in every)
                                       / sum(_input(g) for g in every), 3),
        "conversation_cost_per_session": [round(sum(g["cost"] for g in c), 6) for c in conv],
        "session_cost": [round(sum(g["cost"] for g in s["generations"]), 6) for s in sessions],
        "conversation_cost_per_session_off_peak": [round(off_peak(c), 6) for c in conv],
        "session_cost_off_peak": [round(off_peak(s["generations"]), 6) for s in sessions],
        "prices": sorted({g["price"] for s in sessions for g in s["generations"]}),
        "mean_conversation_seconds": round(statistics.mean(g["seconds"] for g in every), 2),
        "median_conversation_seconds": round(statistics.median(g["seconds"] for g in every), 2),
        "grounding_issues": [sum(len(r.get("grounding_issues") or []) for r in s["replies"])
                             for s in sessions],
    }


def report(before: dict, after: dict) -> dict:
    b, a = figures(before), figures(after)
    mean = lambda xs: round(statistics.mean(xs), 6)
    return {"before": b, "after": a, "change": {
        "mean_cache_hit_rate": [b["mean_cache_hit_rate"], a["mean_cache_hit_rate"]],
        "pooled_cache_hit_rate": [b["pooled_cache_hit_rate"], a["pooled_cache_hit_rate"]],
        "mean_conversation_cost_per_session": [mean(b["conversation_cost_per_session"]),
                                               mean(a["conversation_cost_per_session"])],
        "mean_session_cost": [mean(b["session_cost"]), mean(a["session_cost"])],
        "mean_conversation_cost_per_session_off_peak": [
            mean(b["conversation_cost_per_session_off_peak"]),
            mean(a["conversation_cost_per_session_off_peak"])],
        "mean_session_cost_off_peak": [mean(b["session_cost_off_peak"]), mean(a["session_cost_off_peak"])],
        "mean_conversation_seconds": [b["mean_conversation_seconds"], a["mean_conversation_seconds"]],
    }}


# --- the sessions ------------------------------------------------------------------------

def one_session(c, sessions, page: str) -> tuple[str, list[dict]]:
    """The 2 Dec live check's session (docs/tracing.md), unchanged."""
    sid = c.post("/api/session", json={"email": "trace-test@test.example", "language": "pt",
                                       "expected": "compiladores\nexpressões regulares",
                                       "course_name": "Compiladores"}).json()["session"]
    steps, view = [], {}

    def say(step, text, button=None, topic=None):
        nonlocal view
        t0 = time.monotonic()
        r = c.post("/api/message", json={"session": sid, "text": text, "from_button": button, "topic": topic})
        view = r.json() if r.status_code == 200 else {}
        steps.append({"step": step, "seconds": round(time.monotonic() - t0, 1), "status": r.status_code})
        print(f"  {step}: {steps[-1]['seconds']} s ({r.status_code})", flush=True)
    chip = lambda k: next((x for x in view.get("chips", []) if x["key"] == k), None)
    say("first turn", page)
    topic = chip("topic")
    say("keep the suggestions", "Manter todas as sugeridas")
    say("occupations", "Que ocupações estão relacionadas com esta lista?")
    occ = (view.get("occupations") or [{}])[0].get("label", "")
    assert occ, "no occupation to check"
    say("gap check", f"O que falta para {occ}?")
    if topic:
        say("missed-topic chip", topic["text"], "topic", topic["topic"])
    say("search", "Há alguma competência sobre análise sintática?")
    return sid, steps


def read_back(c, sid: str) -> list[dict]:
    """The session's generations from Langfuse, in order."""
    obs, cursor = [], None
    while True:
        r = c.api.observations.get_many(session_id=sid, limit=100, cursor=cursor,
                                        fields="core,basic,usage,model,metadata")
        obs += [o.dict() for o in r.data]
        cursor = getattr(getattr(r, "meta", None), "cursor", None)
        if not cursor or not r.data:
            break
    t = lambda s: datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    gens = sorted((o for o in obs if o["type"] == "GENERATION"), key=lambda o: t(o["startTime"]))
    return [{"name": o["name"], "trace": o["traceId"], "turn": (o.get("metadata") or {}).get("turn"),
             "model": o.get("model"), "start": str(o["startTime"]),
             "seconds": round((t(o["endTime"]) - t(o["startTime"])).total_seconds(), 3),
             "usage": {k: v for k, v in (o.get("usageDetails") or {}).items() if k != "total"},
             "cost": o.get("totalCost") or 0.0, "price": (o.get("metadata") or {}).get("price")}
            for o in gens]


def run(session_file: Path, out: Path, n: int) -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    os.environ.pop("ESCO_AUTH", None)
    os.environ["LINKER_PROFILE"] = "course_lines_rerank"
    from fastapi.testclient import TestClient

    from esco_agent import tracing
    from esco_agent.web.app import Sessions, app_version, create_app
    assert tracing.enabled(), "tracing is off: LANGFUSE_TRACING=1 and the keys in .env"
    s = json.loads(session_file.read_text(encoding="utf-8"))
    page = next(m["content"] for m in s["chat"] if m["role"] == "user" and m.get("intake"))
    tmp = Path(tempfile.mkdtemp(prefix="prompt_cache_"))
    sessions = Sessions(results_dir=str(tmp))
    runs = []
    with TestClient(create_app(sessions)) as c:     # the lifespan shuts tracing down at the end
        for i in range(1, n + 1):
            print(f"session {i}", flush=True)
            sid, steps = one_session(c, sessions, page)
            runs.append({"session": sid, "steps": steps})
    # the replies the teacher saw, with the app's grounding check
    for r in runs:
        saved = json.loads(next((tmp / "sessions").glob(f"*_{r['session'][:6]}.json")).read_text(encoding="utf-8"))
        r["replies"] = [{k: m[k] for k in ("content", "grounding_issues") if k in m}
                        for m in saved["chat"] if m["role"] == "assistant"][1:]   # [0]: the greeting
    # read back once Langfuse has them all (two equal counts 15 s apart)
    os.environ["LANGFUSE_TRACING"] = "1"
    lf, last = tracing.client(), None
    for _ in range(20):
        time.sleep(15)
        counts = [len(read_back(lf, r["session"])) for r in runs]
        if counts == last and all(counts):
            break
        last = counts
    for r in runs:
        r["generations"] = read_back(lf, r["session"])
    out.write_text(json.dumps({"page": session_file.name, "app_version": app_version(),
                               "linker": "course_lines_rerank", "sessions": runs},
                              indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in figures(json.loads(out.read_text())).items()
                      if k != "per_generation"}, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--session", type=Path, required=True, help="a session file: its page")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--sessions", type=int, default=3)
    p = sub.add_parser("report")
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    a = ap.parse_args()
    if a.cmd == "run":
        if a.out.exists():
            sys.exit(f"{a.out} exists")
        os.environ["LANGFUSE_TRACING"] = "1"
        run(a.session.expanduser(), a.out, a.sessions)
    else:
        load = lambda f: json.loads(f.read_text(encoding="utf-8"))
        print(json.dumps(report(load(a.before), load(a.after)), indent=1))


if __name__ == "__main__":
    main()
