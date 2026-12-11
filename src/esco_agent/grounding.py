"""Live grounding check on the assistant's replies.

The skill list is grounded by construction (numbers, exact names, evidence by
sentence number). The model's prose is not: it could quote a sentence that
isn't in the course, or refer to a skill number that doesn't exist. This checks
each reply against what the session actually contains:

  - every quotation of four or more words must appear (ignoring case, spacing
    and punctuation at the ends) in the course text, a tool result, the
    session's skills (their ESCO definitions in English and in the session's
    language) and text changes, the teacher's own messages, the app's own wording
    (system prompt, tool descriptions, first answer, removal reasons), or the
    assistant's earlier replies (with their own quotations removed, so an
    unsupported quote cannot become supported by being repeated); a quote
    shortened with "…" is checked piece by piece;
  - a quoted question ("Ask 'what is missing for 1?'") or command with skill
    numbers ("say 'keep 1, 2, 6 and 9'") is a suggestion to the teacher, not a
    citation, and is not checked;
  - every "number N" / "número N" must be a skill that exists;
  - once a text change is accepted, the reply must not say the text was added to the
    page: accepting records a decision, and the teacher still has to apply it;
  - every ESCO skill or occupation name in the reply is the one in the session's
    language: a name of a skill or occupation of this session in another language
    (the English label in a Portuguese session) is flagged, except inside the
    session's own proposed text (a text change's page text and what to add to the
    course), which is written in the page's language.

A reply that fails is still shown, marked, and the issue is logged: the
share of flagged replies is a reported number.
"""

from __future__ import annotations

import functools
import re

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from esco_agent import names

# a straight " opens a quote only at the start of a word (start, space, opening bracket,
# markdown emphasis) and closes one only at the end of a word, so the " that closes one
# quotation cannot open the next ('"show" (…), mas … "To manipulate', 24 Nov session)
QUOTE = re.compile(r'(?<![^\s(\[{*_\'‘])"([^"\n]{12,})"(?![^\s.,;:!?)\]}*_\'’…—–-])'
                   r'|“([^”\n]{12,})”|«([^»\n]{12,})»')
NUMBER = re.compile(r"\b(?:n[úu]mero|number|n\.?º)\s*(\d{1,3})\b", re.I)
MIN_WORDS = 4
# "the text was added to Contents", "o texto foi acrescentado", "já está na página"
PAGE_CHANGED = re.compile(
    r"\b(?:foi|foram|está|estão|fica|ficou)\s+(?:agora\s+)?(?:acrescentad|adicionad|inserid|incluíd)[oa]s?\b"
    r"|\b(?:acrescentei|adicionei|inseri)\b|já\s+(?:está|consta)\s+na\s+página|já\s+(?:está|consta)\s+na\s+proposta"
    r"|\b(?:has|have|was|were|is|are)\s+(?:now\s+|been\s+)*(?:added|inserted|included)\s+(?:to|in|into)\b"
    r"|\bI(?:'ve| have)?\s+added\b|\bis\s+now\s+(?:on\s+the\s+page|in\s+the\s+(?:microcredential's\s+)?proposal)", re.I)
# ...unless it says the change still has to be applied
STILL_TO_APPLY = re.compile(r"por aplicar|ainda (?:tem|precisa|há) de ser aplicad|aplicar (?:na|à) (?:página|proposta)"
                            r"|not (?:yet )?(?:(?:on|applied to) the page|(?:in|applied to) the (?:microcredential's )?proposal)|still (?:has|needs) to be applied"
                            r"|apply it to the (?:UC |course unit's |course )?page|apply it to the (?:microcredential's )?proposal", re.I)
COMMAND = re.compile(r"\s*(?:[^\W\d_]+\s+){1,2}\d[\d\s,;e&-]*(?:and\s+\d+\s*)?[.!]?\s*", re.I)


def _norm(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'")
    return " ".join(re.sub(r"[^\w'\s-]", " ", text).split())


@functools.cache
def app_wording() -> tuple[str, ...]:
    """The app's own teacher-facing wording, EN and PT, which a reply may quote ("the
    reason would be 'the course doesn't teach it'"): the system prompt, the tool
    descriptions, the first answer's sentences and the removal reasons' words. Each
    template is split at its {placeholders}: a quote must lie within one piece.
    shortcut: a quote spanning a placeholder ("found 26 ESCO skills") is not accepted;
    match templates as patterns if that shows up in sessions."""
    import json

    from esco_agent.assistant import SYSTEM, TEXT, TOOLS, study_system
    from esco_agent.web.app import REASON_WORDS     # here: app.py imports this module
    texts = [SYSTEM, study_system(), json.dumps(TOOLS, ensure_ascii=False)]
    texts += [t for words in TEXT.values() for t in words.values()]
    texts += [t for words in REASON_WORDS.values() for t in words.values()]
    return tuple(n for t in texts for piece in re.split(r"\{\w*\}", t) if (n := _norm(piece)))


def haystack(state: dict, earlier: int | None = None) -> str:
    """Everything a reply may legitimately quote. `earlier`: how many messages came
    before this turn; the assistant's replies among them may be quoted back."""
    parts = list((state.get("sections") or {}).values())
    for i, m in enumerate(state.get("messages") or []):
        if not isinstance(m.content, str):
            continue
        if isinstance(m, (ToolMessage, HumanMessage)):
            parts.append(m.content)
        elif isinstance(m, AIMessage) and earlier is not None and i < earlier:
            parts.append(QUOTE.sub(" ", m.content))
    for s in list(state.get("known") or []) + list((state.get("offered") or {}).values()):
        parts += [s.get("label", ""), s.get("description", ""),
                  names.described(s.get("id"), s.get("description", ""), state.get("language"))]
        parts += [e.get("text", "") for e in s.get("evidence", [])]
    for c in state.get("text_changes") or []:
        parts += [c.get("text", ""), c.get("reason", "")] + list(c.get("add_to_course") or [])
    return _norm("\n".join(parts))


def _concepts(state: dict) -> list[dict]:
    """Every ESCO skill and occupation the session has shown or the LLM has been given."""
    out = list(state.get("known") or []) + list((state.get("offered") or {}).values())
    for o in state.get("occupations") or []:
        out += [o, *(o.get("top_matching_skills") or []), *(o.get("essential") or []),
                *((o.get("gap") or {}).get("essential") or [])]
    return [c for c in out if isinstance(c, dict) and c.get("label")]


def check_names(reply: str, state: dict, language: str | None = None,
                course_name: str | None = None) -> list[dict]:
    """ESCO names in the reply that are not in the session's language. Quoted course
    text is skipped (the course is in English), but a quoted ESCO name is checked; so is
    the course's own name ("Genetics" is the UC, not the skill)."""
    language = language or state.get("language") or "en"
    if course_name and course_name.strip():
        # as written (case kept): "Genetics" the UC, while the skill is "genetics"
        reply = reply.replace(course_name.strip(), " ")
    concepts = _concepts(state)
    every = {c["label"].casefold() for c in concepts} | {
        names.name(c.get("id"), c["label"], "pt").casefold() for c in concepts}
    text = QUOTE.sub(lambda m: m.group(0) if next(g for g in m.groups() if g).strip().casefold() in every
                     else " ", reply)
    # the proposed page text, quoted or not, is in the page's language
    for c in state.get("text_changes") or []:
        for proposed in [c.get("text", ""), *(c.get("add_to_course") or [])]:
            if proposed.split():
                text = re.sub(r"\s+".join(map(re.escape, proposed.split())), " ", text, flags=re.I)
    # every (name in another language, the right name), longest first: a match uses up its
    # text, so "biologia" inside "biologia molecular" is not a second finding
    pairs = {}
    for c in concepts:
        shown = names.name(c.get("id"), c["label"], language)
        for other in names.other_names(c.get("id"), c["label"], language):
            pairs.setdefault(other.casefold(), (other, shown))
    issues = []
    for other, shown in sorted(pairs.values(), key=lambda p: -len(p[0])):
        if len(other) < 4:
            continue
        # the right name may contain the other one as a word ("gestão de DevOps")
        rest = re.sub(re.escape(shown), " ", text, flags=re.I)
        found = rf"(?<!\w){re.escape(other)}(?!\w)"
        if re.search(found, rest, re.I):
            issues.append({"kind": "name_not_in_session_language", "text": other, "expected": shown})
            text = re.sub(found, " ", text, flags=re.I)
    return issues


def check_reply(reply: str, state: dict, earlier: int | None = None,
                course_name: str | None = None) -> list[dict]:
    """Problems found in one reply, as [{"kind", "text"}]; empty if none."""
    hay = haystack(state, earlier)
    issues = []
    for m in QUOTE.finditer(reply):
        quote = next(g for g in m.groups() if g)
        if quote.rstrip(" .'\"’”").endswith("?"):
            continue                         # a question the teacher could ask
        if COMMAND.fullmatch(quote):
            continue                         # a command to type: "keep 1, 2, 6 and 9"
        pieces = [p for p in re.split(r"…|\.\.\.", quote) if len(p.split()) >= MIN_WORDS]
        missing = [p for p in pieces if _norm(p) not in hay
                   and not any(_norm(p) in w for w in app_wording())]
        if missing:
            issues.append({"kind": "quote_not_found", "text": quote[:200]})
    accepted = any(c.get("status") == "accepted" for c in state.get("text_changes") or [])
    unquoted = QUOTE.sub(" ", reply)
    if accepted and PAGE_CHANGED.search(unquoted) and not STILL_TO_APPLY.search(unquoted):
        issues.append({"kind": "says_page_changed", "text": PAGE_CHANGED.search(unquoted).group(0)})
    n_known = len(state.get("known") or [])
    for m in NUMBER.finditer(reply):
        n = int(m.group(1))
        if not 1 <= n <= n_known:
            issues.append({"kind": "unknown_skill_number", "text": m.group(0)})
    return issues + check_names(reply, state, course_name=course_name)
