"""eval/study_analysis.py on sessions of the review design, saved by the app's own code (fake models), with the
numbers worked out by hand."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage
from test_assistant import call
from test_review import BigJudge, Nothing, answer, begin, client, on, saved  # noqa: F401  (on: a fixture)

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "eval"))

import study_analysis as sa  # noqa: E402


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(sa, "B", 50)


def run(tmp_path, name, answers, person="p1", replies=(), after=lambda c, sid: None, finish=True, judge=None, seconds=8, **over):
    """One session through the server; answers: one per card, in order ("yes_shown"...)."""
    c, sessions = client(tmp_path / name, judge, None, *replies)
    sid, r = begin(c)
    for n, a in enumerate(answers, 1):
        answer(c, sid, n, a, seconds=seconds)
    if answers and len(answers) == len(r["review"]):
        c.post("/api/review/done", json={"session": sid})
        after(c, sid)
        if finish:
            c.post("/api/finish", json={"session": sid})
    d = saved(sessions, sid)
    return {**d, "_file": name, "participant": person, "login": "pof", "app_version": {"commit": "r1"}, **over}


def select(ds, **kw):
    return sa.select_review(ds, None, None, ("r1",), kw.get("team", set()), kw.get("invited", set()))


def test_the_shares_weigh_the_drawn_cards(tmp_path, on):  # noqa: F811
    """20 suggestions: 12 cards of weight 1, and 4 drawn of the 8 in ranks 13-20, weight 2 each."""
    d = run(tmp_path, "a", ["no"] * 16)
    drawn = [c["id"] for c in sa.cards(d) if c["rank"] > 12]
    assert len(drawn) == 4 and sum(c["w"] for c in sa.cards(d)) == pytest.approx(20)
    for i, a in d["review"]["answers"].items():                # yes to the first 12 and to one drawn card
        a["answer"] = "no" if i in drawn[1:] else "yes_shown"
    got = sa.review_shares([d])["PRIMARY yes_shown"]
    assert got["whole list, weighted (secondary)"]["share"] == round((12 + 2) / 20, 3)
    assert got["first 12"]["share"] == 1 and got["all cards, unweighted"]["share"] == round(13 / 16, 3)
    assert sa.review_shares([d])["PRIMARY median per session"]["median"] == 1             # of the first 12 too
    pos = sa.review_position([d])
    assert pos["yes_shown by rank"]["9-12"]["of"] == 4 and pos["yes_shown by rank"]["13-20"]["share"] == 0.25
    assert pos["raise N"]["ranks 9-12 minus 13-20"] == 0.75 and pos["raise N"]["within the limit"] is False
    assert pos["raise N"]["N would become"] == 20 and pos["yes_shown by rank"]["21+"]["of"] == 0
    assert sum(x["of"] for x in pos["yes_shown by place"].values()) == 16

    # a card from rank 21 on counts in the whole list, not in the comparison that could raise N
    far = next(s for k in ("skills", "rejected", "undecided") for s in d["agent"][k] if sa.uid(s) == drawn[0])
    far["cap"].update(rank=25, p=1 / 11)
    pos = sa.review_position([d])
    assert pos["yes_shown by rank"]["21+"] == {"n": 11, "of": 11, "share": 1, "ci95": None}
    assert pos["raise N"]["ranks 9-12 minus 13-20"] == 1


def test_not_sure_stays_in_the_denominator(tmp_path, on):  # noqa: F811
    d = run(tmp_path, "a", ["yes_shown"] * 5 + ["yes_not_shown"] * 2 + ["partly"] * 2 + ["no"] * 3 + ["not_sure"] * 4)
    s = sa.review_shares([d])
    assert s["PRIMARY yes_shown"]["all cards, unweighted"] == {"n": 5, "of": 16, "share": 0.312, "ci95": None}
    assert s["all yes"]["all cards, unweighted"]["n"] == 7
    assert sum(x["whole list, weighted (secondary)"]["share"] for x in s["each answer"].values()) == pytest.approx(1, abs=0.003)


def test_which_sessions_count(tmp_path, on):  # noqa: F811
    yes = ["yes_shown"] * 16
    unfinished = run(tmp_path, "unfinished", yes, "p2", finish=False)
    half = run(tmp_path, "half", yes[:6], "p3", started="2026-12-01")
    nothing = run(tmp_path, "nothing", [], "p4", judge=Nothing())
    failed = {**half, "_file": "failed", "review": None, "first_turn": [{"event": "gave up"}, {"event": "retry"}]}
    no_page = {**failed, "_file": "no page", "first_turn": []}
    ds = [run(tmp_path, "a", yes, started="2026-12-02T10"), run(tmp_path, "again", yes, started="2026-12-03T10"),
          {**half, "_file": "before", "participant": "p1", "started": "2026-12-01T10"},
          unfinished, half, nothing, failed, no_page,
          {**unfinished, "_file": "typed", "login": "typed"}, {**unfinished, "_file": "team", "participant": "t"},
          {**unfinished, "_file": "stranger", "participant": "x"}, {**unfinished, "_file": "old", "design": None}]
    left, flow = select(ds, team={"t"}, invited={"p1", "p2", "p3", "p4"})
    assert [d["_file"] for d in left] == ["a", "unfinished"]           # the half review does not use up p1's turn
    assert flow["3a typed login or team"] == ["typed", "team"] and flow["3b not invited"] == ["stranger"]
    assert flow["4 nothing suggested (sentences in the page)"] == {"nothing": 21}
    assert flow["4 the first turn failed"] == ["failed"] and flow["4 no page given"] == ["no page"]
    assert flow["5 review not completed (answered, of)"] == {"half": [6, 16], "before": [6, 16]}
    assert flow["6 repeat"] == ["again"] and flow["2 not the review design"] == ["old"]
    assert flow["included, review completed but not finished"] == ["unfinished"]


def chatty(tmp_path):
    """Cards 1-3 on the list; then the teacher asks for 4, the assistant also removes 1 unasked; buttons take 2 off and
    add one from "More suggestions"; 3 is taken off and put back at the end."""
    def after(c, sid):
        c.post("/api/message", json={"session": sid, "text": "please add number 4"})
        for number, action, src in ((2, "reject", "button"), (17, "accept", "button"), (3, "reject", "finish"), (3, "accept", "finish")):
            r = c.post("/api/skill", json={"session": sid, "number": number, "action": action, "source": src,
                                           **({"reason": "not_taught"} if action == "reject" else {})})
            assert r.status_code == 200, r.text
    return run(tmp_path, "chatty", ["yes_shown"] * 3 + ["partly"] * 13, after=after, replies=[
        call("update_skill_list", accept=[4], reject=[1], reject_reason="not_taught"), AIMessage("Done.")])


def test_the_conversation_is_measured_apart_and_unasked_decisions_are_left_out(tmp_path, on):  # noqa: F811
    d = chatty(tmp_path)
    got = sa.conversation([d], None)
    assert got["by phase"]["chat"] == {"added": 1, "put back": 1, "removed": 2}
    assert got["by phase"]["finish"] == {"removed": 1, "put back": 1}
    assert got["per_session"]["chatty"] == {"after the review": 3, "final": 3, "added": 2, "removed": 2}
    assert got["added from More suggestions"] == 1 and got["decisions by the assistant"] == 2
    assert got["sessions that used the conversation"]["share"] == 1
    assert len(d["agent"]["skills"]) == 3                                      # the same list as the app's
    assert sa.removals_after_review([d]) == {"not_taught": 2}                  # not the review's 13

    codes = tmp_path / "codes"
    sa.analyse_review([d], codes)                                              # writes the sheets
    with open(codes / "chat_decisions.csv", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    fourth = next(s["label"] for s in d["agent"]["skills"] if s["number"] == 4)       # which one depends on the draw
    assert [(r[2], r[3], r[4]) for r in rows[1:]] == [("please add number 4", "accepted", fourth),
                                                      ("please add number 4", "rejected", "topic 1")]
    rows[1][-1], rows[2][-1] = "yes", "no"
    with open(codes / "chat_decisions.csv", "w", encoding="utf-8-sig", newline="") as fh:
        csv.writer(fh).writerows(rows)
    got = sa.analyse_review([d], codes)["A5 conversation"]
    assert got["per_session"]["chatty"] == {"after the review": 3, "final": 4, "added": 2, "removed": 1}
    assert got["of which the teacher did not ask (left out)"] == 1 and got["not coded yet (counted)"] == 0


def test_the_sensitivity_analyses_leave_out_the_right_sessions(tmp_path, on):  # noqa: F811
    mixed = ["yes_shown"] * 8 + ["no"] * 8
    unsure = run(tmp_path, "unsure", ["not_sure"] * 5 + ["no"] * 11, "p2")        # 31%
    just = run(tmp_path, "just under", ["not_sure"] * 4 + ["no"] * 12, "p3")      # 25%
    fast = run(tmp_path, "fast", mixed, "p4", seconds=2)
    same = run(tmp_path, "same", ["yes_shown"] * 16, "p5")
    degraded = run(tmp_path, "degraded", mixed, "p6", linker={"degraded": True})
    v3 = run(tmp_path, "v3", mixed, "p7")
    sa.suggested_event(v3)["review"]["v3"] = "partly failed"
    ds = [run(tmp_path, "good", mixed), unsure, just, fast, same, degraded, v3]
    out = sa.analyse_review(ds, None)
    assert out["2.10 degraded and failed"]["v3"] == {"ok": 6, "partly failed": 1}
    assert {k: v["left out"] for k, v in out["A7 sensitivity, without"].items()} == {
        "degraded sessions or v3 failed": ["degraded", "v3"],
        "teachers not sure on more than 30%": ["unsure"], "fast or identical answers": ["fast", "same"]}
    assert out["A5 answer times"]["by answer"]["no"]["median"] == 8
    assert out["A5 answers"]["PRIMARY yes_shown"]["first 12"]["ci95"] is None         # 7 participants (B2)
    lo, hi = sa.review_shares(ds)["PRIMARY yes_shown"]["first 12"]["ci95"]
    assert lo <= out["A5 answers"]["PRIMARY yes_shown"]["first 12"]["share"] <= hi


def test_the_command_line_picks_the_design_from_the_files(tmp_path, on):  # noqa: F811
    folder = tmp_path / "sessions"
    folder.mkdir()
    (folder / "s.json").write_text(json.dumps(run(tmp_path, "s.json", ["yes_shown"] * 8 + ["no"] * 8)), encoding="utf-8")
    analysis = lambda *more: subprocess.run([sys.executable, "eval/study_analysis.py", str(folder), "--release", "r1",  # noqa: E731
                                             *more], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    out = analysis("--codes", str(tmp_path / "c"))
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got["reviews completed"] == 1 and "3b not applied" in out.stderr
    assert (tmp_path / "c" / "grounding_flags.csv").exists()

    (tmp_path / "in.txt").write_text("p1\np2\n")
    (tmp_path / "others.txt").write_text("p2\n")
    kept = lambda *more: json.loads(analysis(*more).stdout)["reviews completed"]  # noqa: E731
    assert kept("--invited", str(tmp_path / "in.txt")) == 1 and kept("--invited", str(tmp_path / "others.txt")) == 0
    assert kept("--invited", str(tmp_path / "in.txt"), "--pilot", str(tmp_path / "in.txt")) == 0


def test_invite_codes_are_the_apps_codes_and_no_email_is_shown(tmp_path):
    from esco_agent.web.app import hash_email
    script = (ROOT / "eval" / "invite_codes.py").read_text(encoding="utf-8")

    def add(emails, *more):                      # as on the VM: the script is passed with -c, the emails on stdin
        out = subprocess.run([sys.executable, "-c", script, "--results", str(tmp_path), *more], input=emails,
                             cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        assert "@" not in out.stdout + out.stderr and "ana.silva" not in out.stdout + out.stderr
        return out
    refused = add("ana.silva@example.test\n")
    assert refused.returncode and list(tmp_path.iterdir()) == []           # no salt: none is made
    (tmp_path / ".salt").write_text("made-up salt")
    assert add(" Ana.Silva@Example.test \n\nrui@example.test\nrui@example.test\n").stdout == "2 added\n"
    assert add("rui@example.test\neva@example.test").stdout == "1 added\n"
    code = lambda e: hash_email(e, b"made-up salt")  # noqa: E731
    invited = tmp_path / "invited_codes.txt"
    assert sorted(invited.read_text().split()) == sorted(map(code, ["ana.silva@example.test", "rui@example.test", "eva@example.test"]))
    bad = add("luis@example.test\nana.silva@example.test, rui@example.test\n")
    assert bad.returncode and "[2]" in bad.stderr and len(invited.read_text().split()) == 3
    assert add("luis@example.test\n", "--pilot").stdout == "1 added\n"
    assert (tmp_path / "pilot_codes.txt").read_text() == code("luis@example.test") + "\n"
    assert invited.stat().st_mode & 0o077 == 0
    assert subprocess.run(["git", "check-ignore", "-q", "results/invited_codes.txt"], cwd=ROOT).returncode == 0
    assert subprocess.run(["git", "check-ignore", "-q", "results/pilot_codes.txt"], cwd=ROOT).returncode == 0


def test_no_session_at_all_is_not_a_crash(on):  # noqa: F811
    assert sa.analyse_review([], None)["A5 answers"]["PRIMARY yes_shown"]["first 12"]["share"] is None


def test_not_sure_skills_added_at_finish_are_counted_apart(tmp_path, on):  # noqa: F811
    d = run(tmp_path, "a", ["not_sure"] * 2 + ["yes_shown"] * 14, finish=False, after=lambda c, sid: (
        c.post("/api/skill", json={"session": sid, "number": 15, "action": "accept", "source": "finish"}),
        c.post("/api/finish", json={"session": sid, "not_sure": [15, 16]})))         # after the 14 on the list
    out = sa.analyse_review([d], None)
    assert out["A5 not sure, offered again at Finish"] == {"offered": 2, "added": 1}
    assert out["A5 answers"]["each answer"]["not_sure"]["all cards, unweighted"]["n"] == 2      # the answers stay
    assert out["A5 conversation"]["per_session"]["a"] == {"after the review": 14, "final": 15, "added": 1, "removed": 0}


def test_time_per_phase_and_who_skipped_the_conversation(tmp_path, on):  # noqa: F811
    times = {"start": 180, "page": 60, "review": 600, "chat": 300, "questions": 120}
    sent = {"statements": {}, "open": {}}
    a = {**chatty(tmp_path), "_file": "a", "participant": "p1", "phase_seconds": times, "answers": sent}
    b = run(tmp_path, "b", ["no"] * 16, "p2", phase_seconds={**times, "review": 840, "chat": 60}) | {"answers": sent}
    c = run(tmp_path, "c", ["no"] * 16, "p3", after=lambda c, sid: c.post(
        "/api/skill", json={"session": sid, "number": 17, "action": "accept", "source": "button"}))
    got = sa.phase_times([a, b, c])
    assert {k: v["median"] for k, v in got["minutes"].items()} == {"start": 3, "page": 1, "review": 12, "chat": 3, "questions": 2}
    assert got["whole session"]["median"] == 21 and got["reviews over 12 minutes"] == 1 and got["no time saved"] == ["c"]
    assert (got["teachers who finished"], got["teachers who skipped the conversation (wrote nothing)"]) == (3, 2)
    assert got["of which still changed the list with the buttons"] == 1


def test_pilot_sessions_never_count(tmp_path, on):  # noqa: F811
    d = run(tmp_path, "pilot", ["no"] * 16, "antonio")
    left, flow = sa.select_review([d], None, None, ("r1",), set(), {"antonio"}, {"antonio"})     # even if also invited
    assert left == [] and flow["3a pilot"] == ["pilot"]


def test_clicks_on_the_teachers_own_list_are_counted_apart():
    T = lambda s: f"2026-12-15T10:00:{s:02d}+00:00"  # noqa: E731
    clicked = {"_file": "a", "ui": [{"kind": "ask_expected", "number": 2}, {"kind": "ask_expected", "number": 2},
                                    {"kind": "skill", "number": 1}],
               "chat": [{"role": "user", "t": T(1), "from_button": "ask_expected"}, {"role": "assistant", "t": T(2)},
                        {"role": "user", "t": T(3)}],
               "agent": {"skills": [{"uri": "e/s1"}, {"uri": "e/s3"}],
                         "events": [{"type": "accepted", "skill": "s1", "phase": "chat", "t": T(4)},   # "yes" after the reply
                                    {"type": "accepted", "skill": "s2", "phase": "chat", "t": T(4)},   # then removed
                                    {"type": "rejected", "skill": "s2", "phase": "chat", "t": T(5)},
                                    {"type": "accepted", "skill": "s3", "phase": "review", "t": T(0)}]}}
    typed = {"_file": "b", "chat": [{"role": "user", "t": T(1), "from_button": "ask_expected"}] + [{"role": "user", "t": T(i)} for i in (2, 3)],
             "agent": {"skills": [{"uri": "e/s1"}], "events": [{"type": "accepted", "skill": "s1", "phase": "chat", "t": T(4)}]}}
    assert sa.own_list([clicked, typed]) == {"clicks": 2, "sessions with a click": 1, "items asked (distinct)": 1,
                                             "final-list skills added just after a click": 1}


def test_fewer_than_17_cards_all_certain(tmp_path, on):  # noqa: F811
    """Pilot of 12 Dec: 16 suggestions give 16 cards (12 + all 4 of ranks 13-16, none from 21 on), every p = 1."""
    judge = BigJudge()
    judge.n = 16
    d = run(tmp_path, "a", ["yes_shown"] * 8 + ["no"] * 8, judge=judge)
    assert sa.suggested_event(d)["review"]["drawn"] == {"13-20": 4, "21+": 0}           # logged with the first turn
    cs = sa.cards(d)
    assert len(cs) == 16 and {c["w"] for c in cs} == {1}
    got = sa.review_shares([d])["PRIMARY yes_shown"]
    assert got["whole list, weighted (secondary)"]["share"] == got["all cards, unweighted"]["share"] == 0.5
    pos = sa.review_position([d])
    assert pos["yes_shown by rank"]["21+"]["of"] == 0 and pos["yes_shown by rank"]["13-20"]["of"] == 4


def test_first_turn_rejections_found_again_in_the_chat_are_counted(tmp_path, on):  # noqa: F811
    """Pilot of 12 Dec: the search's judge accepted skills the first turn's judge had rejected. Descriptive count."""
    from test_review import N
    judge = BigJudge()
    judge.n = N - 2

    def chat(c, sid):
        judge.n = N                                         # the search's judge now accepts topics N-1 and N
        c.post("/api/message", json={"session": sid, "text": "Anything on topics?"})
        c.post("/api/skill", json={"session": sid, "number": N - 1, "action": "accept"})
    d = run(tmp_path, "a", ["no"] * 16, judge=judge, after=chat,
            replies=(call("find_skills", topic="topics", shown_as="topics"), AIMessage("Found.")))
    got = sa.refound_in_chat([d])
    assert got == {"per_session": {"a": {"found again": 2, "kept": 1}}, "found again": 2, "kept": 1}
    assert sa.refound_in_chat([run(tmp_path, "b", ["no"] * 16)])["found again"] == 0


def by_rank(d, name, person, top, drawn=()):
    """A copy of d: its first-12 cards (by rank) answered `top` in order, then its drawn cards `drawn`."""
    e = json.loads(json.dumps(d)) | {"_file": name, "participant": person}
    cs = sorted(sa.cards(e), key=lambda c: c["rank"])
    for c, a in zip(cs, [*top, *drawn]):
        e["review"]["answers"][c["id"]]["answer"] = a
    return e


def test_the_decision_rule_and_the_prediction(tmp_path, on):  # noqa: F811
    """13 Dec 2026, B1-B2: supported, undermined or inconclusive; no decision below 8 participants."""
    d = run(tmp_path, "a", ["no"] * 16)
    many = lambda ks: [by_rank(d, f"s{i}", f"p{i}", ["yes_shown"] * k + ["no"] * (12 - k)) for i, k in enumerate(ks)]  # noqa: E731
    assert sa.decision(many([7] * 8)) == {"participants": 8, "pooled": 0.583, "ci95": [0.583, 0.583], "verdict": "supported",
                                          "prediction": [0.5, 0.56], "interval contains the prediction": False}
    assert sa.decision(many([3] * 8))["verdict"] == "undermined"                       # 0.25, upper bound under 0.40
    wide = sa.decision(many([12, 0] * 4))                                              # 0.5, lower bound under 0.40
    assert wide["verdict"] == "inconclusive" and wide["interval contains the prediction"] is True
    assert sa.decision(many([7] * 7))["verdict"].startswith("feasibility study")

    few, enough = sa.analyse_review(many([7] * 7), None), sa.analyse_review(many([12, 0] * 4), None)
    assert few["feasibility study (fewer than 8 participants)"] is True and enough["feasibility study (fewer than 8 participants)"] is False
    assert few["A5 answers"]["PRIMARY yes_shown"]["first 12"]["ci95"] is None and few["A5 position and rank"]["raise N"]["ci95"] is None
    assert enough["A5 answers"]["PRIMARY yes_shown"]["first 12"]["ci95"] is not None


def test_session_means_and_the_t_interval_on_participant_means(tmp_path, on):  # noqa: F811
    d = run(tmp_path, "a", ["no"] * 16)
    ds = [by_rank(d, "a", "p1", ["yes_shown"] * 12), by_rank(d, "b", "p1", ["no"] * 12),          # p1: 12 of 24
          by_rank(d, "c", "p2", ["yes_shown"] * 9 + ["no"] * 3)]                                 # p2: 9 of 12
    assert sorted(sa.participant_shares(ds)) == [0.5, 0.75]
    s = sa.review_shares(ds)
    assert s["PRIMARY mean of session shares"] == round((1 + 0 + 0.75) / 3, 3)
    assert s["PRIMARY t interval on participant means"] == {"n": 2, "mean": 0.625, "ci95": [-0.963, 2.213]}  # ± 12.706 × 0.125
    assert sa.t_interval([0.5]) is None


def test_the_named_secondaries_and_the_weights_without_rank_21(tmp_path, on):  # noqa: F811
    d = by_rank(run(tmp_path, "a", ["no"] * 16), "a", "p1", ["yes_shown"] * 6 + ["yes_not_shown"] * 2 + ["no"] * 4,
                ["yes_not_shown"] * 3 + ["yes_shown"])
    far = max(sa.cards(d), key=lambda c: c["rank"])["id"]
    next(s for k in ("skills", "rejected", "undecided") for s in d["agent"][k] if sa.uid(s) == far)["cap"].update(rank=25, p=1 / 11)
    s = sa.review_shares([d])
    assert s["B4 yes_shown among all yes (all cards, unweighted; descriptive)"]["share"] == round(7 / 12, 3)
    assert s["B4 no among the first 12 (descriptive)"]["share"] == round(4 / 12, 3)
    got = s["PRIMARY yes_shown"]
    assert got["whole list, weighted (secondary)"]["share"] == round(17 / 29, 3)     # 6 + 11, of 12 + 3 × 2 + 11
    assert got["whole list, weighted, without ranks 21+"]["share"] == round(6 / 18, 3)


def test_coverage_by_the_list_after_the_review_is_coded_blind(tmp_path, on):  # noqa: F811
    """B3: every completed review (finished or not) gives one row per expected line, without its session or answers;
    a key file joins them back."""
    a = run(tmp_path, "session-a", ["yes_shown"] * 16, finish=False) | {"expected_skills_list": ["C", "debugging"]}
    b = run(tmp_path, "session-b", ["no"] * 16, "p2") | {"expected_skills_list": ["git"]}
    codes = tmp_path / "codes"
    sa.analyse_review([a, b], codes)
    rows = list(csv.DictReader(open(codes / "review_coverage.csv", encoding="utf-8-sig")))
    key = list(csv.DictReader(open(codes / "review_coverage_key.csv", encoding="utf-8-sig")))
    assert len(rows) == 3 and "session" not in (codes / "review_coverage.csv").read_text(encoding="utf-8-sig")
    assert sorted((k["session"], k["line"]) for k in key) == [("session-a", "1"), ("session-a", "2"), ("session-b", "1")]
    listed = {k["session"]: r["list after the review"] for k, r in zip(key, rows)}
    assert listed["session-b"] == "" and len(listed["session-a"].split("; ")) == 16           # "no" to every card: empty
    assert not (codes / "expected_lines.csv").read_text(encoding="utf-8-sig").count("session-a")  # not finished
    for r, code in zip(rows, ["same", "absent", "narrower"]):
        r["code (same/narrower/broader/absent)"] = code
    with open(codes / "review_coverage.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    got = sa.analyse_review([a, b], codes)["2.8 expected vs final"]["B3 MAIN RECALL: expected lines by the list after the review"]
    assert got == {"coded": 3, "same": 0.333, "narrower": 0.333, "broader": 0, "absent": 0.333,
                   "covered (same, narrower or broader)": 0.667}


def test_final_list_coverage_without_the_skills_added_after_a_click(tmp_path):
    codes, cols = tmp_path, sa.SHEETS["expected_lines.csv"]
    rows = [["s", 1, "a", "x; y", "", "yes", "first", ""],          # no click: as coded
            ["s", 2, "b", "x; y", "y", "yes", "later", "no"],       # covered only by y, added after a click
            ["s", 3, "c", "x; y", "y", "partly", "first", ""]]      # not coded without: left out
    for name, columns in sa.SHEETS.items():
        with open(codes / name, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(columns)
            w.writerows(rows if name == "expected_lines.csv" else [])
    out = sa.coded(codes, [])
    assert out["2.8 expected lines covered: yes"] == round(2 / 3, 3) and cols[5] == "covered (yes/partly/no)"
    assert out["2.8 without skills added just after an Ask-ESCO click"] == {"coded": 2, "yes": 0.5, "yes or partly": 0.5}
