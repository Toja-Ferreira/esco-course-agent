"""The skill assistant graph, with scripted LLMs and fake ESCO lookups. No data or API."""

import asyncio
import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from esco_agent.assistant import (Esco, build_assistant, export, render_state,
                                  save_session, session_path)

SECTIONS = {"Learning outcomes": "Students write programs in C. They test their code.",
            "Contents": "- pointers and dynamic memory\n- the Linux command line"}


def skill(i, label, kind="knowledge", description=""):
    return {"id": i, "label": label, "type": kind, "score": 0.9, "description": description}


ESCO = {s["id"]: s for s in [
    skill("prog", "computer programming", description="The techniques of software development."),
    skill("test", "perform software unit testing", "skill", "Test single units of source code."),
    skill("cpp", "C++", description="The C++ language."),
    skill("os", "operating systems", description="Features of operating systems such as Linux."),
    skill("kali", "Kali Linux", description="A penetration testing tool."),
]}
OCCUPATIONS = [
    {"id": "dev", "label": "software developer", "isco_group": "2512", "score": 0.5,
     "top_matching_skills": [{"id": "prog", "label": "computer programming", "relation": "essential"}]},
    {"id": "lect", "label": "computer science lecturer", "isco_group": "2310", "score": 0.3,
     "top_matching_skills": []},
]
ESSENTIAL = {"dev": [("prog", "computer programming"), ("test", "perform software unit testing"),
                     ("os", "operating systems"), ("dbg", "debug software")]}
searches = []


async def link(text, k):
    if "linux" in text.lower() and "\n" not in text:
        return [ESCO["os"], ESCO["kali"], ESCO["prog"]]
    return [ESCO["prog"], ESCO["test"], ESCO["cpp"]]


async def search_occupations(skill_ids, isco_prefix, k, min_matched=1):
    searches.append((skill_ids, isco_prefix))
    min_seen.append(min_matched)
    return [o for o in OCCUPATIONS if (not isco_prefix or o["isco_group"].startswith(isco_prefix))
            and len(o.get("top_matching_skills") or [None]) >= min_matched]


min_seen = []


async def get_occupation_skills(occupation_id):
    return {"id": occupation_id, "label": "software developer", "isco_group": "2512",
            "description": f"description of {occupation_id}", "optional": [],
            "essential": [{"id": i, "label": l, "type": "skill",
                           "description": ESCO[i]["description"] if i in ESCO else "Find and fix faults."}
                          for i, l in ESSENTIAL.get(occupation_id, [])]}


FAKE_ESCO = Esco(link, search_occupations, get_occupation_skills)


class Judge:
    """Query step: one query. Judge steps: verdict by skill name."""
    COVERED = {"computer programming": [1], "perform software unit testing": [2],
               "operating systems": [4]}

    drafts = []     # replies to the text-change prompt, in order

    async def ainvoke(self, messages):
        prompt = messages[0][1]
        if '{"queries"' in prompt:
            return AIMessage(json.dumps({"queries": ["test code"]}))
        if '"section": "..."' in prompt:          # a text-change draft
            Judge.prompts.append(prompt)
            return AIMessage(Judge.drafts.pop(0))
        if '{"reason"' in prompt:                  # why a draft failed the check
            Judge.prompts.append(prompt)
            return AIMessage(json.dumps({"reason": "It does not mention a debugger."}))
        covered = dict(self.COVERED)
        if "gdb" in prompt:            # the revised course mentions a debugger
            line = next(l for l in prompt.splitlines() if "gdb" in l)
            covered["debug software"] = [int(line.split(".")[0])]
        block = prompt.split("For EVERY")[0].rstrip().rsplit("\n\n", 1)[-1]
        out = []
        for line in block.splitlines():
            head, _, rest = line.partition(". ")
            if head.isdigit():
                sents = covered.get(rest.split(":")[0], [])
                out.append({"skill": int(head), "verdict": "covered" if sents else "missing",
                            "sentences": sents})
        return AIMessage(json.dumps({"judgements": out}))


Judge.prompts = []


class Agent:
    """Plays the conversation LLM: each reply is scripted, prompts are recorded."""
    def __init__(self, *replies):
        self.replies, self.systems = list(replies), []

    def bind_tools(self, tools):
        self.tools = [t["function"]["name"] for t in tools]
        return self

    async def ainvoke(self, messages):
        self.systems.append(messages[0].content)
        return self.replies.pop(0)


def call(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": name, "type": "tool_call"}])


def run(agent, turns, language="en", judge=None, course_name="Programming in C"):
    async def go():
        graph = build_assistant(FAKE_ESCO, agent, judge or Judge(), InMemorySaver())
        cfg = {"configurable": {"thread_id": "t"}}
        state = await graph.ainvoke({"sections": SECTIONS, "language": language, "course_name": course_name,
                                     "messages": [HumanMessage("course")]}, cfg)
        states = [state]
        for q in turns:
            states.append(await graph.ainvoke({"messages": [HumanMessage(q)]}, cfg))
        return states
    return asyncio.run(go())


def last_result(state):
    return json.loads(next(m.content for m in reversed(state["messages"])
                           if isinstance(m, ToolMessage)))


def test_first_turn_suggests_supported_skills_with_evidence():
    (s,) = run(Agent(), [])
    assert [k["label"] for k in s["known"]] == ["computer programming",
                                                "perform software unit testing"]  # C++ judged out
    text = s["messages"][-1].content
    # a summary: the counts and where the list is, not the list (3 Dec audit, finding 9)
    assert "found 2 ESCO skills that the text supports: all specific to this course." in text
    assert "list on the right" in text and '"why number 3?"' in text and '"remove 3"' in text
    assert "computer programming" not in text and "Students write programs" not in text
    assert s["known"][1]["origin"] == "search 'test code'"
    assert s["events"][0]["type"] == "suggested" and s["events"][0]["judge_rejected"] == ["cpp"]


def test_first_turn_in_portuguese():
    (s,) = run(Agent(), [], language="pt")
    assert s["messages"][-1].content.startswith("Li a unidade curricular (Learning outcomes, Contents)")


def test_accept_reject_search_and_add_a_skill_not_in_the_text():
    agent = Agent(
        call("update_skill_list", accept=[1], reject=[2], reject_reason="other",
             reject_note="too generic"),
        AIMessage("Kept 1."),
        call("find_skills", topic="Linux"), AIMessage("Found 3; Kali Linux is not in the text."),
        call("update_skill_list", accept=[3], add_not_in_text=["kali linux"]), AIMessage("Added."),
        AIMessage("Because sentence X."))
    _, s1, s2, s3, s4 = run(agent, ["keep 1, drop 2", "anything on Linux?",
                                    "add both", "why number 3?"])
    assert agent.tools == ["update_skill_list", "find_skills", "find_occupations",
                           "check_occupation_gap", "suggest_text_change", "decide_text_change"]
    assert [k["status"] for k in s1["known"]] == ["accepted", "rejected"]

    found = last_result(s2)
    assert found["supported_by_course_text"] == [{
        "number": 3, "label": "operating systems",
        "definition": "Features of operating systems such as Linux.",
        "evidence": [{"section": "Contents", "text": "the Linux command line"}]}]
    # not in the text: named, but no number until the teacher asks for it
    assert found["not_in_course_text"] == [{"label": "Kali Linux",
                                            "definition": "A penetration testing tool."}]
    assert found["already_known"] == [{"number": 1, "label": "computer programming",
                                       "status": "accepted"}]
    assert len(s2["known"]) == 3 and list(s2["offered"]) == ["kali"]

    assert [(k["label"], k["status"], k["in_text"]) for k in s3["known"]] == [
        ("computer programming", "accepted", True),
        ("perform software unit testing", "rejected", True),
        ("operating systems", "accepted", True),
        ("Kali Linux", "accepted", False)]
    assert s3["offered"] == {}

    # the LLM sees the current list, evidence and origin on every turn
    last = agent.systems[-1]
    assert "ON THE LIST" in last and "4. Kali Linux [knowledge]" in last and "NOT IN TEXT" in last
    assert '"the Linux command line" (Contents)' in last and "found by: a search on one of the course's topics" in last
    assert "search 'Linux'" not in last           # the search phrase is internal
    assert "2. perform software unit testing" in last.split("REJECTED BY THE TEACHER")[1]

    out = export(s4)
    assert [(x["number"], x["label"], x["in_text"]) for x in out["skills"]] == [
        (1, "computer programming", True), (3, "operating systems", True), (4, "Kali Linux", False)]
    assert out["skills"][0]["uri"] == "http://data.europa.eu/esco/skill/prog"
    assert [e["type"] for e in out["events"]] == ["suggested", "accepted", "rejected", "search",
                                                  "accepted", "accepted"]
    assert out["events"][-1] == {**out["events"][-1], "skill": "kali", "was": "offered",
                                 "in_text": False}
    assert [m["role"] for m in out["transcript"]][:3] == ["human", "ai", "human"]
    assert out["transcript"][2]["content"] == "keep 1, drop 2"
    assert out["transcript"][3]["tool_calls"] == [{"name": "update_skill_list",
                                                   "args": {"accept": [1], "reject": [2],
                                                            "reject_reason": "other",
                                                            "reject_note": "too generic"}}]


def test_numbers_stay_consecutive_across_searches():
    agent = Agent(call("find_skills", topic="Linux"), AIMessage("."),
                  call("find_skills", topic="Linux tools"), AIMessage("."))
    _, _, s = run(agent, ["linux?", "again?"])
    assert [k["label"] for k in s["known"]] == ["computer programming",
                                                "perform software unit testing",
                                                "operating systems"]
    again = last_result(s)       # second search: nothing new is numbered or re-judged
    assert again["supported_by_course_text"] == []
    assert [x["number"] for x in again["already_known"]] == [3, 1]
    assert [x["label"] for x in again["not_in_course_text"]] == ["Kali Linux"]


def test_occupations_come_from_the_accepted_list_and_gap_adds_numbered_skills():
    agent = Agent(
        call("find_occupations"), AIMessage("List is empty."),
        call("update_skill_list", accept=[1]), AIMessage("Kept."),
        call("find_occupations", isco_prefix="25"), AIMessage("1. software developer"),
        call("check_occupation_gap", occupation=1), AIMessage("Gap."),
        call("update_skill_list", accept=[3], add_not_in_text=["debug software"]), AIMessage("Ok."))
    searches.clear()
    _, s1, s2, s3, s4, s5 = run(agent, ["jobs?", "keep 1", "ict jobs?", "missing for 1?", "add"])
    assert "list is empty" in last_result(s1)["error"]   # and no search was made, see below

    occ = last_result(s3)
    assert searches == [(["prog"], "25")]
    assert occ["occupations"] == [{"rank": 1, "label": "software developer", "isco_group": "2512",
                                   "score": 0.5, "matched_on": ["computer programming"]}]
    assert "LATEST OCCUPATIONS (rank. name): 1. software developer" in agent.systems[-1]

    # the card shows the description and essential skills before any gap check (no LLM)
    from esco_agent.web.app import panel
    card = panel(s3)["occupations"][0]
    assert card["gap"] is None and card["description"] == "description of dev"
    assert card["essential"] == [
        {"label": "computer programming", "number": 1, "on_list": True},
        {"label": "perform software unit testing", "number": 2, "on_list": False},
        {"label": "operating systems", "number": None, "on_list": False},
        {"label": "debug software", "number": None, "on_list": False}]

    gap = last_result(s4)
    assert gap["occupation"] == "software developer" and gap["essential_skills"] == 4
    assert gap["on_the_list"] == ["1. computer programming"]
    # already suggested (2) keeps its number; newly found in the text gets the next one (3)
    assert [(x["number"], x["label"]) for x in gap["in_course_text_but_not_on_list"]] == [
        (2, "perform software unit testing"), (3, "operating systems")]
    assert gap["in_course_text_but_not_on_list"][1]["evidence"] == [
        {"section": "Contents", "text": "the Linux command line"}]
    assert gap["not_in_course_text"] == ["debug software"]
    assert s4["known"][2]["origin"] == "required by 'software developer'"
    # the page's occupation card, worked out from the list as it is now
    shown = panel(s4)["occupations"]
    assert shown[0]["gap"] == {
        "essential": 4, "on_list": 1,
        "in_text": [{"number": 2, "label": "perform software unit testing"},
                    {"number": 3, "label": "operating systems"}],
        "not_in_text": ["debug software"]}
    assert shown[0]["url"].startswith("https://esco.ec.europa.eu/en/classification/occupation?uri=")
    # after keeping 3 and adding "debug software" (s5), the card updates without a new check
    assert panel(s5)["occupations"][0]["gap"] == {
        "essential": 4, "on_list": 3,
        "in_text": [{"number": 2, "label": "perform software unit testing"}], "not_in_text": []}

    assert [(k["label"], k["status"], k["in_text"]) for k in s5["known"]][2:] == [
        ("operating systems", "accepted", True), ("debug software", "accepted", False)]
    assert [e["type"] for e in s5["events"]] == ["suggested", "accepted", "occupations", "gap",
                                                 "accepted", "accepted"]


def gap_then(*replies):
    """Conversation up to a gap check that leaves 'debug software' not in the text."""
    return Agent(call("update_skill_list", accept=[1]), AIMessage("."),
                 call("find_occupations"), AIMessage("."),
                 call("check_occupation_gap", occupation=1), AIMessage("."), *replies)


def test_show_mode_draft_is_verified_and_accepting_it_adds_the_skill():
    Judge.drafts[:] = [json.dumps({"section": "contents",
                                   "text": "Students find and fix faults in their programs with gdb."})]
    Judge.prompts.clear()
    agent = gap_then(call("suggest_text_change", skill="Debug Software", mode="show"),
                     AIMessage("Suggestion."),
                     call("decide_text_change", change=1, decision="accept"), AIMessage("Done."))
    *_, s4, s5 = run(agent, ["keep 1", "jobs?", "gap?", "it already covers debugging", "ok"])

    out = last_result(s4)
    assert out == {"change": 1, "mode": "show", "target_skill": "debug software",
                   "add_to_section": "Contents", "placed": "at the end",
                   "suggested_text": "Students find and fix faults in their programs with gdb.",
                   "check_passed": True, "status": "proposed", "check": out["check"]}
    assert "already develops" in Judge.prompts[0] and "Skill: debug software" in Judge.prompts[0]
    assert s4["sections"] == SECTIONS                       # the page itself is not changed
    assert any("page text for 'debug software'" in x and "[check passed; proposed]" in x
               for x in agent.systems)

    # the accepted text is its evidence now: not "not in text", but not on the page yet
    assert last_result(s5)["list_now"][-1] == "4. debug software (from accepted change 1, not yet on the page)"
    target = s5["known"][3]
    assert target["in_text"] and target["text_change"] == 1
    assert target["evidence"] == [{"sentence": 1, "section": "Contents (accepted change 1)",
                                   "text": "Students find and fix faults in their programs with gdb."}]
    saved = export(s5)
    assert saved["text_changes"] == [{
        "number": 1, "skill_id": "dbg", "label": "debug software", "mode": "show",
        "add_to_course": [], "section": "Contents",
        "text": "Students find and fix faults in their programs with gdb.", "verified": True,
        "reason": "", "attempts": 1, "redraft_same_text": False, "edited_by_teacher": False, "definition": "Find and fix faults.",
        "after": "", "tried_description": False, "description_reason": "",
        "status": "accepted"}]
    assert saved["skills"][-1]["label"] == "debug software" and saved["skills"][-1]["text_change"] == 1
    assert [e["type"] for e in saved["events"]][-4:] == [
        "text_change_proposed", "text_change_accepted", "accepted", "text_change_recheck"]


def test_teach_mode_proposes_what_to_add_and_the_page_text():
    Judge.drafts[:] = [json.dumps({
        "add_to_course": ["a lab on using the gdb debugger", "tracing faults in pointer code"],
        "section": "Contents", "text": "Students learn to locate and fix faults using gdb."})]
    Judge.prompts.clear()
    agent = gap_then(call("suggest_text_change", skill="debug software", mode="teach"),
                     AIMessage("Change to the course."))
    *_, s = run(agent, ["keep 1", "jobs?", "gap?", "I want it to teach debugging"])
    out = last_result(s)
    assert out["mode"] == "teach" and out["check_passed"] is True
    assert out["add_to_course"] == ["a lab on using the gdb debugger", "tracing faults in pointer code"]
    assert "START developing" in Judge.prompts[0]
    assert "course change for 'debug software'" in render_state(
        s["known"], s["occupations"], s["text_changes"])


def test_failed_draft_gets_a_reason_one_redraft_and_cannot_be_accepted_as_is():
    teach = lambda text: json.dumps({"add_to_course": ["debugging"], "section": "Contents",
                                     "text": text})
    Judge.drafts[:] = [teach("Students debug software."), teach("Students correct their code.")]
    Judge.prompts.clear()
    agent = gap_then(
        call("suggest_text_change", skill="debug software", mode="teach", section="Contents"),
        AIMessage("It failed because..."),
        call("decide_text_change", change=1, decision="accept"), AIMessage("."),
        call("decide_text_change", change=1, decision="accept",
             edited_text="Students fix faults in their programs using gdb."), AIMessage("."))
    *_, s4, s5, s6 = run(agent, ["keep 1", "jobs?", "gap?", "cover debugging", "accept it",
                                 "accept with my words"])
    out = last_result(s4)
    assert out["check_passed"] is False and out["status"] == "failed"
    assert out["reason"] == "It does not mention a debugger." and "FAILED" in out["check"]
    # the failed draft is not in the reply (the assistant explains what is missing
    # instead); it stays in the list, on request
    assert "suggested_text" not in out and "esco_definition" in out
    assert s4["text_changes"][0]["text"] == "Students correct their code."   # the redraft
    drafts = [p for p in Judge.prompts if '"section": "..."' in p]
    assert len(drafts) == 2 and "Its reason: It does not mention a debugger." in drafts[1]
    assert "Address that reason" in drafts[1]
    assert "can only be accepted in the teacher's own wording" in last_result(s5)["error"]

    c = s6["text_changes"][0]
    assert (c["status"], c["edited_by_teacher"], c["verified"]) == ("accepted", True, True)
    assert c["text"] == "Students fix faults in their programs using gdb."


def test_teacher_rewording_is_checked_again_and_rejection_leaves_the_list_alone():
    Judge.drafts[:] = [json.dumps({"section": "Contents", "text": "Students use gdb."})]
    agent = gap_then(
        call("suggest_text_change", skill="debug software", mode="show"), AIMessage("."),
        call("decide_text_change", change=1, decision="reject",
             edited_text="Students learn about tools."), AIMessage("."))
    *_, s = run(agent, ["keep 1", "jobs?", "gap?", "cover debugging", "no, and I'd say it like this"])
    c = s["text_changes"][0]
    assert (c["status"], c["text"], c["edited_by_teacher"], c["verified"]) == (
        "rejected", "Students learn about tools.", True, False)
    assert c["reason"] == "It does not mention a debugger."
    assert "debug software" not in [k["label"] for k in s["known"] if k["status"] == "accepted"]


def test_text_change_needs_a_mode_and_a_skill_missing_from_the_text():
    agent = Agent(call("suggest_text_change", skill="computer programming", mode="show"), AIMessage("."),
                  call("suggest_text_change", skill="quantum computing", mode="show"), AIMessage("."),
                  call("decide_text_change", change=1, decision="accept"), AIMessage("."))
    *_, s = run(agent, ["a", "b", "c"])
    errors = [json.loads(m.content)["error"] for m in s["messages"] if isinstance(m, ToolMessage)]
    assert "already shows" in errors[0] and "not a skill that was found missing" in errors[1]
    assert errors[2] == "there are no suggested text changes yet"
    agent = gap_then(call("suggest_text_change", skill="debug software"), AIMessage("."))
    *_, s = run(agent, ["keep 1", "jobs?", "gap?", "cover debugging"])
    assert "mode must be 'show'" in last_result(s)["error"]
    assert "without asking" in last_result(s)["error"]
    assert s["text_changes"] == []


def test_prompt_and_tool_text_agree_that_the_assistant_chooses_the_mode():
    from esco_agent.assistant import SYSTEM, TOOLS
    tool = next(t for t in TOOLS if t["function"]["name"] == "suggest_text_change")
    assert "Choose the mode yourself, do not ask" in SYSTEM
    assert "Ask the teacher" not in json.dumps(tool) and "without asking" in json.dumps(tool)
    assert "- If a tool result has a note, do what it says." in SYSTEM


def test_mistakes_are_reported_to_the_llm_and_change_nothing():
    agent = Agent(call("update_skill_list", accept=[1, 9]), AIMessage("."),
                  call("update_skill_list", accept=[1], reject=[1], reject_reason="not_in_text"),
                  AIMessage("."),
                  call("update_skill_list", accept=[1], add_not_in_text=["made up skill"]), AIMessage("."),
                  call("check_occupation_gap", occupation=1), AIMessage("."),
                  call("find_skills", subject="x"), AIMessage("."))
    states = run(agent, ["a", "b", "c", "d", "e"])
    errors = [json.loads(m.content)["error"] for m in states[-1]["messages"]
              if isinstance(m, ToolMessage)]
    assert "no skill with number [9]" in errors[0]
    assert "both accept and reject" in errors[1]
    assert "did not match" in errors[2]
    assert errors[3] == "call find_occupations first"
    assert "bad arguments for find_skills" in errors[4]
    assert all(k["status"] == "pending" for k in states[-1]["known"])
    assert len(states[-1]["events"]) == 1


def test_two_tool_calls_in_one_turn_both_apply():
    both = AIMessage("", tool_calls=[
        {"name": "update_skill_list", "args": {"accept": [1]}, "id": "a", "type": "tool_call"},
        {"name": "update_skill_list", "args": {"reject": [2], "reject_reason": "not_in_text"},
         "id": "b", "type": "tool_call"}])
    _, s = run(Agent(both, AIMessage("Done.")), ["keep 1, drop 2"])
    assert [k["status"] for k in s["known"]] == ["accepted", "rejected"]


def test_session_is_saved_with_course_list_log_and_conversation(tmp_path):
    _, s = run(Agent(call("update_skill_list", accept=[1]), AIMessage("Kept.")), ["keep 1"])
    path = session_path("courses/c-programming.json", folder=str(tmp_path / "sessions"))
    assert path.endswith("_c-programming.json")
    save_session(path, s, "deepseek-x", "courses/c-programming.json")
    saved = json.load(open(path, encoding="utf-8"))
    assert saved["model"] == "deepseek-x" and saved["course"] == SECTIONS
    assert [x["label"] for x in saved["skills"]] == ["computer programming"]
    assert saved["transcript"][-1] == {"role": "ai", "content": "Kept."}
    assert saved["events"][-1]["type"] == "accepted"


def test_render_state_empty():
    assert render_state([]) == "No skills yet."


def test_generic_skills_come_after_course_specific_ones():
    # "computer programming" marked transversal here only to test the ordering
    ESCO["prog"]["reuse"] = "transversal"
    try:
        (s,) = run(Agent(), [])
    finally:
        ESCO["prog"].pop("reuse")
    assert [k["label"] for k in s["known"]] == ["perform software unit testing",
                                                "computer programming"]
    assert s["known"][1]["reuse"] == "transversal" and s["known"][0]["reuse"] == ""
    from esco_agent.web.app import panel
    assert [k["reuse"] for k in panel(s)["skills"]] == ["", "transversal"]


def test_accepted_text_is_rechecked_for_other_skills_it_shows():
    # the accepted text mentions Linux: the fake linker then returns operating systems
    # (already on the list, so not re-judged), Kali Linux and computer programming (known)
    Judge.drafts[:] = [json.dumps({"section": "contents",
                                   "text": "Students debug their programs with gdb on Linux."})]
    Judge.COVERED = {**Judge.COVERED, "Kali Linux": [1]}
    try:
        agent = gap_then(call("suggest_text_change", skill="debug software", mode="show"),
                         AIMessage("Suggestion."),
                         call("decide_text_change", change=1, decision="accept"), AIMessage("Done."))
        *_, s5 = run(agent, ["keep 1", "jobs?", "gap?", "it already covers debugging", "ok"])
    finally:
        Judge.COVERED = {k: v for k, v in Judge.COVERED.items() if k != "Kali Linux"}
    out = last_result(s5)
    assert out["also_supported"] == [{"number": 5, "label": "Kali Linux"}]
    k = s5["known"][4]
    assert k["status"] == "pending" and k["origin"] == "accepted text change 1"
    assert k["evidence"][0]["section"] == "Contents (accepted change 1)"
    recheck = [e for e in s5["events"] if e["type"] == "text_change_recheck"][0]
    assert recheck["candidates"] == ["kali"] and recheck["added"] == ["kali"]
    assert s5["sections"] == SECTIONS                       # the course text is unchanged


def test_removing_needs_a_reason_and_not_taught_points_to_the_page():
    agent = Agent(call("update_skill_list", reject=[2]), AIMessage("Why?"),
                  call("update_skill_list", reject=[2], reject_reason="not_taught"), AIMessage("."))
    _, s1, s2 = run(agent, ["drop 2", "we don't teach that any more"])
    assert "reject needs reject_reason" in last_result(s1)["error"]
    assert s1["known"][1]["status"] == "pending"                     # nothing changed
    out = last_result(s2)
    assert out["update_page"] == [{"number": 2, "label": "perform software unit testing",
                                   "page_sentences": [s2["known"][1]["evidence"][0]["text"]]}]
    assert s2["known"][1]["reject_reason"] == "not_taught"
    assert s2["events"][-1]["reason"] == "not_taught"
    assert export(s2)["rejected"][0]["reject_reason"] == "not_taught"
    # kept again later: the reason is cleared
    _, s3 = run(Agent(call("update_skill_list", accept=[2]), AIMessage(".")), ["keep 2"])
    assert s3["known"][1].get("reject_reason") is None


def test_other_reason_needs_the_teachers_words():
    agent = Agent(call("update_skill_list", reject=[2], reject_reason="other"), AIMessage("Why?"),
                  call("update_skill_list", reject=[2], reject_reason="other",
                       reject_note="  duplicates skill 1  "), AIMessage("."))
    _, s1, s2 = run(agent, ["drop 2, other reason", "it duplicates skill 1"])
    assert "needs reject_note" in last_result(s1)["error"]
    assert s1["known"][1]["status"] == "pending"
    assert s2["known"][1]["reject_note"] == "duplicates skill 1"
    assert s2["events"][-1]["note"] == "duplicates skill 1"
    assert export(s2)["rejected"][0]["reject_note"] == "duplicates skill 1"


def test_a_description_that_cannot_pass_becomes_a_teaching_change_marked_as_such():
    """The teacher wants the skill: if describing the course can't show it, the course
    doesn't teach it yet, so the change to teach it follows in the same call (20 Nov
    genetics session). The log says the assistant switched, not the teacher."""
    Judge.drafts[:] = [json.dumps({"section": "Contents", "text": "Students debug software."}),
                       json.dumps({"section": "Contents", "text": "Students correct their code."}),
                       json.dumps({"add_to_course": ["a lab on the gdb debugger"],
                                   "section": "Contents", "text": "Students fix faults using gdb."})]
    Judge.prompts.clear()
    agent = gap_then(call("suggest_text_change", skill="debug software", mode="show"),
                     AIMessage("Since describing it wasn't enough, here is a change."))
    *_, s = run(agent, ["keep 1", "jobs?", "gap?", "add debugging"])
    out = last_result(s)
    assert out["mode"] == "teach" and out["check_passed"] is True
    assert out["add_to_course"] == ["a lab on the gdb debugger"]
    assert "could not show this skill" in out["note"] and "debugger" in out["note"]
    drafts = [p for p in Judge.prompts if '"section": "..."' in p]
    assert len(drafts) == 3 and "START developing" in drafts[2]
    assert "was not enough" in drafts[2] and "It does not mention a debugger." in drafts[2]
    c = s["text_changes"][0]
    assert (c["mode"], c["tried_description"], c["attempts"]) == ("teach", True, 3)
    assert c["description_reason"] == "It does not mention a debugger."
    assert s["events"][-1]["type"] == "text_change_proposed" and s["events"][-1]["tried_description"]


def test_new_text_is_placed_after_the_line_it_belongs_to():
    from esco_agent.assistant import insert_text, split_at
    sec = "THEME I. PCR\nTOPIC V. Ames Test\nPractical notes"
    assert insert_text(sec, "TOPIC VI. Cloning", "topic v.  ames test") == \
        "THEME I. PCR\nTOPIC V. Ames Test\nTOPIC VI. Cloning\nPractical notes"
    assert insert_text(sec, "X", "no such line").endswith("Practical notes\nX")   # else: the end
    assert split_at(sec, "") == (sec, "")

    Judge.drafts[:] = [json.dumps({"section": "Contents", "after": "- pointers and dynamic memory",
                                   "text": "- debugging with gdb"})]
    Judge.prompts.clear()
    agent = gap_then(call("suggest_text_change", skill="debug software", mode="show"), AIMessage("."))
    *_, s = run(agent, ["keep 1", "jobs?", "gap?", "it already covers debugging"])
    out = last_result(s)
    assert out["placed"] == 'after the line "- pointers and dynamic memory"'
    assert s["text_changes"][0]["after"] == "- pointers and dynamic memory"
    assert s["sections"] == SECTIONS                      # the course text itself is unchanged


def test_the_gap_check_judges_like_the_first_turn():
    """Same judge and rule as the first turn: ESCO definitions, numbered sentences, and
    "shown" only with a cited sentence; a skill without one is "not in the text"."""
    class Recording(Judge):
        prompts = []

        async def ainvoke(self, messages):
            Recording.prompts.append(messages[-1][1] if len(messages) > 1 else messages[0][1])
            if "operating systems: " in messages[0][1]:      # the gap check's call
                return AIMessage(json.dumps({"judgements": [   # "covered", but no sentence
                    {"skill": n, "verdict": "covered", "sentences": [4] if n == 1 else []}
                    for n in (1, 2)]}))
            return await super().ainvoke(messages)

    agent = Agent(call("update_skill_list", accept=[1]), AIMessage("Kept."),
                  call("find_occupations"), AIMessage("1. software developer"),
                  call("check_occupation_gap", occupation=1), AIMessage("Gap."))
    *_, s = run(agent, ["keep 1", "jobs?", "missing for 1?"], judge=Recording())
    gap_prompt = next(p for p in Recording.prompts if "operating systems: " in p)
    assert "Candidate skills" in gap_prompt and "Skills required by the occupation" not in gap_prompt
    assert "operating systems: Features of operating systems such as Linux." in gap_prompt
    assert "debug software: Find and fix faults." in gap_prompt
    gap = last_result(s)
    assert [x["label"] for x in gap["in_course_text_but_not_on_list"]] == [
        "perform software unit testing", "operating systems"]   # 2 was already suggested
    assert gap["in_course_text_but_not_on_list"][1]["evidence"] == [
        {"section": "Contents", "text": "the Linux command line"}]
    # cited no sentence, even after the validator's retry: under "the text doesn't show"
    assert gap["not_in_course_text"] == ["debug software"]


def test_an_accepted_change_is_not_on_the_page_and_the_log_marks_each_skills_source():
    Judge.drafts[:] = [json.dumps({"section": "contents",
                                   "text": "Students debug their programs with gdb on Linux."})]
    Judge.COVERED = {**Judge.COVERED, "Kali Linux": [1]}
    try:
        agent = gap_then(call("suggest_text_change", skill="debug software", mode="show"),
                         AIMessage("Suggestion."),
                         call("decide_text_change", change=1, decision="accept"), AIMessage("Done."))
        *_, s5 = run(agent, ["keep 1", "jobs?", "gap?", "it already covers debugging", "ok"])
    finally:
        Judge.COVERED = {k: v for k, v in Judge.COVERED.items() if k != "Kali Linux"}
    # (a) the result tells the model the page was not changed
    assert last_result(s5)["page"].startswith("NOT changed") and "Contents" in last_result(s5)["page"]
    assert "does not change the course unit" in agent.systems[-1]
    # (e) the log: each listed skill's source
    saved = export(s5)
    sources = {k["label"]: k["source"] for k in saved["skills"] + saved["undecided"]}
    assert sources["debug software"] == "accepted change 1"     # the change was for it
    assert sources["Kali Linux"] == "accepted change 1"         # found in the change's text
    assert sources["computer programming"] == "page text"


PT = {"prog": ("programação informática", "As técnicas de desenvolvimento de software."),
      "test": ("realizar testes unitários de software", ""),
      "dbg": ("depurar software", "Corrigir erros."), "os": ("sistemas operativos", ""),
      "dev": ("programador de software", ""), "kali": ("Kali Linux", "")}


def test_a_portuguese_session_gives_the_assistant_every_esco_name_in_portuguese(monkeypatch):
    from esco_agent import names
    monkeypatch.setattr(names, "pt_names", lambda: PT)
    agent = gap_then(call("suggest_text_change", skill="depurar software", mode="show"), AIMessage("."))
    Judge.drafts[:] = [json.dumps({"section": "contents", "text": "Students debug with gdb."})]
    s0, s1, s2, s3, s4 = run(agent, ["manter 1", "ocupações?", "o que falta?", "já ensina"],
                             language="pt")
    # the first answer, the state the model reads and every tool result: Portuguese names
    first = s0["messages"][-1].content
    assert "competências ESCO" in first and "computer programming" not in first
    assert "1. programação informática [knowledge] - definition: As técnicas" in agent.systems[1]
    assert "computer programming" not in agent.systems[1]
    assert "1. programação informática" in last_result(s1)["list_now"][0]
    occ = last_result(s2)["occupations"][0]
    assert occ["label"] == "programador de software" and occ["matched_on"] == ["programação informática"]
    gap = last_result(s3)
    assert gap["occupation"] == "programador de software"
    assert "depurar software" in gap["not_in_course_text"]
    # a Portuguese name the model passes back is matched; search, judge and log stay English
    assert last_result(s4)["target_skill"] == "depurar software"
    assert s4["text_changes"][0]["label"] == "debug software" and s4["known"][0]["label"] == "computer programming"
    assert "Skill: debug software" in Judge.prompts[-1]
    assert "use them exactly as given" in agent.systems[-1] and "European Portuguese" in agent.systems[-1]


def test_find_skills_shows_the_topic_in_the_session_language_and_searches_in_english(monkeypatch):
    from esco_agent import names
    monkeypatch.setattr(names, "pt_names", lambda: PT)
    agent = Agent(call("find_skills", topic="operating systems", shown_as="sistemas operativos"),
                  AIMessage("."))
    _, s1 = run(agent, ["há algo sobre sistemas operativos?"], language="pt")
    out = last_result(s1)
    assert out["topic"] == "sistemas operativos" and out["searched_with"] == "operating systems"
    assert s1["events"][-1]["topic"] == "operating systems"          # the log keeps English


def _contents(path):
    from pathlib import Path
    f = Path(__file__).parent / "fixtures" / path        # trimmed from the session files of 27 Nov and 1 Dec
    return json.loads(f.read_text(encoding="utf-8"))["agent"]["course"]["Contents"]


def test_draft_prompts_give_no_numbering_pattern_to_copy():
    from esco_agent.assistant import SHOW_PROMPT, TEACH_PROMPT
    for prompt in (SHOW_PROMPT, TEACH_PROMPT):
        assert "THEME" not in prompt and "TOPIC" not in prompt
        assert "never add numbering, labels or headings it does not have" in prompt


def test_a_draft_keeps_numbering_only_where_its_section_uses_it():
    from esco_agent.assistant import without_invented_numbering
    compilers = _contents("compiladores_session.json")      # plain topic lines, no numbering
    genetics = _contents("genetics_session.json")           # "THEME I. ...", "TOPIC V. ..."
    # the Compiladores session's change 2 (1 Dec 2026): an invented "THEME IV."
    assert without_invented_numbering("THEME IV. From specifications to implementations: steps", compilers) == \
        "From specifications to implementations: steps"
    assert without_invented_numbering("TOPIC VI. Cloning", compilers) == "Cloning"
    assert without_invented_numbering("3. Cloning", compilers) == "Cloning"
    # the genetics page numbers its themes: the next one keeps its number
    assert without_invented_numbering("THEME VII. Stem cells and pluripotency", genetics) == \
        "THEME VII. Stem cells and pluripotency"
    assert without_invented_numbering("TOPIC VI. Cloning", genetics) == "TOPIC VI. Cloning"
    assert without_invented_numbering("CHAPTER 2. Cloning", genetics) == "Cloning"   # not its label
    assert without_invented_numbering("Code generation from specifications", compilers) == \
        "Code generation from specifications"


def test_an_invented_number_is_removed_from_a_proposed_change():
    Judge.drafts[:] = [json.dumps({"section": "contents", "add_to_course": ["Debugging labs with gdb."],
                                   "text": "THEME IV. Debugging: students find and fix faults with gdb."})]
    agent = gap_then(call("suggest_text_change", skill="debug software", mode="teach"), AIMessage("."))
    *_, s4 = run(agent, ["keep 1", "jobs?", "gap?", "teach it"])
    assert s4["text_changes"][0]["text"] == "Debugging: students find and fix faults with gdb."


def test_rejecting_an_accepted_change_takes_back_its_evidence():
    Judge.drafts[:] = [json.dumps({"section": "contents", "text": "Students find and fix faults with gdb."})]
    agent = gap_then(call("suggest_text_change", skill="debug software", mode="show"), AIMessage("."),
                     call("decide_text_change", change=1, decision="accept"), AIMessage("."),
                     call("decide_text_change", change=1, decision="reject"), AIMessage("."))
    *_, s5, s6 = run(agent, ["keep 1", "jobs?", "gap?", "covers it", "ok", "no, drop it"])
    target = s5["known"][3]
    assert target["in_text"] and target["evidence"][0]["section"] == "Contents (accepted change 1)"
    after = s6["known"][3]
    assert after["text_change"] is None and not after["in_text"] and after["evidence"] == []


def test_first_turn_skills_keep_every_phrase_that_found_them():
    s0, = run(Agent(), [])
    assert all(k["found_by"] and "whole text" not in k["found_by"] for k in s0["known"]
               if k["origin"] != "the whole course text")


def judged_with(monkeypatch) -> list:
    """(the function that called the judge, the course name it gave) for every judge call."""
    import sys

    from esco_agent import assistant
    calls, real = [], assistant.suggest_skills

    async def spy(*a, **kw):
        calls.append((sys._getframe(1).f_code.co_name, kw.get("course_name")))
        return await real(*a, **kw)
    monkeypatch.setattr(assistant, "suggest_skills", spy)
    return calls


def test_the_judge_gets_the_course_name_in_all_four_places(monkeypatch):
    calls = judged_with(monkeypatch)
    Judge.drafts[:] = [json.dumps({"section": "contents",
                                   "text": "Students debug their programs with gdb on Linux."})]
    Judge.COVERED = {**Judge.COVERED, "Kali Linux": [1]}
    try:
        agent = gap_then(call("suggest_text_change", skill="debug software", mode="show"), AIMessage("."),
                         call("decide_text_change", change=1, decision="accept"), AIMessage("."),
                         call("find_skills", topic="operating systems"), AIMessage("."))
        run(agent, ["keep 1", "jobs?", "gap?", "it covers debugging", "ok", "anything on OS?"],
            course_name="Programação em C")
    finally:
        Judge.COVERED = {k: v for k, v in Judge.COVERED.items() if k != "Kali Linux"}
    where = {f for f, _ in calls}
    # first turn, gap check, the text change's check, the re-check after accepting, search
    assert {"first_turn", "check_occupation_gap", "_verify", "_also_supported", "find_skills"} <= where
    assert all(name == "Programação em C" for _, name in calls), calls


def test_the_judges_prompt_carries_the_course_name(monkeypatch):
    prompts = []

    class Recording(Judge):
        async def ainvoke(self, messages):
            if "For EVERY" in messages[0][1]:
                prompts.append(messages[0][1])
            return await super().ainvoke(messages)
    run(Agent(), [], judge=Recording(), course_name="Programação em C")
    assert prompts and all("\nCourse: Programação em C\n" in p for p in prompts)


def test_a_redraft_with_the_same_page_text_is_not_checked_again():
    """3 Dec audit, finding 8 (maths): the redraft changed only the items to add."""
    teach = lambda items: json.dumps({"add_to_course": items, "section": "Contents",
                                      "text": "Students debug software."})
    Judge.drafts[:] = [teach(["debugging"]), teach(["debugging", "breakpoints"])]
    Judge.prompts.clear()
    agent = gap_then(
        call("suggest_text_change", skill="debug software", mode="teach", section="Contents"),
        AIMessage("."))
    *_, s4 = run(agent, ["keep 1", "jobs?", "gap?", "cover debugging"])
    out = last_result(s4)
    assert out["check_passed"] is False and "not checked again" in out["redraft"]
    assert out["reason"] == "It does not mention a debugger."               # the first check's
    assert out["add_to_course"] == ["debugging", "breakpoints"]             # the redraft's items
    c = s4["text_changes"][0]
    assert (c["attempts"], c["redraft_same_text"], c["status"]) == (2, True, "failed")
    assert len([p for p in Judge.prompts if '{"reason"' in p]) == 1         # one "why not shown"
    assert s4["events"][-1]["redraft_same_text"] is True



def test_why_number_n_has_the_full_definition_in_the_session_language_and_no_search_phrase(monkeypatch):
    """3 Dec audit: 6 of 13 "why" answers cut the definition with "…" (the state gave 160
    characters) and 6 of 7 Portuguese ones named the linker's English search phrase."""
    from esco_agent import names
    from esco_agent.assistant import SYSTEM, render_state
    long_pt = "Combinar caracteres de um alfabeto específico " + "segundo regras bem definidas " * 8 + "."
    monkeypatch.setattr(names, "pt_names", lambda: {"re": ("utilizar expressões regulares", long_pt)})
    known = [{"id": "re", "label": "utilise regular expressions", "type": "skill", "status": "accepted",
              "description": "Combine characters.", "in_text": True, "origin": "search 'work with regular languages'",
              "evidence": [{"section": "Contents", "text": "Regular expressions"}]},
             {"id": "x", "label": "compilers", "type": "knowledge", "status": "accepted", "description": "d",
              "in_text": True, "origin": "the whole course text", "evidence": []}]
    state = render_state(known, language="pt")
    assert len(long_pt) > 200 and f"definition: {long_pt} - evidence" in state
    assert "work with regular languages" not in state
    assert "found by: a search on one of the course's topics" in state and "found by: the whole course text" in state
    assert "full ESCO definition" in SYSTEM and "Never quote a search phrase" in SYSTEM


def test_occupations_need_two_matched_skills_from_three_and_a_short_list_gets_a_note():
    """3 Dec audit, finding 10. The fake's occupations each match at most one skill, so
    with 3 skills none qualifies and the ranking falls back to one shared skill."""
    agent = Agent(call("update_skill_list", accept=[1]), AIMessage("."),
                  call("find_occupations"), AIMessage("."))
    min_seen.clear()
    *_, s = run(agent, ["keep 1", "jobs?"])
    out = last_result(s)
    assert min_seen == [1] and "only 1 skill" in out["note"] and "far-fetched" in out["note"]
    assert s["events"][-1]["min_matched"] == 1 and s["events"][-1]["fell_back_to_one"] is False

    agent = Agent(call("update_skill_list", accept=[1, 2]), AIMessage("."),
                  call("find_skills", topic="Linux"), AIMessage("."),
                  call("update_skill_list", accept=[3]), AIMessage("."),
                  call("find_occupations"), AIMessage("."))
    min_seen.clear()
    *_, s = run(agent, ["keep 1 and 2", "anything on Linux?", "keep 3", "jobs?"])
    assert sum(k["status"] == "accepted" for k in s["known"]) == 3
    assert min_seen == [2, 1]                          # none matched 2: the ranking on one
    assert s["events"][-1]["fell_back_to_one"] is True and s["events"][-1]["min_matched"] == 1
    assert [o["label"] for o in last_result(s)["occupations"]][0] == "software developer"


def test_first_turn_numbers_follow_the_page_within_each_group(monkeypatch):
    """Course-specific skills first, then transversal; within each, by the first evidence
    sentence in the page. Each skill's shown position is logged in the export."""
    monkeypatch.setattr(Judge, "COVERED", {"computer programming": [3],
                                           "perform software unit testing": [2]})
    (s,) = run(Agent(), [])
    assert [k["label"] for k in s["known"]] == ["perform software unit testing",
                                                "computer programming"]   # sentence 2 before 3
    assert [(k["shown_position"], k["first_sentence"]) for k in s["known"]] == [(1, 2), (2, 3)]
    out = export({**s, "known": [{**k, "status": "pending"} for k in s["known"]]})
    assert [(x["number"], x["shown_position"]) for x in out["undecided"]] == [(1, 1), (2, 2)]
    assert s["events"][0]["order"] == "course-specific then transversal, each in page order"

    ESCO["test"]["reuse"] = "transversal"            # earlier in the page, but transversal
    try:
        (s,) = run(Agent(), [])
    finally:
        ESCO["test"].pop("reuse")
    assert [k["label"] for k in s["known"]] == ["computer programming",
                                                "perform software unit testing"]


def test_esco_tags_and_entities_are_plain_text_where_shown(monkeypatch):
    """Portuguese ESCO italicises foreign words (<i>software</i>); 3 English definitions have &amp;. Shown as plain
    text; nothing else is unescaped into markup (the pages escape what they show)."""
    from esco_agent import names
    monkeypatch.setattr(names, "pt_names", lambda: {"n": ("<i>software</i> de gestão imobiliária",
                                                          "dispositivos, <i>software</i>, equipamento.\n  ")})
    assert names.name("n", "x", "pt") == "software de gestão imobiliária"
    assert names.described("n", "x", "pt") == "dispositivos, software, equipamento."
    assert names.described("e", "include providing B &amp; B service", "en") == "include providing B & B service"
    assert names.described("e", "a < b and 2<3 &lt;script&gt;", "en") == "a < b and 2<3 <script>"
