"""eval/prompt_cache.py's experiment-only parts: both arms from either order, the tag, the pages."""

import sys
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "eval"))

from prompt_cache import COURSES, SEARCH, experiment_messages, page_of  # noqa: E402

from esco_agent.assistant import SYSTEM  # noqa: E402
from esco_agent.web.intake import split_page  # noqa: E402

RULES = SYSTEM.split("\n\nCURRENT STATE\n")[0].format(language="English")
STATE = "CURRENT STATE\nON THE LIST: none"


def old_order():          # what the app sends
    return [SystemMessage(SYSTEM.format(language="English", state="ON THE LIST: none")),
            HumanMessage("<course>"), AIMessage("first answer")]


def new_order():          # what 9dbf5ae sent
    return [SystemMessage(RULES), HumanMessage("<course>"), AIMessage("first answer"), SystemMessage(STATE)]


def test_each_arm_is_the_same_from_either_order():
    for call in (old_order(), new_order()):
        assert experiment_messages(call, "before", None) == old_order()
        assert experiment_messages(call, "after", None) == new_order()
    assert old_order()[0].content == RULES + "\n\n" + STATE


def test_the_tag_is_at_the_very_start_of_the_system_prompt_in_both_arms():
    for arm in ("before", "after"):
        msgs = experiment_messages(old_order(), arm, "abc123")
        assert msgs[0].content.startswith("[session abc123]\nYou help a teacher")
        assert sum("abc123" in m.content for m in msgs) == 1


def test_each_dev_course_page_splits_into_its_sections_and_has_a_search_topic():
    assert len(COURSES) == 6 and set(SEARCH) == set(COURSES)
    for course in COURSES:
        kept, _ = split_page(page_of(course))
        assert list(kept) == ["Learning outcomes", "Contents"], course


def test_the_read_back_follows_the_cursor_past_an_empty_page():
    """Langfuse may return an empty page while a cursor remains (its API docs)."""
    from types import SimpleNamespace as NS

    from prompt_cache import read_back
    gen = {"type": "GENERATION", "name": "conversation", "traceId": "t", "metadata": {}, "model": "m",
           "startTime": "2026-12-03T00:00:00Z", "endTime": "2026-12-03T00:00:01Z",
           "usageDetails": {"input": 1}, "totalCost": 0.0}
    pages = {None: ([gen], "a"), "a": ([], "b"), "b": ([gen], None)}

    def get_many(cursor=None, **kw):
        data, nxt = pages[cursor]
        return NS(data=[NS(dict=lambda g=g: g) for g in data], meta=NS(cursor=nxt))
    client = NS(api=NS(observations=NS(get_many=get_many)))
    assert len(read_back(client, "s")) == 2


def test_the_audit_drops_the_langfuse_key_from_saved_observations():
    from audit import scrub
    o = {"id": "x", "metadata": {"scope.attributes.public_key": "pk-lf-x", "turn": 2}}
    assert scrub(o)["metadata"] == {"turn": 2} and "scope.attributes.public_key" in o["metadata"]
    assert scrub({"id": "y", "metadata": None})["metadata"] is None


def test_the_state_once_experiment_renders_the_state_on_every_call_only_in_before(monkeypatch):
    from langchain_core.messages import ToolMessage

    import prompt_cache
    from esco_agent import assistant, llm_calls
    monkeypatch.setattr(assistant, "state_for_call", assistant.state_for_call)   # restored after
    monkeypatch.setattr(llm_calls, "call", llm_calls.call)
    monkeypatch.setitem(prompt_cache.ARM, "experiment", "state_once")
    prompt_cache.patch_conversation_call()
    mid_turn = {"known": [], "occupations": [], "text_changes": [], "language": "en",
                "turn_state": "AS THE TURN STARTED", "messages": [ToolMessage("{}", tool_call_id="x")]}
    monkeypatch.setitem(prompt_cache.ARM, "arm", "after")
    assert assistant.state_for_call(mid_turn) == "AS THE TURN STARTED"
    monkeypatch.setitem(prompt_cache.ARM, "arm", "before")
    assert assistant.state_for_call(mid_turn) == "No skills yet."
