"""The skill assistant's web page: a small API over the assistant graph, and one
static page (static/index.html) that calls it.

    python -m esco_agent.web            # http://127.0.0.1:8000

One process serves every visitor. It starts ONE ESCO MCP server (the models load
once) and builds ONE graph; each visitor gets their own conversation thread.
The session file under results/sessions/ is rewritten after every change.

Flow (see the spec's page design):
  1. POST /api/session    email (stored only as a salted hash), language and the
                          teacher's expected skills, which never reach the assistant
  2. POST /api/message    intake (fixed messages: course name, learning outcomes,
                          contents), then the first suggestions, then the conversation
     POST /api/skill      keep / remove a skill from the list panel
     POST /api/review     the review design only (REVIEW_DESIGN=1): the answer on one card
     POST /api/review/done   the review is complete: the conversation opens
  3. POST /api/finish     the review data for the closing questions
     POST /api/answers    the closing questions
     GET  /api/download/{id}   the session file

Environment: DEEPSEEK_API_KEY, DEEPSEEK_MODEL, ESCO_DATA_DIR as for the command
line; HOST, PORT; ESCO_WEB_USER + ESCO_WEB_PASSWORD to require a login;
ESCO_SALT for the email hash (default: a random salt kept in results/.salt, so
the same email gives the same hash across restarts; keep that file).
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import functools
import hashlib
import hmac
import json
import time
import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from langchain_core.messages import HumanMessage
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from esco_agent import linker_use, llm_calls, names, review, tracing, usage
from esco_agent.assistant import MAX_NOTE, insert_text, place_by_number, settle_changes, split_at, REJECT_REASONS, SKILL_URI, _now, change_source, course_message, export
from esco_agent.grounding import check_reply
from esco_agent.suggest import course_text
from esco_core import linker_settings

log = logging.getLogger("esco_agent.web")
from esco_agent.web import auth, intake, pof_auth
from esco_agent.web.questionnaire import check_answers, questions

STATIC = Path(__file__).parent / "static"
MAX_MESSAGE_CHARS = 2000
MAX_TURNS = 40                  # conversation messages per session, after intake
DAILY_LIMIT = int(os.environ.get("ESCO_DAILY_LIMIT", "400"))   # model turns per day, all users
ESCO_PAGE = "https://esco.ec.europa.eu/en/classification/skill?uri="
OCCUPATION_PAGE = "https://esco.ec.europa.eu/en/classification/occupation?uri="
OCCUPATION_URI = "http://data.europa.eu/esco/occupation/"


FAMILIARITY = ("none", "low", "medium", "high")    # "Have you used ESCO before?" -> how well
UI_EVENTS = {"open": ("skill", "text_change", "occupation", "before_after", "more"),
             "button": ("occupation_gap",       # "Aproximar a UC desta ocupação"
                        "ask_expected")}        # the review design: "Perguntar à ESCO" on an item of the teacher's own list
MAX_UI_EVENTS = 3000


class Problem(Exception):
    """Something the visitor should be told; becomes an HTTP 400 with this text."""


def app_version() -> dict:
    """Which code a session ran on: the git commit (passed into the Docker build, or
    read from a checkout) and a hash of the package's own files, which needs neither."""
    import subprocess
    package = Path(__file__).resolve().parents[1]
    h = hashlib.sha256()
    for f in sorted(p for p in package.rglob("*") if p.suffix in (".py", ".html") and p.is_file()):
        h.update(f.relative_to(package).as_posix().encode()); h.update(f.read_bytes())
    commit = os.environ.get("ESCO_VERSION", "").strip()
    if not commit or commit == "unknown":
        try:
            commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=package,
                                    capture_output=True, text=True, timeout=5).stdout.strip()
        except Exception:
            commit = ""
    return {"commit": commit or None, "code": h.hexdigest()[:12]}


VERSION = app_version()


# --- identity -----------------------------------------------------------------

def load_salt(results_dir: str) -> bytes:
    if os.environ.get("ESCO_SALT"):
        return os.environ["ESCO_SALT"].encode()
    path = Path(results_dir) / ".salt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(16))
    return path.read_text().strip().encode()


def hash_email(email: str, salt: bytes) -> str:
    return hmac.new(salt, email.strip().lower().encode(), hashlib.sha256).hexdigest()[:16]


# --- what the page shows ------------------------------------------------------

def sections_after(state: dict) -> dict:
    """The sections that have accepted text changes, with the new text where the check
    put it (after its line, or at the end). The course page itself is never changed."""
    out = {}
    for c in state.get("text_changes") or []:
        if c["status"] == "accepted":
            base = out.get(c["section"], (state.get("sections") or {}).get(c["section"], ""))
            after = review.enabled() and place_by_number(c["text"], base)     # 2.8 after an accepted 2.7
            out[c["section"]] = insert_text(base, c["text"], after or c.get("after"))
    return out


REASON_WORDS = {
    "pt": {"not_in_text": "não está no texto", "not_taught": "a UC não ensina isto",
           "misleading_name": "o nome engana", "other": "outro motivo",
           "not_wanted": "não a quer na lista"},
    "en": {"not_in_text": "not in the text", "not_taught": "the course doesn't teach it",
           "misleading_name": "the name is misleading", "other": "another reason",
           "not_wanted": "not wanted on the list"}}


def _english(i: str, label: str) -> str:
    return label


def gap_now(gap: dict | None, known: list[dict], name=_english) -> dict | None:
    """An occupation's gap against the list as it is now (not as it was when checked)."""
    if not gap or not isinstance(gap.get("essential"), list):
        return gap
    number = {s["id"]: n for n, s in enumerate(known, 1)}
    on_list, in_text, missing = 0, [], []
    for sk in gap["essential"]:
        n = number.get(sk["id"])
        if n and known[n - 1]["status"] == "accepted":
            on_list += 1
        elif n and sk["in_text"]:
            in_text.append({"number": n, "label": name(sk["id"], sk["label"])})
        else:
            missing.append(name(sk["id"], sk["label"]))
    return {"essential": len(gap["essential"]), "on_list": on_list,
            "in_text": in_text, "not_in_text": missing}


def essential_now(essential: list[dict], known: list[dict], name=_english) -> list[dict]:
    """An occupation's essential skills, those on the list now first, with their numbers."""
    number = {s["id"]: n for n, s in enumerate(known, 1)}
    out = [{"label": name(sk["id"], sk["label"]), "number": number.get(sk["id"]),
            "on_list": bool(number.get(sk["id"]) and known[number[sk["id"]] - 1]["status"] == "accepted")}
           for sk in essential]
    return sorted(out, key=lambda sk: not sk["on_list"])


def review_cards(state: dict, answers: dict, language: str) -> list[dict]:
    """The review's cards, in the order shown, with the teacher's answers so far. Nothing here says
    which were drawn at random. Every cited sentence is given, as the labellers saw them."""
    out = []
    for n, s in enumerate(state.get("known") or [], 1):
        if s.get("more"):
            continue
        a = answers.get(s["id"]) or {}
        out.append({"number": n, "label": names.name(s["id"], s["label"], language),
                    "definition": names.described(s["id"], s["description"], language),
                    "evidence": [{"section": e["section"], "text": e["text"]} for e in s["evidence"]],
                    "url": ESCO_PAGE + quote(SKILL_URI + s["id"], safe=""),
                    "answer": a.get("answer"), "page_error": bool(a.get("page_error")),
                    "on_list": a.get("on_list")})
    return out


def panel(state: dict, language: str | None = None) -> dict:
    """The skill list and suggested text changes, as the page renders them: every ESCO
    name and description in the session's language (`language`, else the state's), the
    same names the assistant is given. Search, judge and logs keep the English label."""
    language = language or state.get("language")

    def name(i: str, label: str) -> str:
        return names.name(i, label, language)

    def described(i: str, text: str) -> str:
        return names.described(i, text, language)

    skills, changes_by_no = [], dict(enumerate(state.get("text_changes") or [], 1))
    accepted_changes = {n for n, c in changes_by_no.items() if c["status"] == "accepted"}
    for n, s in enumerate(state.get("known") or [], 1):
        # its evidence is an accepted change, not applied to the page yet (pills on the card)
        by_change = change_source(s, accepted_changes)
        # not on the page yet, but an accepted text change that passed its check shows it
        c = changes_by_no.get(s.get("text_change"))
        from_change = ({"change": s["text_change"], "section": c["section"], "text": c["text"]}
                       if c and c["status"] == "accepted" and c["verified"] else None)
        skills.append({
            "change_evidence": from_change,
            "from_change": by_change[1] if by_change and by_change[0] == "target" else None,
            "after_change": by_change[1] if by_change and by_change[0] == "after" else None,
            "number": n, "label": name(s["id"], s["label"]),
            "type": s["type"], "status": s["status"],
            "reuse": s.get("reuse", ""), "reject_reason": s.get("reject_reason"),
            "reject_note": s.get("reject_note"), "in_text": s["in_text"], "definition": described(s["id"], s["description"]),
            "evidence": [{"section": e["section"], "text": e["text"]} for e in s["evidence"][:3]],
            "url": ESCO_PAGE + quote(SKILL_URI + s["id"], safe=""),
            # the review design only: under "More suggestions"; the answer given in the review
            **({"more": True} if s.get("more") and s["status"] == "pending" else {}),
            **({"answer": s["answer"], "page_error": bool(s.get("page_error"))} if s.get("answer") else {}),
            # on the list when the review ended; the sentences quoted in the review for "the page doesn't show it"
            **({"listed": True} if s.get("listed") else {}),
            **({"quoted": [{"section": e["section"], "text": e["text"]} for e in s["quoted"]]} if s.get("quoted") else {}),
        })
    skill_no = {s["id"]: n for n, s in enumerate(state.get("known") or [], 1)}
    changes = [{"number": n, "label": name(c.get("skill_id"), c["label"]),
                "mode": c.get("mode", "show"),
                "skill_number": skill_no.get(c.get("skill_id")),
                "edited": bool(c.get("edited_by_teacher")),
                "add_to_course": c.get("add_to_course") or [], "section": c["section"],
                "section_text": (state.get("sections") or {}).get(c["section"], ""),
                # the section around the new text, to show it in place
                "around": split_at((state.get("sections") or {}).get(c["section"], ""), c.get("after")),
                "definition": described(c.get("skill_id"), c.get("definition", "")),
                "text": c["text"], "verified": c["verified"], "reason": c.get("reason", ""),
                "status": c["status"]}
               for n, c in enumerate(state.get("text_changes") or [], 1)]
    occupations = [{"rank": r, "label": name(o["id"], o["label"]),
                    "isco_group": o.get("isco_group", ""),
                    "matched_on": [name(m["id"], m["label"]) for m in o.get("top_matching_skills", [])][:4],
                    "url": OCCUPATION_PAGE + quote(OCCUPATION_URI + o["id"], safe=""),
                    "description": described(o["id"], o.get("description", "")),
                    "essential": essential_now(o.get("essential") or [], state.get("known") or [], name),
                    "gap": gap_now(o.get("gap"), state.get("known") or [], name)}
                   for r, o in enumerate(state.get("occupations") or [], 1)]
    return {"skills": skills, "text_changes": changes, "occupations": occupations}


# --- suggested next messages ----------------------------------------------------

# shown when the first turn could not finish (the model stalled twice)
RETRY_FIRST_TURN = {"pt": "Tentar novamente", "en": "Try again"}

CHIPS = {
    "pt": {"keep_all": "Manter todas as sugeridas",
           "keep_these": "Manter as números {numbers}",
           "why": "Porquê a número {n}?",
           "topic": "Procurar na ESCO: «{topic}»",
           "anything": "Procurar outro tema na ESCO: ",
           "jobs": "Que ocupações estão relacionadas com esta lista?",
           "gap": "O que falta para {occupation}?",
           "text": "Sugere texto para cobrir «{skill}»",
           "teach": "Sugere uma alteração para a UC passar a ensinar «{skill}»",
           "accept_change": "Aceito a alteração {n}",
           "reword_change": "Quero reescrever a alteração {n}: "},
    "en": {"keep_all": "Keep all the suggested ones",
           "keep_these": "Keep numbers {numbers}",
           "why": "Why number {n}?",
           "topic": "Search ESCO for \"{topic}\"",
           "anything": "Search ESCO for another topic: ",
           "jobs": "Which occupations does this list relate to?",
           "gap": "What is missing for {occupation}?",
           "text": "Suggest text to cover \"{skill}\"",
           "teach": "Suggest a change so the course starts teaching \"{skill}\"",
           "accept_change": "I accept text change {n}",
           "reword_change": "I want to reword text change {n}: "},
}
MAX_CHIPS = 5
MAX_TOPIC_WORDS = 4         # longer search phrases read as the model's, not the teacher's
GENERIC_START = ("understand ", "implement ", "design ", "apply ", "analyse ", "analyze ",
                 "develop ", "use ", "learn ", "identify ")



# a sentence that says the skills in it have nothing to do with the course
UNRELATED = re.compile(r"(não|nao)\s+(têm|tem|estão|está)\s+relaç|sem relação|não\s+(se\s+)?relaciona"
                       r"|nada a ver|unrelated|not related|no relation|nothing to do with|irrelevant",
                       re.I)


def presented(label: str, reply: str) -> bool:
    """Whether the reply names the skill in a sentence that doesn't call it unrelated
    ("…não têm relação com a UC (por exemplo, "manipulate puppets")")."""
    return any(label.lower() in part.lower() and not UNRELATED.search(part)
               for part in re.split(r"\n+|(?<=[.!?])\s+(?=[A-ZÀ-Ý*\"«-])", reply))


def covered_by_list(topic: str, accepted: list[dict]) -> bool:
    """A topic a skill on the list already covers: one of the phrases that found it, or
    every word of the topic in its (English) name ("regular expressions" and "utilise
    regular expressions")."""
    words = [w for w in re.findall(r"\w+", topic.casefold()) if len(w) > 2]
    for k in accepted:
        if topic in (k.get("found_by") or []) or k.get("origin") == f"search '{topic}'":
            return True
        label = set(re.findall(r"\w+", k["label"].casefold()))
        if words and all(w in label for w in words):
            return True
    return False


def chip_topics(state: dict, accepted: list[dict] | None = None) -> list[str]:
    """The first turn's search phrases that may be offered as a topic chip, best first:
    a topic that led to no suggestion and hasn't been searched since, often a real miss
    ("manipulate DNA"). Short specific phrases first (long ones read as the model's
    wording). Every condition only removes topics as the session goes on, so these
    include every topic a later chip can offer: only they are translated."""
    known = state.get("known") or []
    if accepted is None:
        accepted = [k for k in known if k["status"] == "accepted"]
    found_by = {k["origin"] for k in known}
    searched = {e["topic"].lower() for e in state.get("events") or [] if e.get("type") == "search"}
    # one plain word ("mean", from "mean, median, variance") is no topic; a name ("Matplotlib", "SQL") can be
    topics = [q for q in state.get("queries") or []
              if f"search '{q}'" not in found_by and q.lower() not in searched
              and (len(q.split()) > 1 or q != q.lower() or any(ch.isdigit() for ch in q))
              and len(q.split()) <= MAX_TOPIC_WORDS and not covered_by_list(q, accepted)]
    return sorted(topics, key=lambda q: (q.lower().startswith(GENERIC_START), len(q.split())))


def suggestions(state: dict, language: str, asked: set[str] | None = None,
                topic_names: dict[str, str] | None = None) -> list[dict]:
    """Next messages worth offering, chosen by rules from the conversation's state
    (no LLM call: instant, free, and the same for every teacher in the same state).
    asked: the teacher's earlier messages, lower-cased, so nothing is offered twice.
    "send": True sends on click; otherwise the text is put in the box to finish."""
    c = CHIPS[language if language in CHIPS else "en"]
    if review.enabled():
        c = {k: in_review_words(v) for k, v in c.items()}
    asked = asked or set()
    known = state.get("known") or []
    if not known and not state.get("queries"):
        return []
    out = []

    def add(key, text, send=True, **extra):
        if (len(out) < MAX_CHIPS and text.strip().lower() not in asked
                and all(x["text"] != text for x in out)):
            out.append({"key": key, "text": text, "send": send, **extra})

    def nm(x) -> str:                    # ESCO names in the session's language
        return names.name(x.get("id") or x.get("skill_id"), x["label"], language)

    changed = {ch["skill_id"] for ch in state.get("text_changes") or []}
    # text is offered only for a skill the last reply presented as relevant to the course
    reply = next((m.content for m in reversed(state.get("messages") or [])
                  if m.type == "ai" and isinstance(m.content, str) and m.content.strip()), "")
    # a text change waiting for a decision comes first (a failed one can't be accepted as is;
    # if it only described what the course already does, the way on is to teach the skill)
    for n, ch in enumerate(state.get("text_changes") or [], 1):
        if ch["status"] in ("proposed", "failed"):
            if ch["status"] == "proposed":
                add("accept_change", c["accept_change"].format(n=n))
            elif ch.get("mode", "show") == "show" and ch.get("label"):
                add("teach", c["teach"].format(skill=nm(ch)))
            add("reword_change", c["reword_change"].format(n=n), send=False)
            break
    # the latest search found ESCO skills the text doesn't show: offer text for the first
    searches = [e["topic"] for e in state.get("events") or [] if e.get("type") == "search"]
    if searches:
        origin = f"search '{searches[-1]}'"
        for skill in (state.get("offered") or {}).values():
            if (skill.get("origin") == origin and skill["id"] not in changed
                    and presented(nm(skill), reply)):
                add("text", c["text"].format(skill=nm(skill)))
                break
    # not the ones answered in the review or under "More suggestions" (the review design)
    pending = [n for n, k in enumerate(known, 1) if k["status"] == "pending" and "cap" not in k]
    accepted = [k for k in known if k["status"] == "accepted"]
    for n in pending:                          # the first undecided one not asked about yet
        if c["why"].format(n=n).lower() not in asked:
            add("why", c["why"].format(n=n))
            break
    if len(pending) > 1:
        # by number after a review: "all" also took in the skills answered "not sure" there
        add("keep_all", c["keep_these"].format(numbers=", ".join(map(str, pending)))
            if any("cap" in k for k in known) else c["keep_all"])
    occupations = state.get("occupations") or []
    if accepted and not occupations:
        add("jobs", c["jobs"])
    if occupations:
        add("gap", c["gap"].format(occupation=nm(occupations[0])))
    # a skill an occupation needs that the text doesn't show: offer a text change
    for skill in (state.get("offered") or {}).values():
        if (skill["origin"].startswith("required by") and skill["id"] not in changed
                and presented(nm(skill), reply)):
            add("text", c["text"].format(skill=nm(skill)))
            break
    # a missed topic from the first turn (chip_topics), offered as a search, not a question
    for q in chip_topics(state, accepted):
        # shown in the session's language, searched with the English phrase ("topic");
        # a Portuguese session without a translation of the phrase gets no chip for it
        shown = q if language == "en" else (topic_names or {}).get(q)
        if shown and c["topic"].format(topic=shown).lower() not in asked:
            add("topic", c["topic"].format(topic=shown), topic=q)
            break
    add("anything", c["anything"], send=False)
    return out


def in_review_words(text: str) -> str:
    """The review design says "course unit" throughout, and speaks formally in Portuguese."""
    return re.sub(r"\b([Cc])ourse\b(?! unit)", r"\1ourse unit", text).replace("Sugere ", "Sugira ")


# the review design's fixed messages
REVIEW_TEXT = {
    "pt": {"done": "Obrigado, a revisão está feita. A sua lista, à direita, tem {n} {skills}.",
           "more": " Por baixo dela, em «Mais sugestões», há outras {n} que não teve de rever.",
           "skill": "competência", "skills": "competências",
           "ask": ("Agora pode conversar comigo: pergunte que ocupações combinam com a lista, se há "
                   "alguma competência sobre um tema que esperava ver, ou peça texto para a página. Pode "
                   "ainda acrescentar ou remover competências. Quando acabar, carregue em **Terminar**."),
           "no_contents": ("Está bem. Pode na mesma conversar comigo: diga-me um tema que a unidade "
                           "curricular ensina e procuro-o na ESCO. Quando acabar, carregue em **Terminar**."),
           "still_none": ("Voltei a ler tudo, mas continuo sem encontrar nenhuma competência ESCO que o texto "
                          "suporte claramente, por isso não há nada para rever. Pode na mesma conversar comigo: "
                          "diga-me um tema que a unidade curricular ensina e procuro-o na ESCO. Quando acabar, "
                          "carregue em **Terminar**.")},
    "en": {"done": "Thank you, the review is done. Your list, on the right, has {n} {skills}.",
           "more": " Below it, under \"More suggestions\", are {n} others you didn't have to review.",
           "skill": "skill", "skills": "skills",
           "ask": ("Now you can talk to me: ask which occupations match the list, whether there is a skill on "
                   "a topic you expected to see, or for text for the page. You can still add or remove "
                   "skills. When you are done, press **Finish**."),
           "no_contents": ("All right. You can still talk to me: name a topic the course unit teaches and I "
                           "will look for it in ESCO. When you are done, press **Finish**."),
           "still_none": ("I read everything again and still found no ESCO skill that the text clearly supports, "
                          "so there is nothing to review. You can still talk to me: name a topic the course unit "
                          "teaches and I will look for it in ESCO. When you are done, press **Finish**.")},
}
# logged changes to the list or the page's text, saved with their phase in the review design
CHANGES = ("accepted", "rejected", "text_change_proposed", "text_change_accepted", "text_change_rejected")

# the review design's clock: start screen, pasting the page and the wait, review, conversation, questionnaire
PHASES = ("start", "page", "review", "chat", "questions")

LANGUAGE_NAMES = {"en": "English", "pt": "European Portuguese"}


# --- sessions -----------------------------------------------------------------

class Sessions:
    """Owns the graph and every visitor's session."""

    def __init__(self, graph=None, model: str = "", results_dir: str = "results"):
        self._graph, self.model = graph, model
        self.dir = Path(results_dir) / "sessions"
        self.salt = load_salt(results_dir)
        self.sessions: dict[str, dict] = {}
        self._day, self._used_today = None, 0
        self._graph_lock = asyncio.Lock()
        self.esco = None     # the MCP tools, once the graph has started
        # phrases -> {phrase: Portuguese}, for the missed-topic chips (set with the graph)
        self.translate = None
        self.warmed: dict | None = None      # the start-up warm-up's outcome (warm_up())

    WARM_UP_TEXT = "Students write and test programs that use regular expressions."

    async def warm_up(self) -> dict:
        """Start the ESCO server and make one link_text call, before the app accepts
        sessions: the first call after a start took 35.5 s (loading the data and models
        in the server's process), against ~1.5 s after (3 Dec audit, finding 4). The
        server's own reranker warm-up (LinkerRuntime._warm_up) runs inside that start, but
        the server only started with the first session. Never raises: a failure is
        logged, and the first session meets it as before."""
        t0 = time.monotonic()
        try:
            await self.graph()
            t1 = time.monotonic()
            await self.esco.link(self.WARM_UP_TEXT, 5)
            self.warmed = {"ok": True, "server_s": round(t1 - t0, 2),
                           "link_s": round(time.monotonic() - t1, 2)}
        except Exception as exc:
            log.warning("ESCO warm-up failed", exc_info=True)
            self.warmed = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:300],
                           "seconds": round(time.monotonic() - t0, 2)}
        return self.warmed

    async def linker_status(self) -> dict:
        """The ESCO server's linker state, for /api/health; never raises."""
        try:
            await asyncio.wait_for(self.graph(), 120)
            if self.esco is None or self.esco.linker_status is None:
                return {"available": False}
            return await asyncio.wait_for(self.esco.linker_status(), 10)
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"[:300]}

    # The MCP server connection lives in a task of its own for the life of the process.
    async def graph(self):
        async with self._graph_lock:
            if self._graph is None:
                ready = asyncio.get_running_loop().create_future()
                self._holder = asyncio.create_task(self._hold(ready))
                self._graph, self.model = await ready
        return self._graph

    async def _hold(self, ready) -> None:
        from langchain_mcp_adapters.client import MultiServerMCPClient
        from langchain_mcp_adapters.tools import load_mcp_tools
        from langgraph.checkpoint.memory import InMemorySaver

        from esco_agent.assistant import (build_assistant, deepseek_models, esco_from_mcp,
                                          translate_topics)
        from esco_agent.mcp_client import server_config
        try:
            async with MultiServerMCPClient(server_config()).session("esco") as session:
                model, llm, judge = deepseek_models()
                self.esco = esco_from_mcp(await load_mcp_tools(session))
                graph = build_assistant(self.esco, llm, judge, InMemorySaver())
                self.translate = lambda phrases: translate_topics(judge, phrases)
                ready.set_result((graph, model))
                await asyncio.Event().wait()
        except Exception as exc:
            if not ready.done():
                ready.set_exception(exc)
            raise

    def owned(self, sid: str, user: dict | None) -> dict:
        """With the login on, a session can only be used by the person who started it."""
        s = self.get(sid)
        if user and hash_email(user["email"], self.salt) != s["participant"]:
            raise Problem("This session belongs to another user. / "
                          "Esta sessão pertence a outro utilizador.")
        return s

    def get(self, sid: str) -> dict:
        s = self.sessions.get(sid)
        if s is None:
            raise Problem("Session not found; please start again. / "
                          "Sessão não encontrada; por favor recomece.")
        return s

    def _config(self, s: dict) -> dict:
        # a retried first turn starts a fresh thread, so nothing of the failed one is kept
        n = s.get("thread_n", 0)
        return {"configurable": {"thread_id": s["id"] if not n else f"{s['id']}-{n}"}}

    async def _state(self, s: dict) -> dict:
        if not s["started"]:
            return {}
        return (await (await self.graph()).aget_state(self._config(s))).values

    async def _topic_names(self, s: dict, state: dict) -> dict[str, str]:
        """The first turn's search phrases in the session's language (Portuguese: one
        translation call, kept in the session and given to the assistant's state)."""
        if s["language"] == "en" or not state.get("queries"):
            return {}
        known = s.setdefault("topic_names", {}).setdefault(s["language"], {})
        tried = s.setdefault("topic_names_tried", {}).setdefault(s["language"], [])
        missing = [q for q in chip_topics(state) if q not in known and q not in tried]
        if missing and self.translate:
            tried += missing                 # one attempt per phrase: no call on every turn
            counter, t0 = usage.start(), time.monotonic()     # its own call: timed and counted
            try:
                # made while the reply is sent, after the turn's span: added to its trace
                with tracing.within(s.get("trace_id"), "topic translation", parent_id=s.get("trace_root"),
                                    **self._trace_attributes(s)):
                    got = await self.translate(missing)
                known.update(got)
            except Exception:                # display only: no chip for those topics
                got = None
                log.warning("topic translation failed", exc_info=True)
            s["usage"] = usage.add(s.get("usage"), counter)
            s.setdefault("topic_translations", []).append(
                {"t": _now(), "language": s["language"], "phrases": len(missing),
                 "translated": len(got or {}), "ok": got is not None,
                 "seconds": round(time.monotonic() - t0, 2), **counter})
            if got is not None:
                graph = await self.graph()
                await graph.aupdate_state(self._config(s), {"topic_names": dict(known)},
                                          as_node="first_turn")
        return known

    async def _view(self, s: dict, state: dict) -> dict:
        """The list and the next-message chips, in the session's language."""
        if not state:
            return {**panel({}, s["language"]), "chips": []}
        if s["stage"] == "review":
            await self._topic_names(s, state)          # the conversation's chips, ready when it opens
            return {**panel({}, s["language"]), "chips": [], "reviewed": True,
                    "review": review_cards(state, s["review"]["answers"], s["language"])}
        # the review design: the teacher's own list from the start screen, and which items they asked about (the
        # assistant sees an item only in the message a click sends)
        mine = {"mine": {"items": [ln.strip() for ln in s["expected"].splitlines() if ln.strip()],
                         "asked": sorted({u["number"] for u in s.get("ui", []) if u["kind"] == "ask_expected"})}
                } if s.get("design") else {}
        return {**panel(state, s["language"]), **({"reviewed": bool(s.get("review"))} if s.get("design") else {}), **mine,
                "chips": suggestions(state, s["language"], self._asked(s),
                                     await self._topic_names(s, state))}

    async def set_language(self, sid: str, language: str) -> dict:
        """POF's PT/EN toggle changed: the session follows it at once (list, chips) and
        the assistant from its next reply. Logged."""
        s = self.get(sid)
        if language not in intake.MESSAGES:
            raise Problem("Unknown language. / Língua desconhecida.")
        async with s["lock"]:
            if language != s["language"]:
                s.setdefault("language_switches", []).append(
                    {"t": _now(), "from": s["language"], "to": language, "stage": s["stage"],
                     "turns": s["turns"]})
                s["language"] = language
            state = await self._state(s)
            self.save(s, state or None)                # with the state: the file keeps the agent's part
            if s["stage"] == "finished":            # the closing questions: logged, nothing to redraw
                return {"session": sid, "language": s["language"], "stage": s["stage"]}
            return {"session": sid, "language": s["language"], "stage": s["stage"],
                    **await self._view(s, state)}

    @staticmethod
    def _asked(s: dict) -> set[str]:
        return {m["content"].strip().lower() for m in s["chat"]
                if m["role"] == "user" and not m.get("intake")}

    def _say(self, s: dict, role: str, content: str, **extra) -> dict:
        msg = {"role": role, "content": content, "t": _now(), **extra}
        s["chat"].append(msg)
        return msg

    def save(self, s: dict, state: dict | None = None) -> None:
        state = state or {}
        messages = state.get("messages") or []
        served = (messages[-1].response_metadata.get("model_name")
                  if messages and hasattr(messages[-1], "response_metadata") else None)
        data = {
            "saved": _now(), "session": s["id"], "participant": s["participant"],
            "login": s.get("login"), "role": s.get("role"),
            "language": s["language"], "course_name": s["course_name"],
            "language_at_start": s.get("language_at_start", s["language"]),
            # a PT/EN switch during the session (POF's toggle or the page's): when, from, to, stage (the session follows it)
            "language_switches": s.get("language_switches", []),
            # the missed-topic chips' translation calls: phrases, time and tokens
            "topic_translations": s.get("topic_translations", []),
            "started": s["created"], "finished": s.get("finished"),
            "expected_skills_before": s["expected"],
            # one per field on the start screen (one per line, for older sessions)
            "expected_skills_list": [ln.strip() for ln in s["expected"].splitlines() if ln.strip()],
            "model": served or self.model,
            "app_version": VERSION,           # commit + hash of the code that ran
            "esco_familiarity": s.get("esco_familiarity"),   # none / low / medium / high
            "usage": s.get("usage"),          # LLM calls and tokens, whole session
            # LLM calls that timed out: retried once, or the turn was ended ("gave up")
            "llm_timeouts": llm_calls.summary(s.get("llm_timeouts", [])),
            # the first turn's attempts: gave up (which call), retry (the teacher's button), ok
            "first_turn": s.get("first_turn_log", []),
            # linker profile: requested, chosen by (server / tester override), what ran,
            # fallbacks; "degraded" marks sessions to drop or separate in the analysis
            "linker": linker_use.summary(s["linker"], s.get("linker_calls", []), s.get("linker_turns", [])),
            "ui": s.get("ui", []),            # cards the teacher opened, with times
            "chat": s["chat"],            # what the teacher saw, with button use marked
            "resumed": s.get("resumed", []),   # times the page was reloaded and picked up again
            "answers": s.get("answers"),
            "agent": export(state) if state else None,   # list, events, full transcript
        }
        if s.get("traces"):                # with tracing on: this session's traces in Langfuse, one per turn
            data["traces"] = s["traces"]
        if s.get("design"):
            data["design"], data["review"] = s["design"], s.get("review")
            data["phase_seconds"] = s.get("phase_seconds", {})     # with the page in view; PHASES
            for e in (data["agent"] or {}).get("events", []):      # when each change was made
                if e["type"] in CHANGES:
                    e["phase"] = e.get("source") if e.get("source") in ("review", "finish") else "chat"
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = s["path"].with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(s["path"])

    # --- 1. start ---

    def create(self, email: str, language: str, expected: str, verified: bool = False,
               login_kind: str = "ua", role: str | None = None, course_name: str = "",
               esco_familiarity: str | None = None, linker: str | None = None) -> dict:
        """email: from a login (verified=True; login_kind "ua" or "pof"), or typed
        (local development). With course_name (asked on the first screen) the chat starts
        at the learning outcomes; without it, the chat asks for the name first."""
        email, expected = (email or "").strip(), (expected or "").strip()
        if "@" not in email or len(email) > 200:
            raise Problem("Please enter your email. / Por favor indique o seu email.")
        if len([ln for ln in expected.splitlines() if ln.strip()]) < 1 or len(expected) < 5:
            raise Problem("Please write the skills you expect before starting. / "
                          "Escreva as competências que espera antes de começar.")
        if (course_name or "").strip() and not intake.check_name(course_name):
            raise Problem("Please write only the course's name. / "
                          "Escreva apenas o nome da unidade curricular.")
        if esco_familiarity and esco_familiarity not in FAMILIARITY:
            raise Problem("Please say whether you have used ESCO before. / "
                          "Indique se já utilizou a ESCO.")
        course_name = " ".join((course_name or "").split())
        # the review design opens in English unless the teacher chose Portuguese (pilot, 12 Dec 2026)
        language = language if language in intake.MESSAGES else "en" if review.enabled() else "pt"
        stage = "outcomes" if course_name else "name"
        sid = uuid.uuid4().hex
        participant = hash_email(email, self.salt)
        # role: from POF's backend (verified login) only; None for any other login
        choice = linker_settings.choose(linker, role if verified and login_kind == "pof" else None)
        if choice["override_refused"]:
            log.warning("session %s: ?linker=%s ignored (%s)", sid[:6], linker,
                        choice["override_refused"])
        s = {"id": sid, "participant": participant, "login": login_kind if verified else "typed",
             "role": role, "esco_familiarity": esco_familiarity or None,
             "language": language, "language_at_start": language,
             "expected": expected[:5000], "stage": stage, "course_name": course_name or None,
             "sections": {}, "started": False, "turns": 0, "chat": [],
             "created": _now(), "lock": asyncio.Lock(),
             "linker": choice, "linker_calls": [], "linker_turns": [],
             **({"design": "review"} if review.enabled() else {}),
             "path": self.dir / f"{datetime.now():%Y-%m-%d_%H%M%S}_{participant}_{sid[:6]}.json"}
        self.sessions[sid] = s
        hello = (intake.MESSAGES[language]["hello_named"].format(name=course_name) if course_name
                 else intake.MESSAGES[language]["hello"])
        if s.get("design"):
            hello = in_review_words(hello)
        self._say(s, "assistant", hello)
        self.save(s)
        return {"session": sid, "language": language, "stage": stage, "chat": s["chat"],
                "course_name": s["course_name"]}

    # --- 2. the chat ---

    async def message(self, sid: str, text: str, from_button: str | None = None,
                      topic: str | None = None) -> dict:
        result = None
        async for event in self.message_events(sid, text, from_button, topic):
            if "done" in event:
                result = event["done"]
        return result

    async def message_events(self, sid: str, text: str, from_button: str | None = None,
                             topic: str | None = None):
        """_message_events (below); with tracing on, the turn's traces are sent once its
        last event has gone out, in a worker thread, so the reply never waits for them."""
        try:
            async for event in self._message_events(sid, text, from_button, topic):
                yield event
        finally:
            tracing.flush_soon()

    async def _message_events(self, sid: str, text: str, from_button: str | None = None,
                              topic: str | None = None):
        """Like message(), but yields events while the assistant works:
        {"progress": {...}} when a step starts, {"token": "..."} as the model writes
        its reply, then {"done": result}. The page shows them as they arrive."""
        s = self.get(sid)
        text = (text or "").strip()
        if not text:
            raise Problem("Write a message first. / Escreva primeiro uma mensagem.")
        if len(text) > (intake.MAX_PAGE_CHARS + 500 if s["stage"] != "chat"         # a whole page is welcome
                        else MAX_MESSAGE_CHARS):
            raise Problem("That message is too long. / Essa mensagem é demasiado longa.")
        if s["stage"] in ("finished",):
            raise Problem("This session is finished. / Esta sessão terminou.")
        if s["stage"] == "review":
            raise Problem("Please review the suggestions first. / Reveja primeiro as sugestões.")
        retry = s["stage"] == "first_turn_failed"
        if retry and from_button != "retry_first_turn" and \
                text.lower() != RETRY_FIRST_TURN.get(s["language"], RETRY_FIRST_TURN["en"]).lower():
            raise Problem("Press «Try again» to continue. / Carregue em «Tentar novamente» para continuar.")
        # retries after a timeout ("Try again", and the automatic retry inside a call)
        # don't count toward the daily limit; they are logged as retries
        if s["stage"] in ("chat", "contents"):
            self._count_turn()
        async with s["lock"]:
            queue: asyncio.Queue = asyncio.Queue()
            s["progress"] = queue.put_nowait
            start = len(s["chat"])
            # The course text is long; the chat keeps it, marked, so the transcript is complete.
            self._say(s, "user", text, **({"from_button": from_button} if from_button else {}),
                      **({"intake": s["stage"]} if s["stage"] != "chat" else {}))
            if s["stage"] == "chat":
                if s["turns"] >= MAX_TURNS:
                    s["chat"].pop()
                    raise Problem("This session has reached its message limit; press Finish. / "
                                  "Esta sessão atingiu o limite de mensagens; carregue em Terminar.")
                s["turns"] += 1
                work = asyncio.create_task(self._in_trace(
                    s, "chat turn", text, self._converse(s, text, topic if from_button == "topic" else None)))
            elif retry:
                work = asyncio.create_task(self._retry_first_turn(s))
            else:
                work = asyncio.create_task(self._intake(s, text))
            while not work.done():
                getter = asyncio.create_task(queue.get())
                await asyncio.wait({work, getter}, return_when=asyncio.FIRST_COMPLETED)
                if getter.done():
                    yield getter.result()
                else:
                    getter.cancel()
            while not queue.empty():
                yield queue.get_nowait()
            try:
                state = work.result()
            except llm_calls.LLMTimeout as e:
                # the model stalled: end the turn with a short message, not an error. A reply
                # cut off after part of it was shown is kept, marked as interrupted.
                if e.partial:
                    self._say(s, "assistant", e.partial, interrupted=True)
                self._say(s, "assistant", llm_calls.MESSAGE.get(s["language"], llm_calls.MESSAGE["en"]),
                          llm_timeout=True)
                if s.pop("in_first_turn", False):
                    # no first answer yet: offer to run it again on the same course text
                    s["stage"] = "first_turn_failed"
                    s.setdefault("first_turn_log", []).append({"t": _now(), "event": "gave up",
                                                               "call": e.call})
                    self.save(s)
                    label = RETRY_FIRST_TURN.get(s["language"], RETRY_FIRST_TURN["en"])
                    yield {"done": {"stage": s["stage"], "new": s["chat"][start:],
                                    "course_name": s["course_name"], **panel({}),
                                    "chips": [{"key": "retry_first_turn", "text": label, "send": True}]}}
                    return
                state = await self._state(s)
                self.save(s, state)
                yield {"done": {"stage": s["stage"], "new": s["chat"][start:],
                                "course_name": s["course_name"], **await self._view(s, state)}}
                return
            except Exception:
                self._say(s, "assistant", "⚠ " + ("Ocorreu um erro. Tente novamente."
                                                 if s["language"] == "pt" else
                                                 "Something went wrong. Please try again."))
                self.save(s, await self._state(s))
                raise
            view = await self._view(s, state)
            self.save(s, state)
            yield {"done": {"stage": s["stage"], "new": s["chat"][start:],
                            "course_name": s["course_name"], **view}}

    async def _intake(self, s: dict, text: str) -> dict:
        again, before = s.get("asked_again"), s["sections"]      # again: nothing was suggested the first time
        if again and intake.nothing_more(text):
            text = "none"
        # asked for the contents, some paste the whole page again: read it by its headings
        page = again and intake.split_page(text) is not None
        r = intake.step("outcomes" if page else s["stage"], text, s["language"])
        if s.get("design"):
            r["reply"] = in_review_words(r["reply"])
        if page and r["stage"] != "ready":
            r["stage"] = s["stage"]
        if "name" in r:
            s["course_name"] = r["name"]
        if r.get("outcomes"):
            s["sections"]["Learning outcomes"] = r["outcomes"]
        if r.get("contents"):
            s["sections"]["Contents"] = r["contents"]
        if r.get("sections"):                 # a whole page, split by its headings
            s["sections"] = dict(r["sections"])
        if again and r["stage"] == "ready":
            s["asked_again"] = False
            if not r.get("contents") and s["sections"] == before:              # nothing new to read
                s["stage"] = "chat"
                self._say(s, "assistant", REVIEW_TEXT[s["language"]]["no_contents"])
                return await self._state(s)
            s["thread_n"] = s.get("thread_n", 0) + 1             # read it all again, on a fresh thread
        s["stage"] = r["stage"]
        if r["stage"] != "ready" or r.get("sections"):
            self._say(s, "assistant", r["reply"])    # for a page: which sections were used
        if r["stage"] != "ready":
            return {}
        return await self._in_trace(s, "first turn", course_text(s["sections"]), self._first_turn(s))

    def _trace_attributes(self, s: dict) -> dict:
        """What every span of a session's turn carries in Langfuse (tracing only)."""
        commit = VERSION.get("commit") or "unknown"
        profile = (s.get("linker") or {}).get("profile") or "default"
        return {"session_id": s["id"], "user_id": s["participant"],
                "tags": [f"app:{commit}", f"linker:{profile}", f"lang:{s['language']}"],
                "metadata": {"app_version": commit, "app_code": VERSION.get("code", ""),
                             "linker_profile": profile, "language": s["language"],
                             "turn": s["turns"]}}

    async def _in_trace(self, s: dict, name: str, input: str, work) -> dict:
        """Run one turn's work (a coroutine) inside its Langfuse trace when tracing is on
        (esco_agent/tracing.py); the trace's output is the reply the teacher sees."""
        start = len(s["chat"])
        with tracing.turn(name, input=input, **self._trace_attributes(s)) as root:
            s["trace_id"] = getattr(root, "trace_id", None)
            if s["trace_id"]:
                s.setdefault("traces", []).append(s["trace_id"])
            s["trace_root"] = getattr(root, "id", None)      # the parent of spans added later
            state = await work
            if root is not None:
                shown = [m["content"] for m in s["chat"][start:] if m["role"] == "assistant"]
                tracing.finish_turn(root, "\n\n".join(shown) or None)
            return state

    async def _first_turn(self, s: dict) -> dict:
        """The first answer, from the course text the intake collected."""
        s["started"] = True
        s["in_first_turn"] = True
        state = await self._run(s, {"sections": s["sections"], "language": s["language"],
                                    "course_name": s["course_name"] or "",
                                    "messages": [HumanMessage(course_message(s["sections"]))]})
        s.pop("in_first_turn", None)
        if s.get("first_turn_log"):
            s["first_turn_log"].append({"t": _now(), "event": "ok"})
        self._say(s, "assistant", state["messages"][-1].content)
        s["stage"] = "chat"
        if s.get("design") == "review":
            if state["known"]:
                s["stage"] = "review"
                s["review"] = {"started": _now(), "finished": None, "answers": {}, "log": []}
            else:
                s.setdefault("first_turn_log", []).append({"t": _now(), "event": "nothing suggested"})
                if "asked_again" not in s:                       # once: the contents may have been left out
                    s["stage"], s["asked_again"] = "contents", True
                else:
                    s["chat"][-1]["content"] = REVIEW_TEXT[s["language"]]["still_none"]
        return state

    # --- the review design: one question per card, before the conversation ---

    def _in_review(self, sid: str) -> dict:
        s = self.get(sid)
        if s["stage"] != "review":
            raise Problem("There is no review open. / Não há nenhuma revisão em curso.")
        return s

    async def review_answer(self, sid: str, number: int, answer: str, page_error: bool = False,
                            on_list: bool | None = None, seconds: float | None = None) -> dict:
        """The answer on one card, saved at once. page_error: the tick after "no". on_list: the teacher's
        own choice, if it differs from what the answer implies. seconds: how long the card was on a
        visible page before its first answer (measured by the page)."""
        s = self._in_review(sid)
        async with s["lock"]:
            self._in_review(sid)
            state = await self._state(s)
            cards = [k for k in state["known"] if not k.get("more")]
            if not 1 <= number <= len(cards):
                raise Problem(f"No card number {number}.")
            if answer not in review.ANSWERS:
                raise Problem("Unknown answer.")
            done = s["review"]["answers"]
            if any(k["id"] not in done for k in cards[:number - 1]):
                raise Problem("Please answer the cards in order. / Responda aos cartões pela ordem.")
            card, implied = cards[number - 1], review.ANSWERS[answer]
            old = done.get(card["id"])
            new = {"answer": answer, "page_error": bool(page_error) and answer == "no",
                   "on_list": implied if on_list is None else on_list}
            new["override"] = new["on_list"] != implied
            if old is None or any(old[k] != v for k, v in new.items()):
                now = _now()
                s["review"]["log"].append({"t": now, "skill": card["id"], "number": number, **new,
                                           "was": old and {k: old[k] for k in new}})
                if old is None:
                    old = {"number": number, "t": now,
                           "seconds": round(min(max(seconds, 0), 86400), 1) if seconds is not None else None,
                           "changed": 0, "sentences": [e["sentence"] for e in card["evidence"]]}
                elif old["answer"] != answer:
                    old["changed"] += 1
                done[card["id"]] = {**old, **new}
                self.save(s, state)
            return {"stage": s["stage"], **await self._view(s, state)}

    async def review_done(self, sid: str) -> dict:
        """Every card is answered: the answers become the list, and the conversation opens."""
        s = self._in_review(sid)
        async with s["lock"]:
            self._in_review(sid)
            graph = await self.graph()
            state = (await graph.aget_state(self._config(s))).values
            known, done = [dict(k) for k in state["known"]], s["review"]["answers"]
            if any(k["id"] not in done for k in known if not k.get("more")):
                raise Problem("Some cards have no answer yet. / Ainda há cartões sem resposta.")
            events = []
            for k in known:
                a = done.get(k["id"])
                if a is None:
                    continue
                k["answer"], k["page_error"] = a["answer"], a["page_error"]
                if a["on_list"]:
                    k["status"] = "accepted"
                elif a["answer"] != "not_sure":                  # "not sure" stays undecided
                    k["status"] = "rejected"
                    k["reject_reason"] = "not_wanted" if a["override"] else a["answer"]
                if k["status"] != "pending":
                    events.append({"t": _now(), "type": k["status"], "skill": k["id"], "was": "pending",
                                   "in_text": k["in_text"], "source": "review", "answer": a["answer"],
                                   **({"reason": k["reject_reason"]} if k.get("reject_reason") else {})})
                if a["answer"] == "yes_not_shown":
                    # the teacher says the page doesn't show it: so the assistant can draft text for it
                    k["quoted"], k["in_text"], k["evidence"] = k["evidence"], False, []
                k["listed"] = k["status"] == "accepted"
            # the list gets 1, 2, 3...; from here on every skill keeps its number
            known.sort(key=lambda k: k["status"] != "accepted")
            await graph.aupdate_state(self._config(s), {"known": known, "events": events},
                                      as_node="first_turn")
            start = len(s["chat"])
            on_list = [k["id"] for k in known if k["status"] == "accepted"]
            s["review"].update(finished=_now(), list=on_list)
            s["stage"] = "chat"
            text = REVIEW_TEXT[s["language"]]
            more = sum(bool(k.get("more")) for k in known)
            self._say(s, "assistant", text["done"].format(
                n=len(on_list), skills=text["skill" if len(on_list) == 1 else "skills"])
                + (text["more"].format(n=more) if more else "") + "\n\n" + text["ask"])
            state = (await graph.aget_state(self._config(s))).values
            self.save(s, state)
            return {"stage": s["stage"], "new": s["chat"][start:], **await self._view(s, state)}

    async def _retry_first_turn(self, s: dict) -> dict:
        """The teacher pressed "Try again" after the first turn gave up: the same course
        text and expected skills, on a fresh thread; logged as a retry."""
        s["thread_n"] = s.get("thread_n", 0) + 1
        s.setdefault("first_turn_log", []).append({"t": _now(), "event": "retry",
                                                   "attempt": s["thread_n"] + 1})
        return await self._in_trace(s, "first turn", course_text(s["sections"]), self._first_turn(s))

    async def _converse(self, s: dict, text: str, topic: str | None = None) -> dict:
        graph = await self.graph()
        values = (await graph.aget_state(self._config(s))).values
        before = len(values["messages"])
        # a missed-topic chip shows the topic in the session's language and searches with
        # the first turn's English phrase
        if topic and topic in (values.get("queries") or []):
            shown = (values.get("topic_names") or {}).get(topic)
            text += (f'\n[Search ESCO with the English phrase "{topic}"' +
                     (f' (shown_as "{shown}"); with the teacher, call the topic «{shown}», never '
                      f'by the English phrase.]' if shown and shown != topic else '.]'))
        # the session's language now (POF's toggle may have changed it since the last turn);
        # the first turn after a switch says so, since earlier replies use the other names
        if s.get("language_switches") and s.get("told_language", s["language_switches"][0]["from"]) != s["language"]:
            text += (f"\n[The conversation is now in {LANGUAGE_NAMES[s['language']]}: reply in it, with the "
                     "ESCO names exactly as in CURRENT STATE, not as in earlier replies.]")
        s["told_language"] = s["language"]
        state = await self._run(s, {"messages": [HumanMessage(text)], "language": s["language"]})
        replies = [m.content for m in state["messages"][before + 1:]
                   if m.type == "ai" and m.content]
        reply = "\n\n".join(replies) or "…"
        issues = check_reply(reply, state, earlier=before, course_name=s.get("course_name"))
        tracing.score_grounding(s.get("trace_id"), issues)      # a no-op with tracing off
        self._say(s, "assistant", reply, **({"grounding_issues": issues} if issues else {}))
        await graph.aupdate_state(self._config(s), {"events": [
            {"t": _now(), "type": "grounding", "ok": not issues, "issues": issues}]},
            as_node="first_turn")
        return (await graph.aget_state(self._config(s))).values

    def _count_turn(self) -> None:
        """Server-wide daily cap on model turns, a ceiling on cost whatever happens."""
        today = datetime.now().date()
        if self._day != today:
            self._day, self._used_today = today, 0
        if self._used_today >= DAILY_LIMIT:
            raise Problem("The assistant has reached today's limit; please try again tomorrow. / "
                          "O assistente atingiu o limite de hoje; tente novamente amanhã.")
        self._used_today += 1

    async def _run(self, s: dict, graph_input: dict) -> dict:
        """Run the graph, passing progress steps and the reply's tokens to the
        session's listener. Only the conversation model's tokens are passed on
        (node "agent"); the judge and drafting calls inside tools write JSON."""
        graph = await self.graph()
        report = s.get("progress") or (lambda _: None)
        turn = usage.start()                # every LLM call of this turn adds to it
        timeouts = llm_calls.start()        # and every timed-out call
        calls = linker_use.start(s["linker"]["profile"])   # and every linker call
        try:
            return await self._stream(s, graph, graph_input, report)
        finally:
            s["usage"] = usage.add(s.get("usage"), turn)
            s.setdefault("llm_timeouts", []).extend(timeouts)
            s["linker_calls"].extend(calls)
            s["linker_turns"].extend(linker_use.turns())
            if tracing.enabled():           # this turn's timeouts and linker state, as scores
                tracing.score_turn(s.get("trace_id"), timeouts,
                                   linker_use.summary(s["linker"], calls, linker_use.turns()))

    async def _stream(self, s: dict, graph, graph_input: dict, report) -> dict:
        config = self._config(s)
        if tracing.enabled():           # Langfuse's handler, inside the turn's trace
            config = {**config, "callbacks": tracing.callbacks()}
        async for mode, chunk in graph.astream(graph_input, config,
                                               stream_mode=["custom", "messages"]):
            if mode == "custom":
                report({"progress": chunk})
            else:
                message, meta = chunk
                text = message.content if isinstance(message.content, str) else ""
                if meta.get("langgraph_node") == "agent":
                    if text:
                        report({"token": text})
                    llm_calls.shown(text)       # the teacher has seen part of this reply ("": a tool call)
        return (await graph.aget_state(self._config(s))).values

    async def log_ui(self, sid: str, event: str, kind: str, number: int | None) -> None:
        """A card opened in the panel (whether the teacher looked at the definition,
        the evidence or a text change before deciding), or a button on a card used."""
        s = self.get(sid)
        if kind not in UI_EVENTS.get(event, ()):
            raise Problem("Unknown event.")
        ui = s.setdefault("ui", [])
        if len(ui) >= MAX_UI_EVENTS:
            return
        ui.append({"t": _now(), "event": event, "kind": kind, "number": number})
        async with s["lock"]:              # after a running turn, which saves too
            self.save(s, await self._state(s))

    async def add_time(self, sid: str, phase: str, seconds: float) -> None:
        """Time the page was in view in one phase (the review design), in pieces that add up."""
        s = self.get(sid)
        if s.get("design") != "review" or phase not in PHASES or not 0 < seconds < 24 * 3600:
            raise Problem("Unknown phase or time.")
        async with s["lock"]:
            times = s.setdefault("phase_seconds", {})
            times[phase] = round(times.get(phase, 0) + seconds, 1)
            self.save(s, await self._state(s))

    async def decide(self, sid: str, number: int, action: str, source: str = "button",
                     reason: str | None = None, note: str | None = None) -> dict:
        """Keep or remove a skill from the list panel, without the LLM.
        source: "button" (the list) or "finish" (the check when finishing).
        reason: why a skill is removed (REJECT_REASONS); required from the list,
        "not_specified" from the finish check. note: the teacher's words, required
        with "other"."""
        s = self.get(sid)
        if s["stage"] != "chat":
            raise Problem("The skill list isn't ready yet. / A lista ainda não está pronta.")
        if action not in ("accept", "reject"):
            raise Problem("Unknown action.")
        async with s["lock"]:
            graph = await self.graph()
            state = (await graph.aget_state(self._config(s))).values
            known = [dict(k) for k in state["known"]]
            if not 1 <= number <= len(known):
                raise Problem(f"No skill number {number}.")
            skill = known[number - 1]
            status = "accepted" if action == "accept" else "rejected"
            src = source if source in ("button", "finish") else "button"
            if status == "rejected":
                if reason not in REJECT_REASONS:
                    if src != "finish":
                        raise Problem("Say why it is removed. / Indique porque a remove.")
                    reason = "not_specified"
            else:
                reason = None
            note = (note or "").strip()[:MAX_NOTE] if reason == "other" else None
            if reason == "other" and len(note) < 3:
                raise Problem("Say why in a few words. / Diga porquê em poucas palavras.")
            events = []
            if (skill["status"] != status or skill.get("reject_reason") != reason
                    or skill.get("reject_note") != note):
                events.append({"t": _now(), "type": status, "skill": skill["id"],
                               "was": skill["status"], "in_text": skill["in_text"],
                               "source": src, **({"reason": reason} if reason else {}),
                               **({"note": note} if note else {})})
                skill["status"] = status
            skill["reject_reason"] = reason
            skill["reject_note"] = note
            changes = [dict(c) for c in state.get("text_changes") or []]
            if s.get("design"):
                events += settle_changes(changes, skill)
            # as_node="first_turn": a node that leads to END, so the next chat
            # message starts a normal turn.
            await graph.aupdate_state(self._config(s), {"known": known, "text_changes": changes, "events": events},
                                      as_node="first_turn")
            word = {("pt", "accepted"): "mantida", ("pt", "rejected"): "removida",
                    ("en", "accepted"): "kept", ("en", "rejected"): "removed"}[(s["language"], status)]
            if reason in REASON_WORDS[s["language"]]:
                word += f" ({REASON_WORDS[s['language']][reason]}" + (f": {note})" if note else ")")
            self._say(s, "action", f"{number}. {names.name(skill['id'], skill['label'], s['language'])}: {word}",
                      source=source if source in ("button", "finish") else "button")
            state = (await graph.aget_state(self._config(s))).values
            self.save(s, state)
            return {"stage": s["stage"], "new": s["chat"][-1:], **await self._view(s, state)}

    # --- resume (the page was reloaded, e.g. by POF's session dialog) ---

    async def resume(self, sid: str) -> dict:
        """Everything the page needs to redraw a session where it was. Waits for a
        reply still being written, so it comes back with the page."""
        s = self.get(sid)
        async with s["lock"]:
            state = await self._state(s)
            out = {"session": sid, "language": s["language"], "stage": s["stage"],
                   "course_name": s["course_name"], "chat": s["chat"],
                   "answered": bool(s.get("answers")),
                   "skills": [], "text_changes": [], "occupations": [], "chips": []}
            if state:
                out.update(await self._view(s, state))
            s.setdefault("resumed", []).append(_now())
            self.save(s, state or None)
            return out

    # --- 3. finish ---

    async def finish(self, sid: str, not_sure: list[int] | None = None) -> dict:
        """not_sure: the numbers of the skills answered "not sure" that the Finish dialog offered to add (the
        review design). What the teacher did with them is saved apart from the review's answers."""
        s = self.get(sid)
        async with s["lock"]:
            if s["stage"] == "review":
                raise Problem("Please complete the review first. / Complete primeiro a revisão.")
            state = await self._state(s)
            if s.get("review") and s["stage"] == "chat":
                s["review"]["not_sure_at_finish"] = {
                    k["id"]: {"added": k["status"] == "accepted", "t": _now()}
                    for n, k in enumerate(state["known"], 1) if n in (not_sure or []) and k.get("answer") == "not_sure"}
            s["stage"] = "finished"
            s["finished"] = s.get("finished") or _now()
            self.save(s, state)
            accepted = [x for x in panel(state, s["language"])["skills"] if x["status"] == "accepted"]
            reviewed = s.get("design") == "review"
            return {"expected": s["expected"], "skills": accepted,
                    "chat": [m for m in s["chat"] if not m.get("intake")],
                    "course_name": s["course_name"], "questions": questions(s["language"], reviewed),
                    "questions_by_language": {lang: questions(lang, reviewed) for lang in ("pt", "en")},
                    "text_changes": [c for c in panel(state, s["language"])["text_changes"]
                                     if c["status"] == "accepted"],
                    "sections_after": sections_after(state)}

    async def answers(self, sid: str, raw: dict) -> dict:
        s = self.get(sid)
        if s["stage"] != "finished":
            raise Problem("Press Finish first. / Carregue primeiro em Terminar.")
        try:
            clean = check_answers(raw, s.get("design") == "review")
        except ValueError as e:
            raise Problem(f"Please answer every question ({e}). / "
                          "Por favor responda a todas as perguntas.") from None
        async with s["lock"]:
            s["answers"] = {**clean, "submitted": _now()}
            self.save(s, await self._state(s))
        return {"ok": True}


# --- the app ------------------------------------------------------------------

class StartIn(BaseModel):
    email: str = ""
    language: str = ""           # none given: the session's default (create)
    expected: str
    course_name: str = ""
    esco_familiarity: str | None = None
    linker: str | None = None    # ?linker=<profile>: honoured only for LINKER_TESTER_ROLES


class UiIn(BaseModel):
    session: str
    event: str
    kind: str
    number: int | None = None


class TimeIn(BaseModel):
    session: str
    phase: str
    seconds: float


class MessageIn(BaseModel):
    session: str
    text: str
    from_button: str | None = None
    topic: str | None = None     # a missed-topic chip: the English search phrase


class LanguageIn(BaseModel):
    session: str
    language: str


class SkillIn(BaseModel):
    session: str
    number: int
    action: str
    source: str = "button"
    reason: str | None = None
    note: str | None = None


class SessionIn(BaseModel):
    session: str


class FinishIn(SessionIn):
    not_sure: list[int] | None = None


class ReviewIn(BaseModel):
    session: str
    number: int
    answer: str
    page_error: bool = False
    on_list: bool | None = None
    seconds: float | None = None


class AnswersIn(BaseModel):
    session: str
    language: str = ""
    sus: list[int]
    statements: dict
    open: dict = {}


def create_app(sessions: Sessions | None = None, oauth_config=None, pof_config=None) -> FastAPI:
    """Login, from the environment unless given: POF's login (ESCO_AUTH=pof), the
    university's (UA_OAUTH_*), or none (a typed email, for development).
    Pass False to turn one off in tests."""
    sessions = sessions or Sessions()
    @asynccontextmanager
    async def lifespan(app):
        if sessions._graph is None:          # the app starts its own ESCO server: warm it first
            log.info("ESCO warm-up: %s", await sessions.warm_up())
        await asyncio.to_thread(tracing.warm_up)         # nothing with tracing off
        yield
        # on exit, send what tracing still holds (a no-op when tracing is off); the SDK's
        # own atexit hook does the same if the process ends another way
        await asyncio.to_thread(tracing.shutdown)

    app = FastAPI(title="ESCO skill assistant", docs_url=None, redoc_url=None, lifespan=lifespan)
    pof = pof_auth.PofConfig.from_env() if pof_config is None else pof_config or None
    oauth = None if pof else (auth.OAuthConfig.from_env() if oauth_config is None
                              else oauth_config or None)
    if oauth and not os.environ.get("ESCO_SESSION_SECRET"):
        raise RuntimeError("ESCO_SESSION_SECRET must be set when the university login is on")
    app.add_middleware(SessionMiddleware,
                       secret_key=os.environ.get("ESCO_SESSION_SECRET") or secrets.token_hex(32),
                       session_cookie="esco_session", same_site="lax", max_age=8 * 3600,
                       https_only=bool(oauth and oauth.redirect_uri.startswith("https")))

    @app.middleware("http")
    async def same_origin_frames(request: Request, call_next):
        # POF shows the page in a frame on the same address; no other site may frame it
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return response

    def current_user(request: Request) -> dict | None:
        return request.session.get("user")

    async def require_user(request: Request) -> dict | None:
        """With a login on, every API call needs a logged-in user."""
        if pof:
            try:
                return await pof_auth.current_user(pof, request.headers.get("authorization"))
            except pof_auth.NotLoggedIn:
                raise HTTPException(401, "Please log in. / Por favor inicie sessão.") from None
            except pof_auth.NotAllowed:
                raise HTTPException(403, "This experiment isn't open to your account. / "
                                         "Esta experiência não está aberta à sua conta.") from None
        user = current_user(request)
        if oauth and not user:
            raise HTTPException(401, "Please log in. / Por favor inicie sessão.")
        return user

    @app.get("/auth/login")
    async def login_start(request: Request):
        if not oauth:
            return RedirectResponse("/")
        return RedirectResponse(auth.start(oauth, request.session), status_code=302)

    @app.get("/auth/callback")
    async def login_callback(request: Request, code: str | None = None, state: str | None = None):
        if not oauth:
            return RedirectResponse("/")
        try:
            user = await auth.finish(oauth, request.session, code, state)
        except auth.LoginError as e:
            request.session["login_error"] = str(e)
            return RedirectResponse("/", status_code=302)
        # keep only what the page needs; the email is hashed when a session starts
        request.session["user"] = {"email": user["email"],
                                   "first_name": user["name"].split(" ")[0] if user["name"] else ""}
        return RedirectResponse("/", status_code=302)

    @app.get("/auth/logout")
    async def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/", status_code=302)

    @app.get("/api/me")
    async def me(request: Request):
        # the study's contact, for the start screen's note
        design = {"design": "review", "contact": os.environ.get("STUDY_CONTACT", "").strip()} if review.enabled() else {}
        if pof:
            out = {**design, "login_required": True, "mode": "pof", "logged_in": False, "allowed": False,
                   "first_name": "", "error": None,
                   "login_url": pof.login_url, "logout_url": pof.logout_url}
            try:
                user = await pof_auth.current_user(pof, request.headers.get("authorization"))
                out.update(logged_in=True, allowed=True, first_name=user["first_name"])
            except pof_auth.NotLoggedIn:
                pass
            except pof_auth.NotAllowed:
                out.update(logged_in=True, error="Esta experiência não está aberta à sua conta. / "
                                                 "This experiment isn't open to your account.")
            return out
        user = current_user(request)
        return {**design, "login_required": bool(oauth), "mode": "ua" if oauth else "none",
                "logged_in": bool(user), "allowed": bool(user) or not oauth,
                "first_name": (user or {}).get("first_name", ""),
                "error": request.session.pop("login_error", None),
                "login_url": "auth/login", "logout_url": "auth/logout"}
    user, password = os.environ.get("ESCO_WEB_USER"), os.environ.get("ESCO_WEB_PASSWORD")
    basic = HTTPBasic(auto_error=bool(user and password))

    def login(cred: HTTPBasicCredentials | None = Depends(basic)):
        if not (user and password):
            return
        ok = cred and secrets.compare_digest(cred.username, user) and \
            secrets.compare_digest(cred.password, password)
        if not ok:
            raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})

    async def run(coro):
        try:
            return await coro
        except Problem as e:
            raise HTTPException(400, str(e)) from None

    async def sync(fn, *a):
        try:
            return fn(*a)
        except Problem as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/api/health", dependencies=[Depends(login)])
    async def health():
        """The linker profile that runs and why (fallbacks), with fallback counts."""
        return {"app_version": VERSION, "linker": await sessions.linker_status(),
                "warm_up": sessions.warmed, "tracing": tracing.status()}

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(login)])
    async def page():
        return (STATIC / "index.html").read_text(encoding="utf-8")

    @app.post("/api/session", dependencies=[Depends(login)])
    async def start(body: StartIn, user: dict | None = Depends(require_user)):
        if user:       # the login provides the email; nothing typed is used
            return await sync(sessions.create, user["email"], body.language, body.expected, True,
                              "pof" if pof else "ua", user.get("role"), body.course_name,
                              body.esco_familiarity, body.linker)
        return await sync(sessions.create, body.email, body.language, body.expected,
                          False, "ua", None, body.course_name, body.esco_familiarity, body.linker)

    @app.post("/api/time", dependencies=[Depends(login)])
    async def time_in_phase(body: TimeIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        await run(sessions.add_time(body.session, body.phase, body.seconds))
        return {"ok": True}

    @app.post("/api/ui", dependencies=[Depends(login)])
    async def ui_event(body: UiIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        try:
            await sessions.log_ui(body.session, body.event, body.kind, body.number)
        except Problem as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True}

    def check(sid: str, user: dict | None) -> None:
        try:
            sessions.owned(sid, user)
        except Problem as e:
            raise HTTPException(403 if "another user" in str(e) else 400, str(e)) from None

    @app.post("/api/message", dependencies=[Depends(login)])
    async def message(body: MessageIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        return await run(sessions.message(body.session, body.text, body.from_button, body.topic))

    @app.post("/api/message/stream", dependencies=[Depends(login)])
    async def message_stream(body: MessageIn, user: dict | None = Depends(require_user)):
        """Newline-delimited JSON: {"progress": ...} and {"token": ...} lines, then
        {"done": ...} or {"error": ...}."""
        check(body.session, user)
        events = sessions.message_events(body.session, body.text, body.from_button, body.topic)
        try:
            first = await events.__anext__()   # input problems surface here, as HTTP 400
        except Problem as e:
            raise HTTPException(400, str(e)) from None

        async def lines():
            yield json.dumps(first, ensure_ascii=False) + "\n"
            try:
                async for event in events:
                    yield json.dumps(event, ensure_ascii=False) + "\n"
            except Problem as e:
                yield json.dumps({"error": str(e)}, ensure_ascii=False) + "\n"
            except Exception:
                log.exception("message failed")      # the cause goes to the server log only
                yield json.dumps({"error": "Something went wrong. / Ocorreu um erro."}) + "\n"

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    @app.post("/api/skill", dependencies=[Depends(login)])
    async def skill(body: SkillIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        return await run(sessions.decide(body.session, body.number, body.action, body.source,
                                         body.reason, body.note))

    @app.post("/api/review", dependencies=[Depends(login)])
    async def review_answer(body: ReviewIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        return await run(sessions.review_answer(body.session, body.number, body.answer, body.page_error,
                                                body.on_list, body.seconds))

    @app.post("/api/review/done", dependencies=[Depends(login)])
    async def review_done(body: SessionIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        return await run(sessions.review_done(body.session))

    @app.post("/api/language", dependencies=[Depends(login)])
    async def language(body: LanguageIn, user: dict | None = Depends(require_user)):
        """POF's PT/EN toggle changed during a session."""
        check(body.session, user)
        return await run(sessions.set_language(body.session, body.language))

    @app.post("/api/resume", dependencies=[Depends(login)])
    async def resume(body: SessionIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        return await run(sessions.resume(body.session))

    @app.post("/api/finish", dependencies=[Depends(login)])
    async def finish(body: FinishIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        return await run(sessions.finish(body.session, body.not_sure))

    @app.post("/api/answers", dependencies=[Depends(login)])
    async def answers(body: AnswersIn, user: dict | None = Depends(require_user)):
        check(body.session, user)
        return await run(sessions.answers(body.session, body.model_dump()))

    @app.get("/api/download/{sid}", dependencies=[Depends(login)])
    async def download(sid: str, user: dict | None = Depends(require_user)):
        check(sid, user)
        s = sessions.get(sid)
        return FileResponse(s["path"], media_type="application/json",
                            filename=f"esco-skills-{(s['course_name'] or 'course')[:40]}.json")

    return app


def main() -> None:
    import uvicorn
    from dotenv import load_dotenv
    load_dotenv()
    uvicorn.run(create_app(), host=os.environ.get("HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
