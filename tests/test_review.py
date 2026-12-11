"""The study's review design (REVIEW_DESIGN=1): which suggestions become cards, and the server's review
stage. Fakes only: no data, no API."""

import asyncio
import json
import random
import re

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from test_assistant import FAKE_ESCO, SECTIONS, Agent, Judge, call

from esco_agent import review
from esco_agent.assistant import Esco, build_assistant
from esco_agent.web.app import Sessions, create_app

N, CARDS = 20, 16                        # suggestions of the big page; its cards: 12 and 4 of ranks 13-20
LINES = [f"Students practise topic number {i} in the laboratory." for i in range(1, N + 1)]
PAGE = "Learning outcomes\n" + "\n".join(LINES) + "\nContents\nNothing more is said about these topics here."


class BigJudge:
    """Suggests topics 1..n, each with its own sentence; 3 and 4 also share one. v3 calls 4 related."""
    n, v3 = N, "ok"

    async def ainvoke(self, messages):
        prompt = messages[0][1]
        if '{"queries"' in prompt:
            return AIMessage(json.dumps({"queries": ["topics"]}))
        if "Suggested skills, each with" in prompt:
            if self.v3 == "broken":
                raise RuntimeError("no answer")
            if self.v3 == "bad reply":
                return AIMessage("not json")
            return AIMessage(json.dumps({"judgements": [{"skill": 1, "verdict": "shown"},
                                                        {"skill": 2, "verdict": "related"}]}))
        if '"translations"' in prompt:
            return AIMessage(json.dumps({"translations": ["temas"]}))
        out = []
        for line in prompt.split("For EVERY")[0].rstrip().rsplit("\n\n", 1)[-1].splitlines():
            head, _, rest = line.partition(". ")
            if head.isdigit():
                i = int(rest.split(":")[0].split()[-1])
                out.append({"skill": int(head), "verdict": "covered" if i <= self.n else "missing",
                            "sentences": ([i, 3] if i == 4 else [i]) if i <= self.n else []})
        return AIMessage(json.dumps({"judgements": out}))


async def many(text, k):
    """The whole text finds the topics in order, the one phrase in the opposite order."""
    order = range(1, N + 1) if "\n" in text else range(N, 0, -1)
    return [{"id": f"t{i}", "label": f"topic {i}", "type": "knowledge", "score": 0.5,
             "description": f"About topic {i}."} for i in order]


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("REVIEW_DESIGN", "1")
    monkeypatch.delenv("CONTRAST_STEP", raising=False)


def client(tmp_path, judge=None, esco=None, *replies):
    esco = esco or Esco(many, FAKE_ESCO.search_occupations, FAKE_ESCO.get_occupation_skills)
    sessions = Sessions(graph=build_assistant(esco, Agent(*replies), judge or BigJudge(), InMemorySaver()),
                        model="fake", results_dir=str(tmp_path))
    return TestClient(create_app(sessions)), sessions


def begin(c, *texts, lang="en"):
    sid = c.post("/api/session", json={"email": "t@ua.pt", "language": lang, "expected": "some skills",
                                       "course_name": "Topics"}).json()["session"]
    for text in texts or [PAGE]:
        r = c.post("/api/message", json={"session": sid, "text": text})
        assert r.status_code == 200, r.text
    return sid, r.json()


def answer(c, sid, number, ans, **kw):
    r = c.post("/api/review", json={"session": sid, "number": number, "answer": ans, **kw})
    assert r.status_code == 200, r.text
    return r.json()["review"]


def saved(sessions, sid):
    return json.loads(sessions.sessions[sid]["path"].read_text(encoding="utf-8"))


# --- which suggestions become cards ------------------------------------------------------------

def test_the_first_twelve_and_the_two_draws_with_their_probabilities():
    shown = [f"s{i}" for i in range(30)]
    related = {"groups": [{"skills": ["s0", "s1"], "verdicts": ["related", "shown"]},
                          {"skills": ["s2", "s3"], "verdicts": None}]}
    got = review.choose(shown, related, [shown], seed="x")
    s = got["skills"]
    assert s["s1"]["rank"] == 1 and s["s0"]["rank"] == 30                    # "related" goes last, not away
    assert [s[i]["v3"] for i in ("s0", "s1", "s2", "s4")] == ["related", "shown", "failed", "no shared sentence"]
    assert got["v3"] == "partly failed" and len(s) == 30 and got["drawn"] == {"13-20": 4, "21+": 1}
    ranked = sorted(shown, key=lambda i: s[i]["rank"])
    top, middle, tail = ranked[:12], ranked[12:20], ranked[20:]
    assert [sum(s[i]["card"] for i in band) for band in (top, middle, tail)] == [12, 4, 1]
    assert [{s[i]["p"] for i in band} for band in (top, middle, tail)] == [{1.0}, {0.5}, {0.1}]
    assert got == review.choose(shown, related, [shown], seed="x")
    rng = random.Random("x")                                                 # as the plan says: 13-20, then 21 on
    assert {i for i in middle if s[i]["card"]} == set(rng.sample(middle, 4))
    assert {i for i in tail if s[i]["card"]} == set(rng.sample(tail, 1))


def test_the_probabilities_are_the_real_ones():
    """Over many seeds each rank is a card as often as its saved probability says."""
    shown, seen = [str(i) for i in range(25)], dict.fromkeys(range(1, 26), 0)
    for seed in range(4000):
        for x in (got := review.choose(shown, None, [shown], seed=str(seed))["skills"]).values():
            seen[x["rank"]] += x["card"]
    assert all(seen[x["rank"]] / 4000 == pytest.approx(x["p"], abs=0.04) for x in got.values())


@pytest.mark.parametrize("n, cards", [(1, 1), (12, 12), (13, 13), (16, 16), (17, 16), (20, 16), (21, 17), (40, 17)])
def test_never_more_than_seventeen_cards(n, cards):
    got = review.choose([str(i) for i in range(n)], None, [], seed="x")["skills"].values()
    assert sum(s["card"] for s in got) == cards
    weights = sum(1 / s["p"] for s in got if s["card"])
    assert weights == pytest.approx(n)                          # the weights add up to the suggestions


def test_without_v3_the_ranks_alone_order():
    got = review.choose(["a", "b"], None, [["b", "a"]])
    assert got["v3"] == "failed" and got["skills"]["b"]["rank"] == 1 and got["skills"]["a"]["v3"] == "not judged"


# --- the review stage --------------------------------------------------------------------------

def test_off_by_default_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.delenv("REVIEW_DESIGN", raising=False)
    c, sessions = client(tmp_path)
    assert "design" not in c.get("/api/me").json()
    sid, r = begin(c)
    assert r["stage"] == "chat" and len(r["skills"]) == N and "review" not in r
    assert not any("more" in s for s in r["skills"])
    data = saved(sessions, sid)
    assert "design" not in data and "review" not in data
    assert "cap" not in data["agent"]["undecided"][0] and "review" not in data["agent"]["events"][0]
    assert c.post("/api/review", json={"session": sid, "number": 1, "answer": "no"}).status_code == 400


def test_the_review_blocks_the_chat_until_every_card_is_answered(tmp_path, on):
    c, sessions = client(tmp_path)
    sid, r = begin(c)
    assert c.get("/api/me").json()["design"] == "review"
    assert r["stage"] == "review" and len(r["review"]) == CARDS and r["skills"] == [] and r["chips"] == []
    assert f"review {CARDS} ESCO skills" in r["new"][-1]["content"]
    # in the page's order, unmarked: nothing in a card says whether it was drawn
    topics = [int(x["label"].split()[1]) for x in r["review"]]
    assert topics == sorted(topics) and [x["number"] for x in r["review"]] == list(range(1, CARDS + 1))
    assert set(r["review"][0]) == {"number", "label", "definition", "evidence", "url", "answer", "page_error", "on_list"}

    def refused(path, **body):
        x = c.post(path, json={"session": sid, **body})
        return x.status_code == 400
    assert refused("/api/message", text="hello") and refused("/api/finish")
    assert refused("/api/skill", number=1, action="accept")
    assert refused("/api/review/done")
    assert refused("/api/review", number=2, answer="no")              # not before card 1
    assert refused("/api/review", number=CARDS + 1, answer="no") and refused("/api/review", number=1, answer="maybe")
    for n in range(1, CARDS + 1):
        answer(c, sid, n, "yes_shown")
    r = c.post("/api/review/done", json={"session": sid}).json()
    assert r["stage"] == "chat" and "review" not in r
    assert sum(s["status"] == "accepted" for s in r["skills"]) == CARDS
    assert sum(bool(s.get("more")) for s in r["skills"]) == N - CARDS
    assert "has 16 skills" in r["new"][0]["content"] and "4 others" in r["new"][0]["content"]
    assert not any(x["key"] in ("keep_all", "why") for x in r["chips"])
    assert refused("/api/review", number=1, answer="no")              # closed


def test_every_suggestion_is_logged_with_its_rank_probability_and_v3_verdict(tmp_path, on):
    c, sessions = client(tmp_path)
    sid, _ = begin(c)
    data = saved(sessions, sid)
    skills = {s["label"]: s for s in data["agent"]["undecided"]}
    assert len(skills) == N and data["design"] == "review"
    assert skills["topic 4"]["cap"]["v3"] == "related" and skills["topic 3"]["cap"]["v3"] == "shown"
    assert skills["topic 4"]["cap"]["rank"] == N
    cards = [s for s in skills.values() if s["cap"]["card"]]
    assert sorted(s["shown_position"] for s in cards) == list(range(1, CARDS + 1))
    assert all(s["shown_position"] is None and s["more"] for s in skills.values() if not s["cap"]["card"])
    e = data["agent"]["events"][0]
    assert (e["review"]["top"], e["review"]["drawn"], e["review"]["v3"]) == (12, {"13-20": 4, "21+": 0}, "ok") and e["review"]["seed"]
    assert len(e["skills"]) == CARDS and len(e["more"]) == 4 and "contrast_dropped" not in e


@pytest.mark.parametrize("how, state, verdict", [("broken", "failed", "not judged"), ("bad reply", "partly failed", "failed")])
def test_if_v3_fails_the_linkers_ranks_order_the_cards(tmp_path, on, how, state, verdict):
    judge = BigJudge()
    judge.v3 = how
    c, sessions = client(tmp_path, judge)
    sid, r = begin(c)
    assert r["stage"] == "review"
    data = saved(sessions, sid)
    four = next(s for s in data["agent"]["undecided"] if s["label"] == "topic 4")
    assert data["agent"]["events"][0]["review"]["v3"] == state
    assert four["cap"]["v3"] == verdict and four["cap"]["rank"] < N


def test_a_reload_and_a_language_switch_keep_the_answers(tmp_path, on):
    c, sessions = client(tmp_path)
    sid, _ = begin(c)
    answer(c, sid, 1, "no", page_error=True, seconds=7.26)
    answer(c, sid, 2, "partly", on_list=True)
    back = c.post("/api/resume", json={"session": sid}).json()
    assert back["stage"] == "review" and back["skills"] == []
    assert [(x["answer"], x["page_error"], x["on_list"]) for x in back["review"][:3]] == [
        ("no", True, False), ("partly", False, True), (None, False, None)]
    pt = c.post("/api/language", json={"session": sid, "language": "pt"}).json()
    assert pt["stage"] == "review" and pt["language"] == "pt"
    assert [x["answer"] for x in pt["review"][:3]] == ["no", "partly", None]
    for n in range(3, CARDS + 1):
        answer(c, sid, n, "no")
    done = c.post("/api/review/done", json={"session": sid}).json()
    assert done["new"][0]["content"].startswith("Obrigado, a revisão está feita. A sua lista, à direita, tem 1 competência.")


def test_the_answers_become_the_list(tmp_path, on):
    c, sessions = client(tmp_path)
    sid, _ = begin(c)
    for n, (a, kw) in enumerate([("yes_shown", {}), ("yes_not_shown", {}), ("partly", {}), ("no", {"page_error": True}),
                                 ("not_sure", {}), ("yes_shown", {"on_list": False}), ("partly", {"on_list": True})], 1):
        answer(c, sid, n, a, **kw)
    for n in range(8, CARDS + 1):
        answer(c, sid, n, "no")
    r = c.post("/api/review/done", json={"session": sid}).json()
    s = {x["number"]: x for x in r["skills"]}
    # the list gets 1, 2, 3 (cards 1, 2 and 7); the rest follow in the cards' order
    assert [s[n]["status"] for n in range(1, 8)] == [
        "accepted", "accepted", "accepted", "rejected", "rejected", "pending", "rejected"]
    assert [bool(s[n].get("listed")) for n in (1, 2, 3, 4)] == [True, True, True, False]
    assert [s[n]["reject_reason"] for n in (4, 5, 7)] == ["partly", "no", "not_wanted"]
    assert s[5]["page_error"] and not s[8]["page_error"]
    assert s[2]["answer"] == "yes_not_shown" and not s[2]["in_text"] and s[2]["evidence"] == []
    assert s[2]["quoted"][0]["text"].startswith("Students practise") and "quoted" not in s[1]
    data = saved(sessions, sid)
    assert len(data["review"]["list"]) == 3


def test_only_a_no_can_say_the_page_is_wrong_and_a_new_answer_resets_the_override(tmp_path, on):
    c, _ = client(tmp_path)
    sid, _ = begin(c)
    assert answer(c, sid, 1, "partly", page_error=True, on_list=True)[0]["page_error"] is False
    assert answer(c, sid, 1, "no")[0]["on_list"] is False


# --- nothing suggested, and a first turn that fails -----------------------------------------------

class Nothing(BigJudge):
    n = 0


def test_nothing_suggested_skips_the_review_and_asks_for_the_contents_once(tmp_path, on):
    judge = Nothing()
    c, sessions = client(tmp_path, judge)
    sid, r = begin(c)
    assert r["stage"] == "contents" and "nothing to review" in r["new"][-1]["content"]
    assert "**contents** in English" in r["new"][-1]["content"]
    judge.n = 5                                              # the contents say more
    r = c.post("/api/message", json={"session": sid, "text": "\n".join(LINES)}).json()
    assert r["stage"] == "review" and len(r["review"]) == 5
    data = saved(sessions, sid)
    assert [e["event"] for e in data["first_turn"]] == ["nothing suggested", "ok"]
    assert "topic number 1 " in data["agent"]["course"]["Contents"]


@pytest.mark.parametrize("reply, says", [("none", "You can still talk to me"), ("\n".join(LINES), "still found no ESCO skill")])
def test_nothing_suggested_twice_or_no_contents_opens_the_chat(tmp_path, on, reply, says):
    c, _ = client(tmp_path, Nothing(), None, AIMessage("Hello."))
    sid, _ = begin(c)
    r = c.post("/api/message", json={"session": sid, "text": reply}).json()
    assert r["stage"] == "chat" and says in r["new"][-1]["content"]
    assert c.post("/api/message", json={"session": sid, "text": "hi"}).json()["new"][-1]["content"] == "Hello."


def test_a_first_turn_that_fails_is_retried_as_before(tmp_path, on):
    class Stalls(BigJudge):
        stalled = True

        async def ainvoke(self, messages):
            if self.stalled:
                raise asyncio.TimeoutError
            return await super().ainvoke(messages)
    judge = Stalls()
    c, sessions = client(tmp_path, judge)
    sid, r = begin(c)
    assert r["stage"] == "first_turn_failed" and r["chips"][0]["key"] == "retry_first_turn"
    assert saved(sessions, sid)["review"] is None
    judge.stalled = False
    r = c.post("/api/message", json={"session": sid, "text": "Try again", "from_button": "retry_first_turn"}).json()
    assert r["stage"] == "review" and len(r["review"]) == CARDS


# --- after the review ----------------------------------------------------------------------------

def test_every_change_to_the_list_has_its_phase(tmp_path, on):
    c, sessions = client(tmp_path, None, None, call("update_skill_list", accept=[2]), AIMessage("Added 2."))
    sid, _ = begin(c)
    for n in range(1, CARDS + 1):
        answer(c, sid, n, "yes_shown" if n == 1 else "not_sure" if n == 3 else "no")
    c.post("/api/review/done", json={"session": sid})
    c.post("/api/message", json={"session": sid, "text": "add number 2"})
    c.post("/api/skill", json={"session": sid, "number": CARDS + 1, "action": "accept"})   # "More suggestions"
    c.post("/api/skill", json={"session": sid, "number": 3, "action": "accept", "source": "finish"})
    events = [e for e in saved(sessions, sid)["agent"]["events"] if e["type"] in ("accepted", "rejected")]
    assert [e["phase"] for e in events] == ["review"] * (CARDS - 1) + ["chat", "chat", "finish"]
    assert c.post("/api/finish", json={"session": sid}).status_code == 200


def test_text_can_be_drafted_for_a_skill_the_page_does_not_show(tmp_path, on):
    """The judge had found a sentence; the teacher says the page doesn't show it, and the teacher wins."""
    class Cites(Judge):                      # the new text too, once it is on the page
        async def ainvoke(self, messages):
            new = next((ln for ln in messages[0][1].splitlines() if "Write and test C programs." in ln), "0.")
            self.COVERED = {**Judge.COVERED, **({"computer programming": [int(n)]} if (n := new.split(".")[0]).isdigit()
                                                and int(n) else {})}
            return await super().ainvoke(messages)
    Judge.drafts = [json.dumps({"section": "Contents", "after": "", "text": "Write and test C programs."})]
    c, sessions = client(tmp_path, Cites(), FAKE_ESCO,
                         call("suggest_text_change", skill="computer programming", mode="show"), AIMessage("Here."))
    sid, r = begin(c, SECTIONS["Learning outcomes"] + " Students learn to structure programs into functions.", SECTIONS["Contents"] + "\n- arrays, strings and structures in the C language")
    assert r["stage"] == "review"
    for x in r["review"]:
        answer(c, sid, x["number"], "yes_not_shown")
    c.post("/api/review/done", json={"session": sid})
    r = c.post("/api/message", json={"session": sid, "text": "The course unit already teaches “computer programming”, "
                                     "but the page doesn't show it. Suggest text."}).json()
    assert [(x["label"], x["status"]) for x in r["text_changes"]] == [("computer programming", "proposed")]


# --- what is saved per reviewed skill --------------------------------------------------------------

def test_the_session_file_has_every_answer_its_time_and_its_changes(tmp_path, on):
    c, sessions = client(tmp_path)
    sid, r = begin(c)
    answer(c, sid, 1, "not_sure", seconds=12.34)
    partial = saved(sessions, sid)["review"]                          # saved at once, before the end
    assert len(partial["answers"]) == 1 and partial["finished"] is None and "list" not in partial
    answer(c, sid, 1, "not_sure", seconds=15)                          # the same again: not a change
    answer(c, sid, 1, "no", seconds=20)
    answer(c, sid, 1, "no", page_error=True)
    answer(c, sid, 2, "yes_shown", seconds=-3, on_list=False)
    for n in range(3, CARDS + 1):
        answer(c, sid, n, "partly")
    c.post("/api/review/done", json={"session": sid})
    data = saved(sessions, sid)
    rev, shown = data["review"], data["agent"]["events"][0]["skills"]
    first, second = rev["answers"][shown[0]], rev["answers"][shown[1]]
    assert (first["answer"], first["page_error"], first["on_list"], first["override"]) == ("no", True, False, False)
    assert (first["seconds"], first["changed"], first["number"], first["sentences"]) == (12.3, 1, 1, [1])
    assert (second["seconds"], second["on_list"], second["override"], second["changed"]) == (0, False, True, 0)
    assert [(e["answer"], e["page_error"]) for e in rev["log"][:3]] == [("not_sure", False), ("no", False), ("no", True)]
    assert rev["log"][0]["was"] is None and rev["log"][1]["was"]["answer"] == "not_sure"
    assert rev["started"] <= rev["finished"] and rev["list"] == []
    assert set(rev["answers"]) == set(shown)


# --- the closing questions -------------------------------------------------------------------------

def test_the_closing_questions_fit_the_review(tmp_path, on):
    from esco_agent.web.questionnaire import STATEMENTS, questions
    c, sessions = client(tmp_path)
    sid, _ = begin(c)
    for n in range(1, CARDS + 1):
        answer(c, sid, n, "no")
    c.post("/api/review/done", json={"session": sid})
    r = c.post("/api/finish", json={"session": sid}).json()
    got = {lang: {s["key"]: s for s in q["statements"]} for lang, q in r["questions_by_language"].items()}
    assert got["en"]["evidence"]["text"].endswith("helped me answer.")
    assert got["pt"]["evidence"]["text"].endswith("ajudou-me a responder.")
    assert (got["en"]["conversation"]["na"], got["pt"]["conversation"]["na"]) == ("I didn't use it", "Não usei")
    assert (got["en"]["evidence"]["na"], got["pt"]["evidence"]["na"]) == ("I didn't use it", "Não usei")
    assert all("optional" in o["text"] for o in r["questions_by_language"]["en"]["open"])
    assert "platform" in got["en"]["vs_pof"]["text"] and "course page" not in str(got["en"])
    off = questions("en")
    assert r["questions"]["sus"] == off["sus"]                                    # SUS as it was
    changed = [a["key"] for a, b in zip(off["statements"], r["questions"]["statements"]) if a != b]
    assert changed == ["evidence", "conversation", "text_suggestions", "vs_pof"]
    assert off["statements"][1]["na"] is None                                     # and nothing with the setting off
    body = {"session": sid, "language": "en", "sus": [3] * 10, "open": {},
            "statements": {**{k: 4 for k in STATEMENTS}, "conversation": "na", "evidence": "na"}}
    assert c.post("/api/answers", json=body).json() == {"ok": True}
    assert saved(sessions, sid)["answers"]["statements"]["conversation"] == "na"


def test_without_the_review_design_the_conversation_item_needs_a_rating():
    from esco_agent.web.questionnaire import STATEMENTS, check_answers
    raw = {"sus": [3] * 10, "statements": {**{k: 4 for k in STATEMENTS}, "conversation": "na"}}
    with pytest.raises(ValueError, match="conversation"):
        check_answers(raw)
    assert check_answers(raw, review=True)["statements"]["conversation"] == "na"


# --- "not sure" at Finish --------------------------------------------------------------------------

def test_not_sure_at_finish_is_saved_apart_from_the_answers(tmp_path, on):
    c, sessions = client(tmp_path)
    sid, _ = begin(c)
    for n in range(1, CARDS + 1):
        answer(c, sid, n, "not_sure" if n <= 3 else "no")
    c.post("/api/review/done", json={"session": sid})
    c.post("/api/skill", json={"session": sid, "number": 2, "action": "accept", "source": "finish"})
    assert c.post("/api/finish", json={"session": sid, "not_sure": [1, 2, 4, 99]}).status_code == 200   # 4 was a "no"
    rev, shown = saved(sessions, sid)["review"], saved(sessions, sid)["agent"]["events"][0]["skills"]
    assert {i: x["added"] for i, x in rev["not_sure_at_finish"].items()} == {shown[0]: False, shown[1]: True}
    assert [rev["answers"][i]["answer"] for i in shown[:3]] == ["not_sure"] * 3 and rev["list"] == []
    c.post("/api/finish", json={"session": sid})                     # a reload of the questions: kept
    assert len(saved(sessions, sid)["review"]["not_sure_at_finish"]) == 2


# --- what the assistant is told about each skill ------------------------------------------------------

def test_the_assistant_is_told_which_skills_are_not_on_the_list(tmp_path, on):
    """The English laptop session of 11 Dec: asked about lab reports, the search found a skill that was only under
    "More suggestions", with the status "pending", and the reply said it was "already on the list"."""
    class Sees(Agent):
        async def ainvoke(self, messages):
            self.seen = messages
            return await super().ainvoke(messages)
    agent = Sees(call("find_skills", topic="topics", shown_as="topics"), AIMessage("Yes."))
    sessions = Sessions(graph=build_assistant(Esco(many, FAKE_ESCO.search_occupations, FAKE_ESCO.get_occupation_skills),
                                              agent, BigJudge(), InMemorySaver()), model="fake", results_dir=str(tmp_path))
    c = TestClient(create_app(sessions))
    sid, _ = begin(c)
    for n in range(1, CARDS + 1):
        answer(c, sid, n, {1: "yes_shown", 2: "not_sure"}.get(n, "no"))
    c.post("/api/review/done", json={"session": sid})
    c.post("/api/message", json={"session": sid, "text": "Is there a skill about topics?"})
    found = json.loads(next(m["content"] for m in saved(sessions, sid)["agent"]["transcript"] if m["role"] == "tool"))
    status = {x["number"]: x["status"] for x in found["already_known"]}
    assert status[1] == "on the list" and status[2] == "NOT on the list: suggested, not decided"
    assert status[3].startswith("NOT on the list, by the teacher's answer") and status[CARDS + 1] == "NOT on the list: under More suggestions"
    assert "pending" not in status.values() and len(status) == N
    state = "\n".join(str(m.content) for m in agent.seen)
    more = state[state.index('NOT ON THE LIST: UNDER "MORE SUGGESTIONS"'):state.index("NOT ON THE LIST, BY THE TEACHER'S ANSWER")]
    assert [f"  {n}. " in more for n in (1, 2, 3, CARDS + 1, 20)] == [False, False, False, True, True]


def test_a_skill_the_search_adds_says_it_is_not_on_the_list(tmp_path, on):
    from esco_agent.assistant import list_status
    assert list_status({"status": "pending"}) == "NOT on the list: suggested, not decided"
    assert list_status({"status": "accepted", "more": True}) == "on the list"      # kept from "More suggestions"


def test_without_the_review_design_the_assistant_sees_what_it_saw():
    from esco_agent.assistant import render_state
    text = render_state([{"id": "a", "label": "a", "type": "skill", "status": "pending", "description": "", "evidence": [],
                          "in_text": False, "origin": "x", "more": True}])
    assert "SUGGESTED, UNDECIDED" in text and "NOT ON THE LIST" not in text


def test_the_start_screen_gets_the_contact_and_the_date_only_in_the_review_design(tmp_path, on, monkeypatch):
    monkeypatch.setenv("STUDY_CONTACT", "study@example.org")
    monkeypatch.setenv("STUDY_DATA_UNTIL", "2027-12-31")
    c, _ = client(tmp_path)
    me = c.get("/api/me").json()
    assert (me["contact"], me["data_until"]) == ("study@example.org", "2027-12-31")
    monkeypatch.delenv("REVIEW_DESIGN")
    assert "contact" not in c.get("/api/me").json()


# --- the time in each phase ---------------------------------------------------------------------------

def test_the_time_per_phase_adds_up_and_is_checked(tmp_path, on, monkeypatch):
    c, sessions = client(tmp_path)
    sid, _ = begin(c)
    send = lambda phase, seconds: c.post("/api/time", json={"session": sid, "phase": phase, "seconds": seconds}).status_code  # noqa: E731
    assert [send("start", 100), send("review", 30.04), send("review", 12)] == [200] * 3
    assert [send("nap", 5), send("chat", -1), send("chat", 10**9)] == [400] * 3
    assert saved(sessions, sid)["phase_seconds"] == {"start": 100, "review": 42.0}
    monkeypatch.delenv("REVIEW_DESIGN")
    old, _ = begin(c)
    assert c.post("/api/time", json={"session": old, "phase": "chat", "seconds": 5}).status_code == 400
    assert "phase_seconds" not in saved(sessions, old)


# --- from the technical dry run (11 Dec) --------------------------------------------------------------

@pytest.mark.parametrize("lang, reply", [
    ("pt", "A página ainda só diz isto, os conteúdos são anunciados no início do semestre. Não tenho outro texto."),
    ("pt", "Não tem mais nada, nem em inglês."), ("en", "The page doesn't have anything else."), ("en", PAGE)])
def test_asked_for_the_contents_no_in_a_sentence_or_the_same_page_opens_the_chat(tmp_path, on, lang, reply):
    c, sessions = client(tmp_path, Nothing())
    sid, _ = begin(c, lang=lang)
    r = c.post("/api/message", json={"session": sid, "text": reply}).json()
    assert r["stage"] == "chat" and len(saved(sessions, sid)["first_turn"]) == 1      # not read again


def test_asked_for_the_contents_a_fuller_page_is_read_by_its_headings(tmp_path, on):
    judge = Nothing()
    c, sessions = client(tmp_path, judge)
    sid, _ = begin(c, "Learning outcomes\nTo be announced at the start of the semester.\nContents\nTo be announced at the start of the semester.")
    judge.n = 5
    r = c.post("/api/message", json={"session": sid, "text": PAGE}).json()
    course = saved(sessions, sid)["agent"]["course"]
    assert r["stage"] == "review" and course["Contents"] == "Nothing more is said about these topics here."
    assert course["Learning outcomes"] == "\n".join(LINES)


def test_portuguese_contents_are_still_asked_for_in_english(tmp_path, on):
    c, _ = client(tmp_path, Nothing())
    sid, _ = begin(c, lang="pt")
    r = c.post("/api/message", json={"session": sid, "text": "Os estudantes aprendem a programar com uma linguagem de alto nível."}).json()
    assert r["stage"] == "contents" and "está em português" in r["new"][-1]["content"]


def test_keep_the_suggested_ones_names_only_what_the_conversation_added():
    from esco_agent.web.app import suggestions
    skill = lambda i, status, **kw: {"id": i, "label": i, "status": status, "in_text": True, "origin": "x", **kw}  # noqa: E731
    known = [skill("a", "accepted", cap={"card": True}), skill("b", "pending", cap={"card": True}),       # b: "not sure"
             skill("c", "pending", cap={"card": False}, more=True), skill("d", "pending"), skill("e", "pending")]
    keep = lambda known, lang: [x["text"] for x in suggestions({"known": known}, lang) if x["key"] == "keep_all"]  # noqa: E731
    assert keep(known, "en") == ["Keep numbers 4, 5"] and keep(known, "pt") == ["Manter as números 4, 5"]
    assert keep(known[3:], "en") == ["Keep all the suggested ones"]                # no review: as before


# --- fixes after pilot 1 and the dry run (11 Dec) -----------------------------------------------------

from esco_agent import assistant as assistant_module  # noqa: E402
from esco_agent.assistant import (next_free_number, place_by_number, render_state, restore_numbers)  # noqa: E402

CONTENTS = "1. Basics\n1.1. Terms\n2. Publishing\n2.5. Formats\n2.6. Social networks\n- the main ones\n3. Analysis\n3.1 Metrics"


def test_a_numbered_text_gets_a_free_number_and_goes_after_the_one_before_it():
    assert next_free_number("2.6. Content tools", CONTENTS, []) == "2.7. Content tools"
    assert next_free_number("2.6. Content tools", CONTENTS, ["2.7. Another"]) == "2.8. Content tools"
    assert next_free_number("2.7. Content tools", CONTENTS, []) == "2.7. Content tools"
    assert next_free_number("3 hours of lab work", CONTENTS, []) == "3 hours of lab work"
    assert place_by_number("2.7. Content tools", CONTENTS) == "- the main ones"          # after 2.6 and its line
    assert place_by_number("3.2 Reports", CONTENTS) == "3.1 Metrics"
    assert place_by_number("Content tools", CONTENTS) is None and place_by_number("2. X", "No numbers here.") is None


def test_quotes_keep_the_number_they_have_on_the_page():
    skill = {"evidence": [{"section": "Contents", "text": t} for t in ("1 Metrics", "6. Social networks", "Basics", "the main ones")]}
    for _ in range(2):                                                                   # twice: nothing is added again
        restore_numbers([skill], {"Contents": CONTENTS})
    assert [e["text"] for e in skill["evidence"]] == ["3.1 Metrics", "2.6. Social networks", "1. Basics", "the main ones"]


class Drafts(Nothing):
    """Suggests nothing, finds topic 1 in no text, and writes the drafts given."""
    def __init__(self, *texts, passes=True):
        self.texts, self.passes = list(texts), passes

    async def ainvoke(self, messages):
        prompt = messages[0][1]
        if '"after": "..."' in prompt:
            text = self.texts.pop(0)
            return AIMessage(json.dumps({"section": "Contents", "after": "2.5. Formats", "text": text,
                                         "add_to_course": ["Something"]}))
        return await super().ainvoke(messages)


def drafting(tmp_path, monkeypatch, drafts, verdicts, *replies):
    """A session past an empty first turn, whose checks of drafts give `verdicts`, in order."""
    verdicts = list(verdicts)
    real = assistant_module.suggest_skills

    async def suggest(skills, llm, sections, **kw):
        out = await real(skills, llm, sections, **kw)
        if len(skills) == 1 and verdicts and any(t in sections.get("Contents", "") for t in drafts_seen):
            if verdicts.pop(0):
                new = next(ln for ln in sections["Contents"].splitlines() if any(t in ln for t in drafts_seen))
                return {**out, "rejected": [], "unverified": [], "suggested": [
                    {**skills[0], "evidence": [{"sentence": 1, "section": "Contents", "text": assistant_module.split_sentences(new)[0]}]}]}
        return out
    drafts_seen = ["Content tools", "Own words"]
    monkeypatch.setattr(assistant_module, "suggest_skills", suggest)
    c, sessions = client(tmp_path, Drafts(*drafts), None, *replies)
    sid, _ = begin(c, "Learning outcomes\nStudents publish content on line every week of the term.\nContents\n" + CONTENTS)
    c.post("/api/message", json={"session": sid, "text": "none"})
    return c, sessions, sid


def say(c, sid, text="go on"):
    return c.post("/api/message", json={"session": sid, "text": text}).json()


def test_a_second_draft_replaces_the_first_and_the_teachers_number_decides_the_place(tmp_path, on, monkeypatch):
    draft = lambda: call("suggest_text_change", skill="topic 1", mode="show")  # noqa: E731
    c, _, sid = drafting(tmp_path, monkeypatch, ["2.6. Content tools"] * 2, [True, True, True],
                         call("find_skills", topic="topic"), AIMessage("Found."), draft(), AIMessage("Here."), draft(), AIMessage("Again."),
                         call("decide_text_change", change=1, decision="accept", edited_text="2.7. Own words"), AIMessage("Done."))
    for _ in range(3):
        r = say(c, sid)
    assert [(x["number"], x["text"], x["status"]) for x in r["text_changes"]] == [(1, "2.7. Content tools", "proposed")]
    r = say(c, sid)
    assert [(x["text"], x["status"]) for x in r["text_changes"]] == [("2.7. Own words", "accepted")]
    after = c.post("/api/finish", json={"session": sid}).json()["sections_after"]["Contents"].splitlines()
    assert after[after.index("2.7. Own words") - 1] == "- the main ones" and after[after.index("2.7. Own words") + 1] == "3. Analysis"


def test_text_for_a_skill_already_taught_is_never_a_change_to_the_course_unit(tmp_path, on, monkeypatch):
    """The first drafts fail, so the assistant drafts as for a new topic: still text for the page."""
    c, sessions, sid = drafting(tmp_path, monkeypatch, ["Content tools a", "Content tools b", "Content tools c"], [False, False, True],
                                call("find_skills", topic="topic"), AIMessage("Found."),
                                call("suggest_text_change", skill="topic 1", mode="show"), AIMessage("Here."))
    say(c, sid)
    (change,) = say(c, sid)["text_changes"]
    assert change["mode"] == "show" and change["add_to_course"] == [] and change["text"] == "Content tools c"
    told = saved(sessions, sid)["agent"]["transcript"][-2]["content"]
    assert "guess" in told and "start teaching" not in told


def test_the_search_is_shown_in_english_in_an_english_session(tmp_path, on):
    c, sessions = client(tmp_path, Nothing(), None, call("find_skills", topic="plan a project", shown_as="planear um projeto"),
                         AIMessage("Nothing."))
    sid, _ = begin(c)
    say(c, sid, "none")
    say(c, sid, "planning?")
    found = json.loads(next(m["content"] for m in saved(sessions, sid)["agent"]["transcript"] if m["role"] == "tool"))
    assert found["topic"] == "plan a project"


def test_occupations_with_no_essential_skill_on_the_list_go_last(tmp_path, on):
    async def occupations(ids, prefix, k, **kw):
        return [{"id": i, "label": i, "isco_group": "1", "score": 0.5, "top_matching_skills": []} for i in ("zero", "two", "one")]

    async def skills(i):
        return {"id": i, "label": i, "description": "", "essential": [{"id": x, "label": x} for x in {
            "zero": ["x"], "two": ["t1", "t2", "x"], "one": ["t1", "y"]}[i]]}
    sessions = Sessions(graph=build_assistant(Esco(many, occupations, skills), Agent(call("find_occupations"), AIMessage("These.")),
                                              BigJudge(), InMemorySaver()), model="fake", results_dir=str(tmp_path))
    c = TestClient(create_app(sessions))
    sid, _ = begin(c)
    for n in range(1, CARDS + 1):
        answer(c, sid, n, "yes_shown")
    c.post("/api/review/done", json={"session": sid})
    assert [o["label"] for o in say(c, sid)["occupations"]] == ["two", "one", "zero"]


def test_the_assistant_sees_answered_and_removed_skills_apart(monkeypatch, on):
    skill = lambda **kw: {"id": "t1", "label": "topic", "type": "skill", "description": "D", "evidence": [],  # noqa: E731
                          "in_text": True, "origin": "x", **kw}
    state = render_state([skill(status="rejected", answer="partly", reject_reason="partly"),
                          skill(status="rejected", answer="yes_shown", reject_reason="not_taught")])
    answered, removed = state.split("NOT ON THE LIST: REMOVED BY THE TEACHER")
    assert "1. topic [skill] - answered: only partly" in answered and "2. topic" in removed


def test_the_fixed_messages_say_microcredential_and_where_the_text_is(tmp_path, on):
    c, _ = client(tmp_path)
    r = c.post("/api/session", json={"email": "t@ua.pt", "language": "en", "expected": "some skills", "course_name": "Topics"}).json()
    hello = r["chat"][0]["content"]
    assert "learning outcomes in English" in hello and "Objetivos de Aprendizagem / Learning Outcomes" in hello
    from esco_agent.assistant import TEXT
    from esco_agent.web import intake
    from esco_agent.web.app import CHIPS, REVIEW_TEXT, in_review_words
    shown = [*intake.REVIEW_MESSAGES.values(), *REVIEW_TEXT.values(), *({k: t[k] for k in ("review", "review_none")} for t in TEXT.values()),
             *({k: in_review_words(v) for k, v in c.items()} for c in CHIPS.values())]
    assert not [x for d in shown for x in d.values() if re.search(r"\bcourse|\bpages?\b|unidade curricular|\bUC\b|página", x, re.I)]


# invented, laid out like a proposal's form: the Portuguese, then the English
PT_OUT = "Objetivos de Aprendizagem / Learning Outcomes\nO1. Planear uma horta pequena;\nO2. Escolher as plantas para cada estação."
EN_OUT = "O1. Plan a small vegetable garden;\nO2. Choose the plants for each season of the year."
PT_CON = "Conteúdos programáticos / Training Unit Contents\nC1. Conceitos fundamentais e regras de rega\nC2. As estações e as plantas"
EN_CON = "C1. Basic concepts and watering rules\nC2. Seasons, plants and the vegetable garden"
WHOLE = ("I. INTRODUÇÃO\nEsta microcredencial é nova.\nI. INTRODUCTION\nThis is new.\nIV. ACESSO\nTodos.\nVIII. CUSTOS\nA definir.\n"
         f"{PT_OUT}\n{EN_OUT}\n{PT_CON}\n{EN_CON}\nMetodologias de ensino / Teaching methods\nAulas.")


@pytest.mark.parametrize("stage, text, then, says", [
    ("outcomes", EN_OUT, "contents", "only the contents in English"),
    ("outcomes", f"Learning Outcomes\n{EN_OUT}\nTraining Unit Contents\n{EN_CON}", "ready", ""),
    ("outcomes", f"{PT_OUT}\n\n{EN_OUT}", "outcomes", "Some of this text is in Portuguese"),
    ("outcomes", PT_OUT, "outcomes", "This text is in Portuguese"),
    ("outcomes", WHOLE, "outcomes", "only **the learning outcomes** in English"),
    ("outcomes", "word " * 4000, "outcomes", "whole proposal"),
    ("outcomes", "I don't have them", "outcomes", "English translation"),
    ("contents", EN_CON, "ready", ""), ("contents", "não tenho", "ready", ""), ("contents", "none", "ready", ""),
    ("contents", f"{PT_CON}\n\n{EN_CON}", "contents", 'in Portuguese. Paste only **the contents** in English'),
    ("contents", WHOLE, "contents", 'write "none"'), ("contents", f"Learning Outcomes\n{EN_OUT}", "contents", "only the contents")])
def test_the_proposal_intake_takes_only_the_english_parts(stage, text, then, says):
    from esco_agent.web.intake import proposal_step
    r = proposal_step(stage, text, "en")
    assert r["stage"] == then and says in r["reply"], r["reply"]
    if then != stage:
        kept = r.get("outcomes", "") + r.get("contents", "")
        assert "Learning Outcomes" not in kept and "Contents" not in kept              # headings are not content
    if "O1. Plan " in text and then in ("contents", "ready") and stage == "outcomes":
        assert r["outcomes"] == EN_OUT


def test_a_refused_proposal_is_not_kept_in_the_session_file(tmp_path, on):
    c, sessions = client(tmp_path)
    sid = c.post("/api/session", json={"email": "t@ua.pt", "language": "pt", "expected": "grow plants", "course_name": "Horta"}).json()["session"]
    r = c.post("/api/message", json={"session": sid, "text": WHOLE + "\nCoordenador: Nome Inventado\n" + "texto " * 3000})
    assert r.status_code == 200 and "proposta inteira" in r.json()["new"][-1]["content"]
    assert "Nome Inventado" not in sessions.sessions[sid]["path"].read_text(encoding="utf-8")


def test_the_session_says_whether_there_was_a_review(tmp_path, on):
    c, _ = client(tmp_path, Nothing())
    sid, _ = begin(c)
    assert c.post("/api/message", json={"session": sid, "text": "none"}).json()["reviewed"] is False


def test_the_assistants_instructions_say_microcredential_and_proposal():
    from esco_agent.assistant import study_system, study_words
    from esco_agent.grounding import PAGE_CHANGED, STILL_TO_APPLY
    text = study_system()
    left = re.sub(r"<course>|(?:not_in_course_text|add_to_course)", "", text).split("Its text is part of a proposal")
    assert len(left) == 2 and not re.search(r"\bcourse\b|\bpage\b", left[1].split("to the teacher.", 1)[1], re.I)
    assert "<course>" in text and "not_in_course_text" in text and "{state}" in text
    assert study_words("not yet on the page") == "not yet on the page"                 # the first design's words stay
    assert PAGE_CHANGED.search("O texto já está na proposta") and PAGE_CHANGED.search("It is now in the proposal")
    assert STILL_TO_APPLY.search("por aplicar na proposta") and STILL_TO_APPLY.search("not yet in the proposal")


def test_removing_a_skill_closes_its_undecided_text_change(tmp_path, on, monkeypatch):
    """By the button or in the conversation; it opens again if the skill comes back. Never an accepted one."""
    c, sessions, sid = drafting(tmp_path, monkeypatch, ["Content tools"] * 2, [True, True, True, True],
                                call("find_skills", topic="topic"), AIMessage("Found."),
                                call("update_skill_list", add_not_in_text=["topic 1"]), AIMessage("Added."),
                                call("suggest_text_change", skill="topic 1", mode="show"), AIMessage("Here."),
                                call("update_skill_list", reject=[1], reject_reason="not_taught"), AIMessage("Removed."),
                                call("update_skill_list", accept=[1]), AIMessage("Back."),
                                call("decide_text_change", change=1, decision="accept"), AIMessage("Accepted."))
    status = lambda r: [x["status"] for x in r["text_changes"]]  # noqa: E731
    button = lambda **kw: c.post("/api/skill", json={"session": sid, "number": 1, **kw}).json()  # noqa: E731
    say(c, sid), say(c, sid)
    assert status(say(c, sid)) == ["proposed"]
    assert status(button(action="reject", reason="not_taught")) == ["rejected"]
    assert status(button(action="accept")) == ["proposed"]
    assert status(say(c, sid)) == ["rejected"]
    (change,) = saved(sessions, sid)["agent"]["text_changes"]
    assert change["closed_with_skill"] == "proposed"                  # the analysis: not a decision on the text
    told = json.loads([m for m in saved(sessions, sid)["agent"]["transcript"] if m["role"] == "tool"][-1]["content"])
    assert told["text_changes_now"] == [{"change": 1, "status": "rejected"}]
    assert status(say(c, sid)) == ["proposed"]
    assert status(say(c, sid)) == ["accepted"]
    assert status(button(action="reject", reason="not_taught")) == ["accepted"]
    types = [e["type"] for e in saved(sessions, sid)["agent"]["events"] if e["type"].startswith("text_change_")]
    assert [t for t in types if t != "text_change_recheck"] == [
        "text_change_proposed"] + ["text_change_closed", "text_change_reopened"] * 2 + ["text_change_accepted"]


def test_a_skill_left_undecided_in_the_conversation_is_in_the_list(tmp_path, on, monkeypatch):
    c, sessions, sid = drafting(tmp_path, monkeypatch, [], [], call("find_skills", topic="topic"), AIMessage("Found."),
                                call("update_skill_list", add_not_in_text=["topic 1"], add_undecided=["topic 2"]),
                                AIMessage("Topic 2 stays undecided."))
    say(c, sid)
    r = say(c, sid)
    assert [(s["number"], s["label"], s["status"]) for s in r["skills"]] == [
        (1, "topic 1", "accepted"), (2, "topic 2", "pending")]
    assert not r["skills"][1].get("more") and not r["skills"][1].get("answer")      # so Finish asks about it
    assert [s["label"] for s in saved(sessions, sid)["agent"]["undecided"]] == ["topic 2"]


def test_the_undecided_option_is_only_in_the_review_design(on, monkeypatch):
    agent = Agent()
    bound = []
    monkeypatch.setattr(agent, "bind_tools", lambda tools: bound.append(json.dumps(tools)) or agent)
    build_assistant(FAKE_ESCO, agent, BigJudge(), InMemorySaver())
    monkeypatch.delenv("REVIEW_DESIGN")
    build_assistant(FAKE_ESCO, agent, BigJudge(), InMemorySaver())
    assert "add_undecided" in bound[0] and bound[1] == json.dumps(assistant_module.TOOLS)
