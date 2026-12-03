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
