"""Every number of the teacher study's analysis plan (docs/study_analysis_plan.md), from a
folder of session files.

    python eval/study_analysis.py <sessions dir> [--codes DIR] [--out result.json]
        [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--release COMMIT ...] [--team CODE ...]

Section numbers below are the plan's. The hand-coded parts (2.2 notes, 2.7 open answers,
2.8 expected skills) are written as sheets to --codes the first time, and counted once filled.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))

from score_judge_batch import PRICES, cost  # noqa: E402

from esco_agent.suggest import numbered_sentences  # noqa: E402

# Rule 1-3 settings: the plan's amendments set these before the first invitation.
STUDY_START = STUDY_END = None          # dates (YYYY-MM-DD); None: not set yet
RELEASES = ("1608711",)
TEAM: tuple[str, ...] = ()
REASONS = ("not_in_text", "not_taught", "misleading_name", "other", None)
STATEMENTS = ("evidence", "conversation", "added_value", "text_suggestions", "vs_pof")
B, SEED = 10_000, 0


def when(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def suggested_event(d: dict) -> dict | None:
    return next((e for e in (d.get("agent") or {}).get("events", []) if e.get("type") == "suggested"), None)


def expected(d: dict) -> list[str]:
    """The expected skills, one per line (files before the list was saved: split as the app does)."""
    return d.get("expected_skills_list") or [ln.strip() for ln in (d.get("expected_skills_before") or "").splitlines()
                                             if ln.strip()]


def mismatched(d: dict) -> bool:
    """shown_position should mark exactly the skills of the first turn's suggested event."""
    a = d["agent"]
    shown = {s["uri"].rsplit("/", 1)[-1] for f in ("skills", "rejected", "undecided") for s in a[f]
             if s.get("shown_position") is not None}
    return shown != {i.rsplit("/", 1)[-1] for i in suggested_event(d).get("skills", [])}


# --- 1. which sessions count -------------------------------------------------

def select(sessions: list[dict], since, until, releases, team) -> tuple[list[dict], dict]:
    flow, left = {}, sessions

    def rule(name, drop):
        nonlocal left
        out = [d for d in left if drop(d)]
        flow[name] = [d["_file"] for d in out]
        left = [d for d in left if not drop(d)]

    rule("1 outside the study window", lambda d: (since and d["started"][:10] < since)
         or (until and d["started"][:10] > until))
    rule("2 not a study release", lambda d: (d.get("app_version") or {}).get("commit") not in releases)
    rule("3 not a teacher", lambda d: d.get("login") == "typed" or d.get("participant") in team)
    no_sugg = [d for d in left if not suggested_event(d)]
    rule("4 no suggestions", lambda d: not suggested_event(d))
    flow["4 of which the first turn gave up"] = [
        d["_file"] for d in no_sugg
        if any(e["event"] == "gave up" for e in d.get("first_turn") or [])
        and not any(e["event"] == "ok" for e in d.get("first_turn") or [])]
    unfinished = [d for d in left if not d.get("finished")]
    rule("5 not finished", lambda d: not d.get("finished"))
    flow["5 turns before stopping"] = {d["_file"]: sum(m["role"] == "user" for m in d["chat"]) for d in unfinished}
    seen, repeats = set(), []
    for d in sorted(left, key=lambda d: d["started"]):
        key = (d["participant"], " ".join((d.get("course_name") or "").casefold().split()))
        (repeats if key in seen else []).append(d)
        seen.add(key)
    rule("6 repeat", lambda d: any(d is r for r in repeats))
    return left, flow


# --- statistics ---------------------------------------------------------------

def boot(sessions: list[dict], stat) -> list[float] | None:
    """95% percentile bootstrap over participants (their sessions together)."""
    by = {}
    for d in sessions:
        by.setdefault(d["participant"], []).append(d)
    people = sorted(by)
    if len(people) < 2:
        return None
    rng, vals = random.Random(SEED), []
    for _ in range(B):
        v = stat([d for p in rng.choices(people, k=len(people)) for d in by[p]])
        if v is not None and v == v:
            vals.append(v)
    if not vals:
        return None
    vals.sort()
    return [round(vals[int(0.025 * len(vals))], 3), round(vals[int(0.975 * len(vals)) - 1], 3)]


def share(num: int, den: int):
    return round(num / den, 3) if den else None


def pooled(sessions, num, den) -> dict:
    n, m = sum(num(d) for d in sessions), sum(den(d) for d in sessions)
    return {"n": n, "of": m, "share": share(n, m),
            "ci95": boot(sessions, lambda ss: (sum(num(d) for d in ss) / s) if (s := sum(den(d) for d in ss)) else None)}


def spread(xs: list[float]) -> dict | None:
    if not xs:
        return None
    q = statistics.quantiles(xs, n=4) if len(xs) > 1 else [xs[0], xs[0], xs[0]]
    return {"n": len(xs), "median": round(q[1], 3), "iqr": [round(q[0], 3), round(q[2], 3)],
            "min": round(min(xs), 3), "max": round(max(xs), 3)}


def spearman(xs, ys) -> float | None:
    from scipy.stats import spearmanr
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    return round(float(spearmanr(xs, ys).statistic), 3)


# --- 2. measures -----------------------------------------------------------------

def first_turn(d: dict) -> dict:
    """2.1: the first-turn suggestions by final status."""
    a = d["agent"]
    out = {k: [s for s in a[f] if s.get("shown_position") is not None]
           for k, f in (("kept", "skills"), ("removed", "rejected"), ("undecided", "undecided"))}
    out["later"] = {k: [s for s in a[f] if s.get("shown_position") is None]
                    for k, f in (("kept", "skills"), ("removed", "rejected"), ("undecided", "undecided"))}
    return out


def acceptance(sessions: list[dict]) -> dict:
    ft = {d["_file"]: first_turn(d) for d in sessions}
    kept, rem, und = (lambda d: len(ft[d["_file"]]["kept"])), (lambda d: len(ft[d["_file"]]["removed"])), \
        (lambda d: len(ft[d["_file"]]["undecided"]))
    rows = [{"session": d["_file"], "course": d.get("course_name"), "language": d.get("language"),
             "suggested": kept(d) + rem(d) + und(d), "kept": kept(d), "removed": rem(d), "undecided": und(d),
             "acceptance": share(kept(d), kept(d) + rem(d))} for d in sessions]
    later = Counter()
    for f in ft.values():
        for k, v in f["later"].items():
            later[k] += len(v)
    return {"per_course": rows,
            "acceptance": pooled(sessions, kept, lambda d: kept(d) + rem(d)),
            "strict_acceptance": pooled(sessions, kept, lambda d: kept(d) + rem(d) + und(d)),
            "undecided_share": pooled(sessions, und, lambda d: kept(d) + rem(d) + und(d)),
            "acceptance_median_per_session": spread([r["acceptance"] for r in rows if r["acceptance"] is not None]),
            "added_later": dict(later),
            # 0 on 1608711; files before 333516c (3 Dec) have no shown_position at all
            "check_shown_position_differs_from_suggested_event": [d["_file"] for d in sessions if mismatched(d)]}


def reasons(sessions: list[dict]) -> dict:
    def table(group):
        c = Counter()
        for d in sessions:
            for s in group(d):
                c[s.get("reject_reason")] += 1
        tot = sum(c.values())
        return {"removed": tot, **{str(r): {"n": c[r], "share": share(c[r], tot)} for r in REASONS}}
    per = {d["_file"]: dict(Counter(str(s.get("reject_reason")) for s in first_turn(d)["removed"])) for d in sessions}
    return {"first_turn": table(lambda d: first_turn(d)["removed"]),
            "not_in_text_share": pooled(sessions, lambda d: sum(s.get("reject_reason") == "not_in_text"
                                                               for s in first_turn(d)["removed"]),
                                        lambda d: len(first_turn(d)["removed"])),
            "per_session": per,
            "added_later": table(lambda d: first_turn(d)["later"]["removed"])}


def permutation(groups: list[list[tuple[float, bool]]]) -> float | None:
    """Two-sided p for mean p(removed) - mean p(kept), labels shuffled within each session."""
    def diff(gs):
        r = [p for g in gs for p, rm in g if rm]
        k = [p for g in gs for p, rm in g if not rm]
        return statistics.mean(r) - statistics.mean(k) if r and k else None
    obs = diff(groups)
    if obs is None:
        return None
    rng, hits = random.Random(SEED), 0
    for _ in range(B):
        shuffled = []
        for g in groups:
            labels = [rm for _, rm in g]
            rng.shuffle(labels)
            shuffled.append([(p, rm) for (p, _), rm in zip(g, labels)])
        hits += abs(diff(shuffled)) >= abs(obs) - 1e-12
    return round((hits + 1) / (B + 1), 4)


def position(sessions: list[dict]) -> dict:
    def groups(only_specific: bool):
        out = []
        for d in sessions:
            f = first_turn(d)
            sk = [(s, False) for s in f["kept"]] + [(s, True) for s in f["removed"]]
            shown = f["kept"] + f["removed"] + f["undecided"]
            if only_specific:
                shown = [s for s in shown if s.get("reuse") != "transversal"]
                sk = [(s, rm) for s, rm in sk if s.get("reuse") != "transversal"]
            order = sorted(s["shown_position"] for s in shown)
            if len(order) < 2:
                continue
            rank = {pos: i for i, pos in enumerate(order)}
            out.append([(rank[s["shown_position"]] / (len(order) - 1), rm) for s, rm in sk])
        return out

    def summary(gs):
        flat = [x for g in gs for x in g]
        thirds = {}
        for name, lo, hi in (("first", 0, 1 / 3), ("middle", 1 / 3, 2 / 3), ("last", 2 / 3, 1.01)):
            part = [rm for p, rm in flat if lo <= p < hi]
            thirds[name] = {"decided": len(part), "removed": sum(part), "removal_rate": share(sum(part), len(part))}
        r = [p for p, rm in flat if rm]
        k = [p for p, rm in flat if not rm]
        return {"sessions": len(gs), "decided": len(flat), "by_third": thirds,
                "mean_p_removed": round(statistics.mean(r), 3) if r else None,
                "mean_p_kept": round(statistics.mean(k), 3) if k else None,
                "permutation_p": permutation(gs)}

    def generic(d, transversal):
        f = first_turn(d)
        return [rm for s, rm in [(s, False) for s in f["kept"]] + [(s, True) for s in f["removed"]]
                if (s.get("reuse") == "transversal") == transversal]

    page = []
    for d in sessions:
        n = len(numbered_sentences(d["agent"]["course"]))
        f = first_turn(d)
        for s, rm in [(s, False) for s in f["kept"]] + [(s, True) for s in f["removed"]]:
            if s.get("first_sentence") and s["first_sentence"] < 10**6 and n:
                page.append(((s["first_sentence"] - 1) / max(n - 1, 1), rm))
    page_thirds = {}
    for name, lo, hi in (("first", 0, 1 / 3), ("middle", 1 / 3, 2 / 3), ("last", 2 / 3, 1.01)):
        part = [rm for p, rm in page if lo <= p < hi]
        page_thirds[name] = {"decided": len(part), "removed": sum(part), "removal_rate": share(sum(part), len(part))}
    return {"all": summary(groups(False)), "course_specific_only": summary(groups(True)),
            "transversal": pooled(sessions, lambda d: sum(generic(d, True)), lambda d: len(generic(d, True))),
            "course_specific": pooled(sessions, lambda d: sum(generic(d, False)), lambda d: len(generic(d, False))),
            "page_place_by_third": page_thirds}


def text_changes(sessions: list[dict]) -> dict:
    per, tot = {}, Counter()
    for d in sessions:
        c = Counter()
        for ch in d["agent"].get("text_changes") or []:
            c["drafted"] += 1
            c["passed_check" if ch.get("verified") else "failed_check"] += 1
            c[ch["status"]] += 1
            if ch["status"] == "accepted" and ch.get("edited_by_teacher"):
                c["accepted_in_own_words"] += 1
            c[f"mode_{ch.get('mode')}"] += 1
        per[d["_file"]] = dict(c)
        tot.update(c)
    acc = lambda d: per[d["_file"]].get("accepted", 0)  # noqa: E731
    return {"total": dict(tot), "per_session": per,
            "change_acceptance": pooled(sessions, acc, lambda d: acc(d) + per[d["_file"]].get("rejected", 0)),
            "sessions_with_a_draft": sum(bool(per[d["_file"]].get("drafted")) for d in sessions),
            "sessions_with_an_accepted_change": sum(bool(acc(d)) for d in sessions),
            "sessions": len(sessions)}


def from_changes(sessions: list[dict]) -> dict:
    def kinds(d):
        out = Counter()
        for s in d["agent"]["skills"]:
            if (s.get("source") or "").startswith("accepted change"):
                n = int(s["source"].rsplit(" ", 1)[1])
                out["target" if s.get("text_change") == n else "re-check"] += 1
        return out
    per = {d["_file"]: dict(kinds(d)) for d in sessions}
    tot = Counter()
    for v in per.values():
        tot.update(v)
    return {"total": dict(tot), "per_session": per,
            "share_of_final_list": pooled(sessions, lambda d: sum(kinds(d).values()), lambda d: len(d["agent"]["skills"]))}


def page_length(sessions: list[dict]) -> dict:
    rows = []
    for d in sessions:
        f, n = first_turn(d), len(numbered_sentences(d["agent"]["course"]))
        dec = len(f["kept"]) + len(f["removed"])
        rows.append({"session": d["_file"], "sentences": n,
                     "suggestions_per_sentence": share(dec + len(f["undecided"]), n),
                     "acceptance": share(len(f["kept"]), dec),
                     "not_in_text_share": share(sum(s.get("reject_reason") == "not_in_text" for s in f["removed"]), dec)})

    def rho(key):
        ok = [r for r in rows if r[key] is not None]
        by = {r["session"]: r for r in ok}
        sess = [d for d in sessions if d["_file"] in by]
        return {"n": len(ok), "rho": spearman([r["sentences"] for r in ok], [r[key] for r in ok]),
                "ci95": boot(sess, lambda ss: spearman([by[d["_file"]]["sentences"] for d in ss],
                                                       [by[d["_file"]][key] for d in ss]))}
    return {"per_session": rows, "vs_acceptance": rho("acceptance"), "vs_not_in_text": rho("not_in_text_share")}


def sus(sessions: list[dict]) -> dict:
    first, others = {}, []
    for d in sorted(sessions, key=lambda d: d["started"]):
        if (d.get("answers") or {}).get("sus_score") is None:
            continue
        if d["participant"] in first:
            others.append(d["_file"])
        else:
            first[d["participant"]] = d
    ds = list(first.values())
    scores = [d["answers"]["sus_score"] for d in ds]
    stmts = {}
    for k in STATEMENTS:
        vals = [d["answers"].get("statements", {}).get(k) for d in ds]
        c = Counter("not applicable" if v in (None, "na") else v for v in vals)
        nums = [v for v in vals if isinstance(v, int)]
        stmts[k] = {"counts": {str(x): c[x] for x in (1, 2, 3, 4, 5, "not applicable")},
                    "median": statistics.median(nums) if nums else None}
    return {"n": len(scores), "mean": round(statistics.mean(scores), 1) if scores else None,
            "sd": round(statistics.stdev(scores), 1) if len(scores) > 1 else None,
            "median": statistics.median(scores) if scores else None,
            "ci95": boot(ds, lambda ss: statistics.mean(d["answers"]["sus_score"] for d in ss) if ss else None),
            "share_68_or_more": share(sum(x >= 68 for x in scores), len(scores)),
            "item_language": dict(Counter(d["answers"].get("sus_language") for d in ds)),
            "not_first_session_of_participant": others, "statements": stmts}


def cost_time(sessions: list[dict]) -> dict:
    costs, durations, waits, turns = [], [], [], []
    for d in sessions:
        u = d.get("usage") or {}
        costs.append(cost({k: u.get(k, 0) for k in ("input_tokens", "cached_input_tokens", "output_tokens")}))
        durations.append((when(d["finished"]) - when(d["started"])).total_seconds() / 60)
        t = when(suggested_event(d)["t"])
        before = [when(m["t"]) for m in d["chat"] if m["role"] == "user" and m.get("t") and when(m["t"]) <= t]
        if before:
            waits.append((t - max(before)).total_seconds())
        turns.append(sum(m["role"] == "user" and m.get("t") and when(m["t"]) > t for m in d["chat"]))
    return {"prices_usd_per_million": PRICES, "cost_usd": spread(costs),
            "cost_total_usd": round(sum(costs), 4), "session_minutes": spread(durations),
            "first_turn_wait_s": spread(waits), "teacher_turns_after_first_list": spread(turns)}


def degraded(sessions: list[dict]) -> dict:
    lk = [d.get("linker") or {} for d in sessions]
    rer = Counter()
    for x in lk:
        rer.update(x.get("rerank") or {})
    ft = [e["event"] for d in sessions for e in d.get("first_turn") or []]
    to = [d.get("llm_timeouts") or {} for d in sessions]
    return {"sessions": len(sessions), "degraded": sum(bool(x.get("degraded")) for x in lk),
            "degraded_sessions": [d["_file"] for d, x in zip(sessions, lk) if x.get("degraded")],
            "fallback_reasons": dict(Counter(x.get("fallback_reason") for x in lk if x.get("fallback_reason"))),
            "rerank_calls": dict(rer),
            "first_turn_profiles": dict(Counter(t.get("turn_profile") for x in lk for t in x.get("turns") or [])),
            "llm_calls_gave_up": sum(x.get("gave_up", 0) for x in to),
            "llm_calls_interrupted": sum(x.get("interrupted", 0) for x in to),
            "first_turns_given_up": ft.count("gave up"), "first_turn_retries": ft.count("retry"),
            "sessions_reloaded": sum(bool(d.get("resumed")) for d in sessions)}


# --- hand-coded parts: sheets out, codes in -------------------------------------------

SHEETS = {
    "removal_notes.csv": ["session", "skill", "note", "category"],
    "open_answers.csv": ["session", "question", "answer", "category"],
    "expected_lines.csv": ["session", "line", "expected", "final_list", "covered (yes/partly/no)",
                           "by (first/later)"],
    "final_skills.csv": ["session", "skill", "first_turn", "expected_lines", "anticipated (yes/no)"],
}


def sheet_rows(sessions: list[dict]) -> dict:
    rows = {k: [] for k in SHEETS}
    for d in sessions:
        f, a = d["_file"], d["agent"]
        for s in a["rejected"]:
            if s.get("reject_reason") == "other":
                rows["removal_notes.csv"].append([f, s["label"], s.get("reject_note") or "", ""])
        for q, text in ((d.get("answers") or {}).get("open") or {}).items():
            if (text or "").strip():
                rows["open_answers.csv"].append([f, q, text, ""])
        final = "; ".join(s["label"] for s in a["skills"])
        for i, line in enumerate(expected(d), 1):
            rows["expected_lines.csv"].append([f, i, line, final, "", ""])
        exp = " | ".join(expected(d))
        for s in a["skills"]:
            rows["final_skills.csv"].append([f, s["label"], "yes" if s.get("shown_position") else "no", exp, ""])
    return rows


def coded(codes: Path, sessions: list[dict]) -> dict:
    """Write each sheet if it isn't there; count its codes if it is (2.2, 2.7, 2.8)."""
    codes.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, rows in sheet_rows(sessions).items():
        path = codes / name
        if not path.exists():
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(SHEETS[name])
                w.writerows(rows)
        with open(path, newline="", encoding="utf-8-sig") as fh:
            got = list(csv.DictReader(fh))
        col = SHEETS[name][-2] if name == "expected_lines.csv" else SHEETS[name][-1]
        filled = [r for r in got if (r.get(col) or "").strip()]
        out[name] = {"rows": len(got), "coded": len(filled),
                     "codes": dict(Counter(r[col].strip().lower() for r in filled))}
    e = out["expected_lines.csv"]["codes"]
    lines = out["expected_lines.csv"]["coded"]
    out["2.8 expected lines covered: yes"] = share(e.get("yes", 0), lines)
    out["2.8 expected lines covered: yes or partly"] = share(e.get("yes", 0) + e.get("partly", 0), lines)
    a = out["final_skills.csv"]["codes"]
    out["2.8 final skills not anticipated"] = share(a.get("no", 0), out["final_skills.csv"]["coded"])
    return out


# --- run ------------------------------------------------------------------------------

def analyse(sessions: list[dict], codes: Path | None) -> dict:
    nondeg = [d for d in sessions if not (d.get("linker") or {}).get("degraded")]
    return {
        "sessions": len(sessions), "participants": len({d["participant"] for d in sessions}),
        "2.1 acceptance": acceptance(sessions), "2.2 removal reasons": reasons(sessions),
        "2.3 position": position(sessions), "2.4 text changes": text_changes(sessions),
        "2.5 skills from accepted changes": from_changes(sessions), "2.6 page length": page_length(sessions),
        "2.7 SUS and statements": sus(sessions),
        "2.8 expected vs final": {"expected_lines_per_session": spread([len(expected(d))
                                                                       for d in sessions]),
                                  "final_list_per_session": spread([len(d["agent"]["skills"]) for d in sessions]),
                                  **(coded(codes, sessions) if codes else {})},
        "2.9 cost and time": cost_time(sessions), "2.10 degraded and failed": degraded(sessions),
        "sensitivity without degraded sessions": {
            "sessions": len(nondeg), "2.1": acceptance(nondeg) if nondeg else None,
            "2.2": reasons(nondeg) if nondeg else None, "2.3": position(nondeg) if nondeg else None},
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("sessions")
    ap.add_argument("--codes", help="folder for the hand-coding sheets")
    ap.add_argument("--out")
    ap.add_argument("--since", default=STUDY_START)
    ap.add_argument("--until", default=STUDY_END)
    ap.add_argument("--release", action="append", help=f"study release commit (default {RELEASES})")
    ap.add_argument("--team", action="append", default=list(TEAM), help="a research team participant code")
    a = ap.parse_args()
    files = sorted(Path(a.sessions).glob("*.json"))
    sessions = []
    for p in files:
        d = json.loads(p.read_text(encoding="utf-8"))
        sessions.append({**d, "_file": p.name})
    if not (a.since and a.until):
        print("note: study window not set (plan amendment pending): rule 1 not applied", file=sys.stderr)
    included, flow = select(sessions, a.since, a.until, tuple(a.release or RELEASES), set(a.team))
    out = {"plan": "docs/study_analysis_plan.md", "files": len(files),
           "settings": {"since": a.since, "until": a.until, "releases": a.release or list(RELEASES),
                        "team_codes": len(a.team)},
           "1 exclusions": flow, **analyse(included, Path(a.codes) if a.codes else None)}
    text = json.dumps(out, indent=1, ensure_ascii=False, default=str)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
