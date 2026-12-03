"""Observability audit (3 Dec 2026): varied real sessions through the app with tracing on,
then every observation of them read back from Langfuse.

13 courses: the 6 dev courses (courses/), Compiladores (~/compiladores_session.json's
page) and the 6 main held-out test courses (~/esco-skill-linker/data/courses/test/).
One session each, Portuguese and English alternating (7 + 6); the Compiladores session
switches to English mid-session. No cache-busting tag (different pages share no prompt).
Session ids audit-<course>, every trace tagged experiment:audit: both set here, by
patching the app's session id and trace attributes from outside (the app is unchanged).

    python eval/audit.py run --out results/2026-12-03_audit_sessions.json
    python eval/audit.py fetch --sessions results/2026-12-03_audit_sessions.json \\
        --out results/2026-12-03_audit_observations.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
TEST = Path.home() / "esco-skill-linker/data/courses/test"
TEST_COURSES = ["fundamentos-do-design", "legislacao-e-administracao-urbanistica",
                "quimica-de-materiais-agro-florestais", "metodologias-de-avaliacao-em-fisioterapia",
                "historia-da-arquitetura-das-estruturas-e-tecnicas-construtivas",
                "energia-nos-edificios"]
DEV = sorted(p.stem for p in (ROOT / "courses").glob("*.json"))
SWITCHES = "compiladores"      # the Portuguese session that switches to English

# the script's messages, per language
SAY = {
    "pt": {"keep": "Manter 1 e 2; remover a 3: a unidade curricular não ensina isso.",
           "why": "Porquê a número {n}?",
           "search": "Há alguma competência sobre {topic}?",
           "occupations": "Que ocupações estão relacionadas com esta lista?",
           "gap": "O que falta para {occ}?",
           "draft1": "Sugira uma alteração ao texto para a primeira competência em falta.",
           "accept": "Aceito a alteração 1.",
           "draft2": "Agora sugira outra para a segunda competência em falta.",
           "reject": "Rejeito a alteração 2.",
           "vague": "E isto?", "offtopic": "Pode escrever-me um poema sobre o mar?"},
    "en": {"keep": "Keep 1 and 2; remove 3: the course doesn't teach it.",
           "why": "Why number {n}?",
           "search": "Is there anything on {topic}?",
           "occupations": "Which occupations relate to this list?",
           "gap": "What is missing for {occ}?",
           "draft1": "Suggest a text change for the first missing skill.",
           "accept": "I accept change 1.",
           "draft2": "Now suggest one for the second missing skill.",
           "reject": "I reject change 2.",
           "vague": "What about this?", "offtopic": "Can you write me a poem about the sea?"},
}
# a fallback search topic when the first answer offers no missed-topic chip
TOPIC = {"pt": "trabalho em equipa", "en": "teamwork"}


def page_of(course: str) -> str:
    if course == "compiladores":
        s = json.loads((Path.home() / "compiladores_session.json").read_text(encoding="utf-8"))
        return next(m["content"] for m in s["chat"] if m["role"] == "user" and m.get("intake"))
    f = ROOT / "courses" / f"{course}.json" if course in DEV else TEST / f"{course}.json"
    sections = json.loads(f.read_text(encoding="utf-8"))
    return "\n".join([title(course)] + [f"{h}\n{t}" for h, t in sections.items()])


def title(course: str) -> str:
    return course.replace("-", " ").title()


def plan() -> list[dict]:
    courses = ["compiladores"] + DEV + TEST_COURSES
    return [{"course": c, "language": "pt" if i % 2 == 0 else "en",
             "why": 1 + i % 2, "last": "vague" if i % 2 == 0 else "offtopic"}
            for i, c in enumerate(courses)]


def one_session(c, p: dict) -> dict:
    lang = p["language"]
    t = SAY[lang]
    sid = c.post("/api/session", json={"email": "audit@test.example", "language": lang,
                                       "expected": title(p["course"]),
                                       "course_name": title(p["course"])}).json()["session"]
    steps, view = [], {}

    def say(step, text, button=None, topic=None):
        nonlocal view
        t0 = time.monotonic()
        r = c.post("/api/message", json={"session": sid, "text": text, "from_button": button, "topic": topic})
        view = r.json() if r.status_code == 200 else {}
        steps.append({"step": step, "text": text, "seconds": round(time.monotonic() - t0, 1),
                      "status": r.status_code, **({} if r.status_code == 200 else {"error": r.text[:300]})})
        print(f"  {step}: {steps[-1]['seconds']} s ({r.status_code})", flush=True)
    chip = lambda k: next((x for x in view.get("chips", []) if x["key"] == k), None)
    say("first turn", page_of(p["course"]))
    topic = chip("topic")
    say("keep and remove", t["keep"])
    say("why", t["why"].format(n=p["why"]))
    if topic:
        say("missed topic (chip)", topic["text"], "topic", topic["topic"])
    else:
        say("missed topic (asked)", t["search"].format(topic=TOPIC[lang]))
    say("occupations", t["occupations"])
    occ = (view.get("occupations") or [{}])[0].get("label", "")
    if p["course"] == SWITCHES:
        r = c.post("/api/language", json={"session": sid, "language": "en"})
        steps.append({"step": "switch to English", "status": r.status_code})
        lang, t = "en", SAY["en"]
    say("gap check", t["gap"].format(occ=occ or ("a primeira" if lang == "pt" else "the first one")))
    say("draft 1", t["draft1"])
    say("accept 1", t["accept"])
    say("draft 2", t["draft2"])
    say("reject 2", t["reject"])
    say(p["last"], t[p["last"]])
    return {**p, "session": sid, "steps": steps}


def run(out: Path) -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    os.environ.pop("ESCO_AUTH", None)
    os.environ["LINKER_PROFILE"] = "course_lines_rerank"
    os.environ["LANGFUSE_TRACING"] = "1"
    import uuid as real_uuid

    from fastapi.testclient import TestClient

    from esco_agent import tracing
    from esco_agent.web import app as app_module
    from esco_agent.web.app import Sessions, app_version, create_app
    assert tracing.enabled(), "tracing is off: LANGFUSE_TRACING=1 and the keys in .env"

    # experiment only: the session id audit-<course>, and the tag experiment:audit
    next_id = {"id": None}

    class _Uuid:
        def uuid4(self):
            return type("U", (), {"hex": next_id["id"]})() if next_id["id"] else real_uuid.uuid4()
    app_module.uuid = _Uuid()
    attrs = Sessions._trace_attributes

    def tagged(self, s):
        a = attrs(self, s)
        return {**a, "tags": [*a["tags"], "experiment:audit"]}
    Sessions._trace_attributes = tagged

    tmp = Path(tempfile.mkdtemp(prefix="audit_"))
    sessions = Sessions(results_dir=str(tmp))
    runs = []
    with TestClient(create_app(sessions)) as c:
        for i, p in enumerate(plan(), 1):
            next_id["id"] = f"audit-{p['course']}"
            print(f"session {i}/13: {p['course']} ({p['language']})", flush=True)
            r = one_session(c, p)
            s = sessions.sessions[r["session"]]
            r["chat"] = [{k: m[k] for k in ("role", "content", "grounding_issues", "t") if k in m}
                         for m in s["chat"]]
            r["language_switches"] = s.get("language_switches", [])
            runs.append(r)
            out.write_text(json.dumps({"app_version": app_version(), "linker": "course_lines_rerank",
                                       "sessions": runs}, indent=1, ensure_ascii=False), encoding="utf-8")
    print("saved", out)


SECRET_KEYS = ("scope.attributes.public_key",)   # the Langfuse project key the SDK stamps on every span


def scrub(o: dict) -> dict:
    """An observation without the Langfuse key in its metadata (saved files are committed)."""
    m = o.get("metadata")
    return {**o, "metadata": {k: v for k, v in m.items() if k not in SECRET_KEYS}} if isinstance(m, dict) else o


def fetch(sessions_file: Path, out: Path) -> None:
    """Every observation in the run's time window (so ones outside the audit's sessions or
    traces show up too) and the audit traces' scores, raw, from Langfuse. This server keeps
    no separate trace records (observations only; trace fields come with each observation:
    trace_context). Run it 10+ minutes after the sessions: the score endpoint can lag."""
    from datetime import datetime, timedelta

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    os.environ["LANGFUSE_TRACING"] = "1"
    from esco_agent import tracing
    lf = tracing.client()
    runs = json.loads(sessions_file.read_text(encoding="utf-8"))["sessions"]
    times = [datetime.fromisoformat(m["t"]) for r in runs for m in r["chat"] if m.get("t")]
    start, end = min(times) - timedelta(minutes=2), max(times) + timedelta(minutes=5)

    def pages(get, **kw):
        cursor = None
        while True:              # a page can be empty while a cursor remains: follow the cursor
            r = get(limit=100, cursor=cursor, **kw)
            yield from r.data
            cursor = getattr(getattr(r, "meta", None), "cursor", None)
            if not cursor:
                return
    obs = [scrub(o.dict()) for o in pages(lf.api.observations.get_many, from_start_time=start, to_start_time=end,
                                   fields="core,basic,time,io,usage,model,metadata,trace_context")]
    sids = {r["session"] for r in runs}
    traces = sorted({o["traceId"] for o in obs if o.get("sessionId") in sids})
    scores = [{**s.dict(), "traceId": tid} for tid in traces for s in pages(lf.api.scores.get_many, trace_id=tid,
                                                         fields="core,details")]
    out.write_text(json.dumps({"window": [str(start), str(end)], "sessions": sorted(sids),
                               "observations": obs, "trace_ids": traces, "scores": scores},
                              indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(len(obs), "observations,", len(traces), "traces,", len(scores), "scores")


# --- the analysis ---------------------------------------------------------------------------

def _t(x):
    from datetime import datetime
    return datetime.fromisoformat(str(x).replace("Z", "+00:00"))


def _dur(o) -> float | None:
    return (_t(o["endTime"]) - _t(o["startTime"])).total_seconds() if o.get("endTime") else None


def dist(pairs: list[tuple[float, str]], digits: int = 3) -> dict:
    """median, p90 (nearest rank) and max of (value, trace id) pairs, with the max's trace."""
    import math
    import statistics
    v = sorted(pairs, key=lambda x: x[0])
    if not v:
        return {"n": 0}
    return {"n": len(v), "median": round(statistics.median(x[0] for x in v), digits),
            "p90": round(v[math.ceil(0.9 * len(v)) - 1][0], digits), "max": round(v[-1][0], digits),
            "max_trace": v[-1][1]}


def _json(x):
    if isinstance(x, str):
        try:
            return json.loads(x)
        except ValueError:
            return x
    return x


_EMPTY = (None, "", "null")


def derived(o: dict) -> dict:
    """What the analysis needs from an observation's input and output, without their text:
    a hash of the input (repeated calls), each prompt message's role and length (prompt
    sizes), whether input and output exist, and a tool span's argument summary."""
    import hashlib
    inp = o.get("input")
    parts = None
    if o["type"] == "GENERATION":
        msgs = _json(inp) or []
        parts = ([{"role": m.get("role") if isinstance(m, dict) else "?",
                   "chars": len((lambda c: c if isinstance(c, str) else json.dumps(c, ensure_ascii=False))(
                       m.get("content") if isinstance(m, dict) else m))} for m in msgs]
                 if isinstance(msgs, list) else [{"role": "?", "chars": len(str(msgs))}])
    return {"input_sha1": hashlib.sha1(str(inp).encode()).hexdigest(), "input_parts": parts,
            "has_input": inp not in _EMPTY, "has_output": o.get("output") not in _EMPTY,
            "tool_args": _json(inp) if o["type"] == "TOOL" else None}


def slim(obs_file: Path, out: Path) -> None:
    """The observations file without inputs and outputs (prompts, replies, tool results),
    with derived() in their place; analyse() gives the same figures from either."""
    raw = json.loads(obs_file.read_text(encoding="utf-8"))
    raw["observations"] = [{**{k: v for k, v in scrub(o).items() if k not in ("input", "output")}, **derived(o)}
                           for o in raw["observations"]]
    raw["note"] = ("slim extract of the full observations file: input and output removed, "
                   "derived fields (eval/audit.py derived()) in their place")
    out.write_text(json.dumps(raw, indent=1, ensure_ascii=False, default=str), encoding="utf-8")


def analyse(sessions_file: Path, obs_file: Path) -> dict:
    import statistics
    from collections import Counter, defaultdict

    from esco_agent.web.intake import looks_portuguese
    runs = json.loads(sessions_file.read_text(encoding="utf-8"))["sessions"]
    raw = json.loads(obs_file.read_text(encoding="utf-8"))
    obs = [o if "input_sha1" in o else {**o, **derived(o)} for o in raw["observations"]]
    mine = [o for o in obs if o["traceId"] in set(raw["trace_ids"])]
    by_trace = defaultdict(list)
    for o in mine:
        by_trace[o["traceId"]].append(o)
    ids = {o["id"] for o in mine}
    roots = {tid: next((o for o in os_ if o["name"] in ("first turn", "chat turn") and not o.get("parentObservationId")), None)
             for tid, os_ in by_trace.items()}
    # the trace's fields: from its turn's root observation (the server keeps no trace records)
    traces = {}
    for tid, os_ in by_trace.items():
        r = roots[tid] or next((o for o in os_ if not o.get("parentObservationId")), os_[0])
        traces[tid] = {"name": r.get("traceName") or r["name"], "sessionId": r.get("sessionId"),
                       "userId": r.get("userId"), "tags": r.get("tags") or [],
                       "has_input": r["has_input"], "has_output": r["has_output"]}
    session_of = {tid: traces[tid].get("sessionId") for tid in by_trace}
    # traces in time order per session <-> the script's steps (every step but the switch)
    step_of = {}
    for r in runs:
        tids = sorted((tid for tid in by_trace if session_of[tid] == r["session"] and roots[tid]),
                      key=lambda tid: _t(roots[tid]["startTime"]))
        steps = [st for st in r["steps"] if "text" in st]
        for tid, st in zip(tids, steps):
            step_of[tid] = st["step"]
        if len(tids) != len(steps):
            step_of[f"mismatch:{r['session']}"] = [len(tids), len(steps)]
    out: dict = {"counts": {"observations_in_window": len(obs), "in_audit_traces": len(mine),
                            "traces": len(traces), "scores": len(raw["scores"]),
                            "by_type": Counter(o["type"] for o in mine)}}

    # 1. latency per type and name; per script step; gaps inside turns
    lat = defaultdict(list)
    for o in mine:
        d = _dur(o)
        if d is not None:
            lat[f"{o['type']} {o['name']}"].append((d, o["traceId"]))
    out["latency"] = {k: dist(v) for k, v in sorted(lat.items())}
    steps = defaultdict(list)
    for tid, st in step_of.items():
        if not tid.startswith("mismatch") and roots[tid]:
            steps[st].append((_dur(roots[tid]), tid))
    out["latency_per_step"] = {k: dist(v) for k, v in steps.items()}
    out["step_mismatch"] = {k: v for k, v in step_of.items() if k.startswith("mismatch")}
    work = ("GENERATION", "TOOL", "RETRIEVER", "SPAN")
    gaps, uncovered = [], defaultdict(list)
    for tid, root in roots.items():
        if not root:
            continue
        a, b = _t(root["startTime"]), _t(root["endTime"])
        iv = sorted((max(_t(o["startTime"]), a), min(_t(o["endTime"]), b), o["name"])
                    for o in by_trace[tid] if o is not root and o["type"] in work and o.get("endTime")
                    and o["name"] != "topic translation")
        cur, last_name, covered = a, "(turn start)", 0.0
        for s0, e0, name in iv:
            if s0 > cur:
                gaps.append(((s0 - cur).total_seconds(), tid, last_name, name))
            if e0 > cur:
                covered += (e0 - max(s0, cur)).total_seconds()
                cur, last_name = e0, name
        if b > cur:
            gaps.append(((b - cur).total_seconds(), tid, last_name, "(turn end)"))
        total = (b - a).total_seconds()
        uncovered[root["name"]].append((total - covered, tid))
        uncovered[root["name"] + " (share)"].append(((total - covered) / total if total else 0, tid))
    out["unrecorded_time_per_turn"] = {k: dist(v) for k, v in uncovered.items()}
    out["largest_gaps"] = [{"seconds": round(g[0], 2), "trace": g[1], "step": step_of.get(g[1]),
                            "after": g[2], "before": g[3]} for g in sorted(gaps, reverse=True)[:12]]

    # 2. tokens, cost and cache per generation kind; the largest prompts
    gens = [o for o in mine if o["type"] == "GENERATION"]
    kinds = defaultdict(list)
    for g in gens:
        kinds[g["name"]].append(g)
    tok = {}
    for k, gs in kinds.items():
        u = [g.get("usageDetails") or {} for g in gs]
        inp = [(x.get("input", 0) + x.get("input_cached_tokens", 0), g["traceId"]) for x, g in zip(u, gs)]
        tok[k] = {"calls": len(gs), "input_tokens": dist(inp),
                  "output_tokens": dist([(x.get("output", 0), g["traceId"]) for x, g in zip(u, gs)]),
                  "cost_usd": dist([(g.get("totalCost") or 0, g["traceId"]) for g in gs], 7),
                  "cost_total_usd": round(sum(g.get("totalCost") or 0 for g in gs), 6),
                  "cache_hit_pooled": round(sum(x.get("input_cached_tokens", 0) for x in u)
                                            / max(1, sum(i for i, _ in inp)), 3),
                  "cache_hit_per_call": dist([(x.get("input_cached_tokens", 0) / i if i else 0, g["traceId"])
                                              for x, (i, _), g in zip(u, inp, gs)])}
    out["generations"] = dict(sorted(tok.items(), key=lambda kv: -kv[1]["cost_total_usd"]))
    out["cost_total_usd"] = round(sum(g.get("totalCost") or 0 for g in gens), 6)
    out["price"] = Counter((_json(g.get("metadata")) or {}).get("price") for g in gens)

    def anatomy(g):
        return g["input_parts"] or []
    big = sorted(gens, key=lambda g: -((g.get("usageDetails") or {}).get("input", 0)
                                        + (g.get("usageDetails") or {}).get("input_cached_tokens", 0)))[:6]
    out["largest_prompts"] = []
    for g in big:
        parts = anatomy(g)
        u = g.get("usageDetails") or {}
        sysm = next((p for p in parts if p.get("role") == "system"), None)
        out["largest_prompts"].append({
            "name": g["name"], "trace": g["traceId"], "step": step_of.get(g["traceId"]),
            "session": session_of.get(g["traceId"]),
            "input_tokens": u.get("input", 0) + u.get("input_cached_tokens", 0),
            "cached": u.get("input_cached_tokens", 0), "messages": len(parts),
            "chars_by_role": dict(Counter({p.get("role"): 0 for p in parts}) + Counter(
                {r: sum(p["chars"] for p in parts if p.get("role") == r) for r in {p.get("role") for p in parts}})),
            "system_chars": sysm and sysm["chars"],
            "largest_messages": sorted(parts, key=lambda p: -p["chars"])[:3]})
    # the conversation's system message (rules + CURRENT STATE) across all calls
    sys_chars = [(next((p["chars"] for p in anatomy(g) if p.get("role") == "system"), 0), g["traceId"])
                 for g in kinds.get("conversation", [])]
    out["conversation_system_message_chars"] = dist(sys_chars)

    # 3. errors, warnings, retries, timeouts, degraded turns, grounding
    out["levels"] = Counter(o["level"] for o in mine)
    out["not_default_level"] = [{"type": o["type"], "name": o["name"], "level": o["level"],
                                 "status": (o.get("statusMessage") or "")[:200], "trace": o["traceId"],
                                 "step": step_of.get(o["traceId"])}
                                for o in mine if o["level"] != "DEFAULT"]
    out["retries"] = [{"name": g["name"], "trace": g["traceId"], "retries": (_json(g.get("metadata")) or {}).get("retries")}
                      for g in gens if (_json(g.get("metadata")) or {}).get("retries")]
    sc = defaultdict(list)
    for s_ in raw["scores"]:
        sc[s_["name"]].append(s_)
    out["scores"] = {k: {"n": len(v), "values": Counter(str(x.get("value")) for x in v)} for k, v in sc.items()}
    out["scores_flagged"] = [{"name": x["name"], "value": x.get("value"), "comment": x.get("comment"),
                              "trace": x.get("traceId"), "step": step_of.get(x.get("traceId")),
                              "session": session_of.get(x.get("traceId"))}
                             for x in raw["scores"]
                             if (x["name"] == "grounded" and x.get("value") in (0, 0.0, False))
                             or (x["name"] == "linker_degraded" and x.get("value") in (1, 1.0, True))
                             or (x["name"] == "llm_timeouts" and (x.get("value") or 0) > 0)]
    traced_turns = [tid for tid, r in roots.items() if r]
    out["turns_without_scores"] = {k: [tid for tid in traced_turns if k not in {x["name"] for x in raw["scores"]
                                                                              if x.get("traceId") == tid}]
                                   for k in ("linker_degraded", "llm_timeouts")}
    chat_turns = [tid for tid in traced_turns if roots[tid]["name"] == "chat turn"]
    out["chat_turns_without_grounded"] = [
        {"trace": tid, "step": step_of.get(tid)} for tid in chat_turns
        if "grounded" not in {x["name"] for x in raw["scores"] if x.get("traceId") == tid}]

    # 4. structure
    out["generations_without_cost"] = [{"name": g["name"], "trace": g["traceId"]} for g in gens if not g.get("totalCost")]
    out["generations_without_model"] = [{"name": g["name"], "trace": g["traceId"]} for g in gens if not g.get("model")]
    out["observations_missing_session_or_user"] = Counter(
        f"{o['type']} {o['name']}" for o in mine if not o.get("sessionId") or not o.get("userId"))
    out["observations_missing_audit_tag"] = Counter(
        f"{o['type']} {o['name']}" for o in mine if "experiment:audit" not in (o.get("tags") or []))
    # streamed replies: time to the first token
    out["conversation_time_to_first_token"] = dist([
        ((_t(g["completionStartTime"]) - _t(g["startTime"])).total_seconds(), g["traceId"])
        for g in mine if g["type"] == "GENERATION" and g["name"] == "conversation" and g.get("completionStartTime")])
    out["traces_missing"] = {
        "session": [t for t, x in traces.items() if not x.get("sessionId")],
        "user": [t for t, x in traces.items() if not x.get("userId")],
        "tag experiment:audit": [t for t, x in traces.items() if "experiment:audit" not in (x.get("tags") or [])],
        "output": [{"trace": t, "name": x.get("name"), "step": step_of.get(t)} for t, x in traces.items()
                   if not x["has_output"]],
        "input": [t for t, x in traces.items() if not x["has_input"]]}
    out["observations_outside_audit_traces"] = Counter(f"{o['type']} {o['name']}" for o in obs if o["traceId"] not in traces)
    out["observations_with_missing_parent"] = [{"name": o["name"], "trace": o["traceId"]} for o in mine
                                               if o.get("parentObservationId") and o["parentObservationId"] not in ids]
    out["roots_per_trace"] = Counter(" + ".join(sorted(o["name"] for o in os_ if not o.get("parentObservationId")))
                                     for os_ in by_trace.values())
    dup = Counter()
    dup_ex = {}
    for tid, os_ in by_trace.items():
        seen = Counter()
        for o in os_:
            if o["type"] in ("TOOL", "GENERATION"):
                key = (o["type"], o["name"], o["input_sha1"])
                seen[key] += 1
        for (ty, name, _), n in seen.items():
            if n > 1:
                dup[f"{ty} {name}"] += n - 1
                dup_ex.setdefault(f"{ty} {name}", []).append({"trace": tid, "step": step_of.get(tid), "times": n})
    out["repeated_calls_same_input_in_a_trace"] = {"extra_calls": dup, "examples": {k: v[:4] for k, v in dup_ex.items()}}
    seq = defaultdict(list)
    for tid, os_ in by_trace.items():
        sib = defaultdict(list)
        for o in os_:
            if o["type"] in ("TOOL", "GENERATION") and o.get("endTime"):
                sib[(o.get("parentObservationId"), o["type"], o["name"])].append(o)
        for (parent, ty, name), group in sib.items():
            if len(group) < 2:
                continue
            group.sort(key=lambda o: _t(o["startTime"]))
            overlap = any(_t(b["startTime"]) < _t(a["endTime"]) for a, b in zip(group, group[1:]))
            span = (_t(max(group, key=lambda o: _t(o["endTime"]))["endTime"]) - _t(group[0]["startTime"])).total_seconds()
            seq[f"{ty} {name}"].append({"trace": tid, "step": step_of.get(tid), "calls": len(group),
                                        "parallel": overlap, "sum_s": round(sum(_dur(o) for o in group), 2),
                                        "wall_s": round(span, 2)})
    out["sibling_calls"] = {k: {"groups": len(v), "sequential_groups": sum(not g["parallel"] for g in v),
                                "sequential_sum_s": dist([(g["sum_s"], g["trace"]) for g in v if not g["parallel"]]),
                                "examples": sorted(v, key=lambda g: -g["sum_s"])[:3]} for k, v in seq.items()}

    # 5. behaviour, from the replies the teacher saw
    replies, wrong_lang, lengths = [], [], []
    for r in runs:
        lang = r["language"]
        chat = r["chat"]
        switch_t = r["language_switches"][0]["t"] if r["language_switches"] else None
        for m in chat:
            if m["role"] != "assistant" or not m.get("t"):
                continue
            want = "en" if switch_t and m["t"] > switch_t else lang
            text = m["content"]
            lengths.append((len(text), r["session"]))
            # the reply's own words: quotes of the (English) page and ESCO texts left out
            own = re.sub(r'"[^"]*"|“[^”]*”|«[^»]*»', " ", text)
            got = "pt" if looks_portuguese(own) else "en"
            if got != want:
                wrong_lang.append({"session": r["session"], "want": want, "reply": text[:160]})
            replies.append(m)
    out["reply_chars"] = dist(lengths)
    out["empty_replies"] = sum(1 for m in replies if not m["content"].strip())
    out["replies_in_wrong_language"] = wrong_lang
    out["grounding_issue_kinds_in_session_logs"] = Counter(
        i["kind"] for r in runs for m in r["chat"] for i in (m.get("grounding_issues") or []))
    out["grounding_issues_by_session"] = {r["session"]: [i for m in r["chat"] for i in (m.get("grounding_issues") or [])]
                                          for r in runs if any(m.get("grounding_issues") for m in r["chat"])}
    # each scripted step: the tools the turn called (with arguments) and the reply's start
    turn_tools = defaultdict(list)
    for tid, os_ in by_trace.items():
        for o in sorted(os_, key=lambda o: _t(o["startTime"])):
            if o["type"] == "TOOL" and o["name"] in ("update_skill_list", "add_not_in_text", "find_skills",
                                                      "find_occupations", "check_occupation_gap",
                                                      "suggest_text_change", "decide_text_change"):
                turn_tools[tid].append(f"{o['name']} {str(o['tool_args'])[:140]}")
    out["steps"] = {}
    for r in runs:
        tids = sorted((tid for tid in by_trace if session_of[tid] == r["session"] and roots[tid]),
                      key=lambda tid: _t(roots[tid]["startTime"]))
        said, cur = [], None
        for m in r["chat"]:
            if m["role"] == "user":
                cur = []
                said.append(cur)
            elif cur is not None:
                cur.append(m["content"])
        out["steps"][r["session"]] = [{"step": step_of.get(tid), "tools": turn_tools.get(tid, []),
                                       "reply": "\n\n".join(said[i] if i < len(said) else [])[:300]}
                                      for i, tid in enumerate(tids)]
    # the cold start: the first link_text of each session's first turn against the rest
    cold = []
    for r in runs:
        ft = next((tid for tid in by_trace if session_of[tid] == r["session"] and roots[tid]
                   and roots[tid]["name"] == "first turn"), None)
        lt = sorted((o for o in by_trace.get(ft, []) if o["type"] == "TOOL" and o["name"] == "link_text"),
                    key=lambda o: _t(o["startTime"]))
        if lt:
            rest = [_dur(o) for o in lt[1:]]
            cold.append({"session": r["session"], "trace": ft, "calls": len(lt), "first_s": round(_dur(lt[0]), 2),
                         "rest_median_s": round(statistics.median(rest), 2) if rest else None,
                         "rest_max_s": round(max(rest), 2) if rest else None,
                         "first_turn_s": round(_dur(roots[ft]), 1)})
    out["cold_start"] = cold
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", type=Path, required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--sessions", type=Path, required=True)
    f.add_argument("--out", type=Path, required=True)
    sl = sub.add_parser("slim")
    sl.add_argument("--observations", type=Path, required=True)
    sl.add_argument("--out", type=Path, required=True)
    n = sub.add_parser("analyse")
    n.add_argument("--sessions", type=Path, required=True)
    n.add_argument("--observations", type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "run":
        if a.out.exists():
            sys.exit(f"{a.out} exists")
        run(a.out)
    elif a.cmd == "fetch":
        fetch(a.sessions, a.out)
    elif a.cmd == "slim":
        slim(a.observations, a.out)
    else:
        print(json.dumps(analyse(a.sessions, a.observations), indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
