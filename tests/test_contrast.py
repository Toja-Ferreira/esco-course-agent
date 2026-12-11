"""The contrast step: grouping, the reply's checks, and that it is off unless set. No API."""
import asyncio
import json

import pytest
from langchain_core.messages import AIMessage

from esco_agent import contrast, llm_calls


def skill(i, *sentences, kind="knowledge"):
    return {"id": i, "label": f"skill {i}", "type": kind, "description": f"about {i}",
            "evidence": [{"sentence": n, "section": "Contents", "text": f"line {n}"} for n in sentences]}


def verdicts(*words):
    return json.dumps({"judgements": [{"skill": n, "verdict": w} for n, w in enumerate(words, 1)]})


class Scripted:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    async def ainvoke(self, messages):
        self.prompts.append(messages[-1][1])
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return AIMessage(r)


def run(skills, *replies):
    llm = Scripted(*replies)
    return asyncio.run(contrast.contrast(skills, llm, "Course X")), llm


def ids(skills):
    return [s["id"] for s in skills]


def test_groups_are_connected_by_shared_sentences():
    g = contrast.groups([skill("a", 1), skill("b", 3), skill("c", 2), skill("d", 1, 2), skill("e", 4), skill("f", 4)])
    assert [ids(x) for x in g] == [["a", "c", "d"], ["e", "f"]]        # a and c only through d; b alone


def test_related_skills_are_dropped_and_a_skill_outside_a_group_never():
    out, llm = run([skill("a", 1, 2), skill("alone", 9), skill("b", 2, kind="skill/competence")], verdicts("shown", "related"))
    assert ids(out["kept"]) == ["a", "alone"] and ids(out["dropped"]) == ["b"]
    assert "1. skill a (knowledge): about a [sentences 1, 2]" in llm.prompts[0]
    assert "2. skill b (activity): about b [sentences 2]" in llm.prompts[0]
    assert "2. [Contents] line 2" in llm.prompts[0] and "skill alone" not in llm.prompts[0]


def test_no_group_no_call():
    out, llm = run([skill("a", 1), skill("b", 2)])
    assert ids(out["kept"]) == ["a", "b"] and llm.prompts == []


@pytest.mark.parametrize("bad", [
    "not json", verdicts("shown"), verdicts("shown", "related", "related"), verdicts("shown", "maybe"), "[]",
    '{"judgements": [{"skill": 1, "verdict": "shown"}, {"skill": 1, "verdict": "related"}]}',
    '{"judgements": null}', '{"judgements": [{"skill": true, "verdict": "shown"}, {"skill": 2, "verdict": "related"}]}'])
def test_a_bad_reply_is_retried_once_then_the_group_is_kept(bad):
    two = [skill("a", 1), skill("b", 1)]
    out, llm = run(two, bad, verdicts("shown", "related"))
    assert ids(out["kept"]) == ["a"] and "had problems" in llm.prompts[1]
    out, llm = run(two, bad, bad)
    assert ids(out["kept"]) == ["a", "b"] and len(llm.prompts) == 2 and out["groups"][0]["verdicts"] is None


def test_a_model_that_does_not_answer_keeps_the_group():
    llm_calls.start()
    out, _ = run([skill("a", 1), skill("b", 1)], TimeoutError(), TimeoutError())
    assert ids(out["kept"]) == ["a", "b"] and out["dropped"] == []


def test_the_first_turn_runs_it_only_when_set(monkeypatch):
    from langgraph.checkpoint.memory import InMemorySaver

    from esco_agent.assistant import build_assistant
    from test_assistant import FAKE_ESCO, SECTIONS, Agent, Judge

    class Both(Judge):
        COVERED = {"computer programming": [1], "perform software unit testing": [1, 2]}
        contrasts = 0

        async def ainvoke(self, messages):
            if "Suggested skills, each with" in messages[0][1]:
                Both.contrasts += 1
                return AIMessage(verdicts("related", "shown"))
            return await super().ainvoke(messages)

    def first():
        graph = build_assistant(FAKE_ESCO, Agent(), Both(), InMemorySaver())
        return asyncio.run(graph.ainvoke({"sections": SECTIONS, "language": "en"},
                                         {"configurable": {"thread_id": "t"}}))
    monkeypatch.delenv("CONTRAST_STEP", raising=False)
    off = first()
    assert [k["id"] for k in off["known"]] == ["prog", "test"] and Both.contrasts == 0
    assert not any(k.startswith("contrast") for k in off["events"][0])
    monkeypatch.setenv("CONTRAST_STEP", "1")
    on = first()
    assert [k["id"] for k in on["known"]] == ["test"] and Both.contrasts == 1
    assert on["events"][0]["contrast_dropped"] == ["prog"]
