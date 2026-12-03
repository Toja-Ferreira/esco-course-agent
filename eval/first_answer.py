"""The first answer as a short summary instead of the full list: prompt size per turn,
before and after, and whether references by number still work (3 Dec audit, finding 9).

Three Portuguese sessions through the real app (TestClient), each in both arms,
interleaved per course, with a unique random tag at the start of the system prompt
(no session reuses another's cache): "before" puts the old first answer back (the full
numbered list with evidence, patched here only), "after" is the app's. The script uses
numbers: why number 2, keep 1 and 3 and remove 2, why number 4, and occupations. Every
conversation call's input tokens are recorded per turn (DeepSeek's usage, no Langfuse).
Checks per session: the "why" replies name the skill with that number and quote its full
definition; the keep/remove turn sets exactly those numbers; the grounding check's issues.

    python eval/first_answer.py --out results/<date>_first_answer.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
COURSES = ("compiladores", "energia-nos-edificios", "legislacao-e-administracao-urbanistica")
SCRIPT = [("why 2", "Porquê a número 2?"),
          ("keep 1 and 3, remove 2", "Manter 1 e 3; remover a 2: a unidade curricular não ensina isso."),
          ("why 4", "Porquê a número 4?"),
          ("occupations", "Que ocupações estão relacionadas com esta lista?")]
ARM = {"arm": "after", "tag": None, "turn": None}
CALLS: list[dict] = []


# the first answer's texts before the summary (assistant.TEXT at commit 202d995)
TEXT_BEFORE = {
    "en": {
        "intro": "I read the course ({sections}) and found {n} ESCO skills that the text supports:",
        "none": "I read the course ({sections}) but found no ESCO skill that the text clearly supports.",
        "ask": ("Tell me which to keep (for example \"keep 1, 2 and 4\") or use the Keep / Remove "
                "buttons in the list, ask \"why number 3?\", or ask \"anything on …?\" for a "
                "topic you expected to see."),
    },
    "pt": {
        "intro": "Li a unidade curricular ({sections}) e encontrei {n} competências ESCO que o texto suporta:",
        "none": "Li a unidade curricular ({sections}), mas não encontrei nenhuma competência ESCO que o texto suporte claramente.",
        "ask": ("Diga-me quais quer manter (por exemplo \"manter 1, 2 e 4\") ou use os botões "
                "Manter / Remover na lista, pergunte \"porquê a número 3?\", ou pergunte \"há "
                "alguma coisa sobre …?\" para um tema que esperava ver."),
    },
}


def old_first_answer(known, sections, language):
    """The first answer before 3 Dec (commit 202d995): the whole numbered list."""
    from esco_agent import names
    from esco_agent.assistant import _evidence_text
    t = TEXT_BEFORE[language]
    secs = ", ".join(sections)
    if not known:
        return t["none"].format(sections=secs) + "\n\n" + t["ask"]
    lines = [t["intro"].format(sections=secs, n=len(known)), ""]
    for n, s in enumerate(known, 1):
        lines.append(f"{n}. **{names.name(s['id'], s['label'], language)}** - {_evidence_text(s, 140)}")
    return "\n".join(lines + ["", t["ask"]])


def patch() -> None:
    from esco_agent import assistant, llm_calls
    from prompt_cache import experiment_messages
    real_call, real_first = llm_calls.call, assistant.format_first_answer

    async def call(llm, messages, name, streamed=False):
        if name == "conversation":
            messages = experiment_messages(messages, "before", ARM["tag"])     # the app's order, tagged
        reply = await real_call(llm, messages, name, streamed)
        if name == "conversation":
            u = getattr(reply, "usage_metadata", None) or {}
            text = lambda m: m.content if isinstance(m.content, str) else json.dumps(m.content)
            CALLS.append({"arm": ARM["arm"], "course": ARM["course"], "turn": ARM["turn"],
                          "input_tokens": u.get("input_tokens"),
                          "cached": (u.get("input_token_details") or {}).get("cache_read"),
                          "system_chars": len(text(messages[0])),
                          "history_chars": sum(len(text(m)) for m in messages[1:])})
        return reply

    def first(known, sections, language):
        return (old_first_answer if ARM["arm"] == "before" else real_first)(known, sections, language)
    llm_calls.call = call
    assistant.format_first_answer = first


def one(c, sessions, course: str) -> dict:
    import audit
    from esco_agent import names
    title = course.replace("-", " ").title()
    sid = c.post("/api/session", json={"email": "first-answer@test.example", "language": "pt",
                                       "expected": title, "course_name": title}).json()["session"]
    steps = []
    for step, text in [("first turn", audit.page_of(course))] + SCRIPT:
        ARM["turn"] = step
        t0 = time.monotonic()
        r = c.post("/api/message", json={"session": sid, "text": text})
        steps.append({"step": step, "status": r.status_code, "seconds": round(time.monotonic() - t0, 1)})
        print(f"  {ARM['arm']} {course[:16]} {step}: {steps[-1]['seconds']} s ({r.status_code})", flush=True)
        if step == "first turn":
            known = r.json()["skills"]               # the side list, numbered
    s = sessions.sessions[sid]
    chat = s["chat"]
    replies = {}
    i = 0
    for m in chat:
        if m["role"] == "user":
            i += 1
        elif i >= 1 and m["role"] == "assistant":
            replies.setdefault(i, []).append(m)
    by_step = {step: replies.get(k + 1, []) for k, (step, _) in enumerate([("first turn", "")] + SCRIPT)}
    reply = lambda step: "\n\n".join(m["content"] for m in by_step[step])
    import asyncio
    state = asyncio.run(_state(sessions, s))
    final = {n: k["status"] for n, k in enumerate(state["known"], 1)}

    def why_ok(step, n):
        k = state["known"][n - 1]
        text = reply(step)
        name = names.name(k["id"], k["label"], "pt")
        definition = names.described(k["id"], k["description"], "pt")
        flat = lambda x: " ".join(x.split())        # ESCO's pt definitions can end in "\n\t"
        return {"names_skill": name.lower() in text.lower(), "full_definition": flat(definition) in flat(text),
                "number": n, "skill": name}
    return {"arm": ARM["arm"], "course": course, "session": sid, "steps": steps,
            "first_answer_chars": len(reply("first turn")), "skills": len(known),
            "why_2": why_ok("why 2", 2), "why_4": why_ok("why 4", 4),
            "keep_remove": {"1": final.get(1), "2": final.get(2), "3": final.get(3)},
            "grounding_issues": [i for m in chat for i in (m.get("grounding_issues") or [])],
            "replies": {step: reply(step) for step, _ in SCRIPT}}


async def _state(sessions, s):
    return await sessions._state(s)


def main() -> None:
    from dotenv import load_dotenv
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--courses", nargs="*", default=list(COURSES))
    args = a.parse_args()
    load_dotenv(ROOT / ".env")
    os.environ.pop("ESCO_AUTH", None)
    os.environ.pop("LANGFUSE_TRACING", None)
    os.environ["LINKER_PROFILE"] = "course_lines_rerank"
    from fastapi.testclient import TestClient

    from esco_agent.web.app import Sessions, app_version, create_app
    patch()
    sessions = Sessions(results_dir=tempfile.mkdtemp(prefix="first_answer_"))
    runs = []
    with TestClient(create_app(sessions)) as c:
        for i, course in enumerate(args.courses):
            for arm in (("before", "after") if i % 2 == 0 else ("after", "before")):
                ARM.update(arm=arm, tag=uuid.uuid4().hex, course=course)
                runs.append(one(c, sessions, course))
    for r in runs:
        r["calls"] = [x for x in CALLS if x["arm"] == r["arm"] and x["course"] == r["course"]]
    args.out.write_text(json.dumps({"app_version": app_version(), "linker": "course_lines_rerank",
                                    "runs": runs}, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in runs:
        per_turn = {}
        for x in r["calls"]:
            per_turn.setdefault(x["turn"], []).append(x["input_tokens"])
        print(r["arm"], r["course"][:16], "first answer", r["first_answer_chars"], "chars;",
              {t: v for t, v in per_turn.items()}, "why2", r["why_2"], "why4", r["why_4"],
              "keep/remove", r["keep_remove"], "issues", len(r["grounding_issues"]))


if __name__ == "__main__":
    main()
