"""eval/study_analysis.py on made-up sessions whose numbers are known."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "eval"))

import study_analysis as sa  # noqa: E402

PAGE = {"Contents": "Students write C programs. They debug with gdb. They use version control."}


def skill(label, pos=None, reason=None, reuse="", source="page text", **kw):
    return {"label": label, "uri": f"http://data.europa.eu/esco/skill/{label}", "shown_position": pos, "reject_reason": reason, "reuse": reuse,
            "first_sentence": pos, "source": source, "origin": "", "text_change": None, **kw}


def session(name, participant="p1", course="C", started="2026-12-10T10:00:00+00:00", finished=True,
            kept=(), removed=(), undecided=(), commit="1608711", degraded=False, sus=None, changes=()):
    return {"_file": name, "participant": participant, "login": "pof", "course_name": course,
            "language": "en", "started": started,
            "finished": "2026-12-10T10:30:00+00:00" if finished else None,
            "app_version": {"commit": commit}, "linker": {"degraded": degraded},
            "usage": {"input_tokens": 1_000_000, "cached_input_tokens": 0, "output_tokens": 0},
            "expected_skills_list": ["programming"], "first_turn": [],
            "chat": [{"role": "user", "content": "page", "t": "2026-12-10T10:05:00+00:00"},
                     {"role": "user", "content": "keep 1", "t": "2026-12-10T10:07:00+00:00"}],
            "answers": {"sus_score": sus, "statements": {}, "open": {}} if sus is not None else None,
            "agent": {"course": PAGE, "skills": list(kept), "rejected": list(removed),
                      "undecided": list(undecided), "text_changes": list(changes),
                      "events": [{"type": "suggested", "t": "2026-12-10T10:05:40+00:00",
                                  "skills": [s["label"] for s in (*kept, *removed, *undecided)
                                             if s["shown_position"] is not None]}]}}


def test_exclusions_and_acceptance():
    a = session("a.json", kept=[skill("C", 1), skill("gdb", 2)], removed=[skill("git", 3, "not_in_text")],
                undecided=[skill("teamwork", 4, reuse="transversal")], sus=80,
                changes=[{"status": "accepted", "verified": True, "mode": "teach", "edited_by_teacher": True},
                         {"status": "rejected", "verified": False, "mode": "show"}])
    b = session("b.json", participant="p2", kept=[skill("C", 1)], removed=[skill("x", 2, "other", reject_note="odd")],
                degraded=True, sus=60)
    old = session("old.json", commit="d5c17f5")                       # rule 2
    unfinished = session("u.json", participant="p3", finished=False)  # rule 5
    again = session("again.json", started="2026-12-11T10:00:00+00:00", course=" c ")  # rule 6: p1, same course
    kept, flow = sa.select([a, b, old, unfinished, again], None, None, ("1608711",), set())
    assert [d["_file"] for d in kept] == ["a.json", "b.json"]
    assert flow["2 not a study release"] == ["old.json"] and flow["5 not finished"] == ["u.json"]
    assert flow["6 repeat"] == ["again.json"]

    out = sa.analyse(kept, None)
    acc = out["2.1 acceptance"]
    assert (acc["acceptance"]["n"], acc["acceptance"]["of"]) == (3, 5)           # kept / (kept + removed)
    assert (acc["strict_acceptance"]["n"], acc["strict_acceptance"]["of"]) == (3, 6)
    assert out["2.2 removal reasons"]["first_turn"]["not_in_text"]["n"] == 1
    tc = out["2.4 text changes"]
    assert tc["change_acceptance"]["share"] == 0.5 and tc["total"]["accepted_in_own_words"] == 1
    assert out["2.7 SUS and statements"]["mean"] == 70.0
    assert out["2.9 cost and time"]["cost_usd"]["median"] == 0.3           # 1M input tokens at US$ 0.30
    assert out["2.9 cost and time"]["first_turn_wait_s"]["median"] == 40.0
    assert out["sensitivity without degraded sessions"]["sessions"] == 1
    assert acc["check_shown_position_differs_from_suggested_event"] == []
    b["agent"]["skills"][0]["shown_position"] = None          # marked as added later: the check catches it
    assert sa.acceptance([b])["check_shown_position_differs_from_suggested_event"] == ["b.json"]


def test_expected_skills_from_older_files():
    assert sa.expected({"expected_skills_before": "Java\n\n design patterns \n"}) == ["Java", "design patterns"]
    assert sa.expected({"expected_skills_list": ["a"], "expected_skills_before": "b"}) == ["a"]


def test_the_command_line_writes_the_coding_sheets(tmp_path):
    folder = tmp_path / "sessions"
    folder.mkdir()
    d = session("s.json", kept=[skill("C", 1)], removed=[skill("x", 2, "other", reject_note="too generic")])
    (folder / "s.json").write_text(json.dumps({k: v for k, v in d.items() if k != "_file"}))
    out = subprocess.run([sys.executable, "eval/study_analysis.py", str(folder), "--codes", str(tmp_path / "codes")],
                         cwd=ROOT, capture_output=True, text=True, check=True)
    res = json.loads(out.stdout)
    assert res["2.1 acceptance"]["acceptance"]["share"] == 0.5
    assert "too generic" in (tmp_path / "codes" / "removal_notes.csv").read_text(encoding="utf-8-sig")
