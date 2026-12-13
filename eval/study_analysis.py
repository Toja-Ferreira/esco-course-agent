"""Every number of the teacher study's analysis plan (docs/study_analysis_plan.md), from a
folder of session files.

    python eval/study_analysis.py <sessions dir> [--codes DIR] [--out result.json]
        [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--release COMMIT ...] [--team CODE ...]
        [--invited CODES_FILE] [--pilot CODES_FILE]     (written by eval/invite_codes.py)

Section numbers below are the plan's. The hand-coded parts (2.2 notes, 2.7 open answers,
2.8 expected skills) are written as sheets to --codes the first time, and counted once filled.

Sessions of the review design (saved with design "review") are analysed by the plan's amendment, sections
A4-A7: analyse_review(). It has two more sheets: decisions the assistant made in the conversation (did the
teacher ask?) and grounding flags (real, or a false alarm).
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
    each = {d["_file"]: (num(d), den(d)) for d in sessions}             # once, not in every resample
    n, m = (sum(v[i] for v in each.values()) for i in (0, 1))
    return {"n": round(n, 2), "of": round(m, 2), "share": share(n, m),
            "ci95": boot(sessions, lambda ss: (sum(each[d["_file"]][0] for d in ss) / s)
                         if (s := sum(each[d["_file"]][1] for d in ss)) else None)}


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
            # closed because its skill was removed: not a decision on the text
            c["closed_with_its_skill" if ch.get("closed_with_skill") else ch["status"]] += 1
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
    "expected_lines.csv": ["session", "line", "expected", "final_list", "added just after an Ask-ESCO click",
                           "covered (yes/partly/no)", "by (first/later)",
                           "covered without those (yes/partly/no; blank if none)"],
    "final_skills.csv": ["session", "skill", "first_turn", "expected_lines", "anticipated (yes/no)"],
}


REVIEW_SHEETS = SHEETS | {
    "chat_decisions.csv": ["session", "event", "teacher's message before it", "decision", "skill",
                           "did the teacher ask (yes/no)"],
    "grounding_flags.csv": ["session", "reply", "flagged", "real problem (yes/no)"],
    # 13 Dec 2026, B3: coded blind to the session and its outcomes; the key file joins the rows back afterwards
    "review_coverage.csv": ["row", "expected", "list after the review", "code (same/narrower/broader/absent)"],
    "review_coverage_key.csv": ["row", "session", "line"],
}
COVERAGE = ("same", "narrower", "broader", "absent")


def sheet_rows(sessions: list[dict]) -> dict:
    """Every sheet's rows. The review coverage sheet takes every completed review; the others, finished sessions."""
    rows, blind = {k: [] for k in REVIEW_SHEETS}, []
    for d in sessions:
        f, a = d["_file"], d["agent"]
        if d.get("review"):
            label = {uid(s): s["label"] for k in ("skills", "rejected", "undecided") for s in a[k]}
            listed = "; ".join(sorted(label[i] for i in d["review"]["list"]))      # sorted: not in rank order
            blind += [(f, i, line, listed) for i, line in enumerate(expected(d), 1)]
        if not d.get("finished"):
            continue
        for s in a["rejected"]:
            if s.get("reject_reason") == "other":
                rows["removal_notes.csv"].append([f, s["label"], s.get("reject_note") or "", ""])
        for q, text in ((d.get("answers") or {}).get("open") or {}).items():
            if (text or "").strip():
                rows["open_answers.csv"].append([f, q, text, ""])
        final = "; ".join(s["label"] for s in a["skills"])
        clicked = after_click(d)
        clicked = "; ".join(s["label"] for s in a["skills"] if uid(s) in clicked)
        for i, line in enumerate(expected(d), 1):
            rows["expected_lines.csv"].append([f, i, line, final, clicked, "", "", ""])
        exp = " | ".join(expected(d))
        for s in a["skills"]:
            rows["final_skills.csv"].append([f, s["label"], "yes" if s.get("shown_position") else "no", exp, ""])
        label = {uid(s): s["label"] for k in ("skills", "rejected", "undecided") for s in a[k]}
        for i, e in chat_decisions(d):
            said = [m["content"] for m in d["chat"] if m["role"] == "user" and m.get("t") and when(m["t"]) <= when(e["t"])]
            rows["chat_decisions.csv"].append([f, i, said[-1] if said else "", e["type"], label.get(e["skill"], e["skill"]), ""])
        for m in d["chat"]:
            if m.get("grounding_issues"):
                rows["grounding_flags.csv"].append([f, m["content"], json.dumps(m["grounding_issues"], ensure_ascii=False), ""])
    random.Random(SEED).shuffle(blind)
    for n, (f, i, line, listed) in enumerate(blind, 1):
        rows["review_coverage.csv"].append([n, line, listed, ""])
        rows["review_coverage_key.csv"].append([n, f, i])
    return rows


def coded(codes: Path, sessions: list[dict], sheets: dict = SHEETS) -> dict:
    """Write each sheet if it isn't there; count its codes if it is (2.2, 2.7, 2.8)."""
    codes.mkdir(parents=True, exist_ok=True)
    out, got = {}, {}
    every = sheet_rows(sessions)
    for name, columns in sheets.items():
        path, rows = codes / name, every[name]
        if not path.exists():
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(columns)
                w.writerows(rows)
        if name.endswith("_key.csv"):
            continue
        with open(path, newline="", encoding="utf-8-sig") as fh:
            got[name] = list(csv.DictReader(fh))
        col = "covered (yes/partly/no)" if name == "expected_lines.csv" else columns[-1]
        filled = [r for r in got[name] if (r.get(col) or "").strip()]
        out[name] = {"rows": len(got[name]), "coded": len(filled),
                     "codes": dict(Counter(r[col].strip().lower() for r in filled))}
    e = out["expected_lines.csv"]["codes"]
    lines = out["expected_lines.csv"]["coded"]
    out["2.8 expected lines covered: yes"] = share(e.get("yes", 0), lines)
    out["2.8 expected lines covered: yes or partly"] = share(e.get("yes", 0) + e.get("partly", 0), lines)
    cols = SHEETS["expected_lines.csv"]          # A10: the same, without the skills added just after a click
    wo = [(r[cols[-1]] if (r[cols[4]] or "").strip() else r[cols[5]] or "").strip().lower() for r in got["expected_lines.csv"]]
    wo = [x for x in wo if x]
    out["2.8 without skills added just after an Ask-ESCO click"] = {
        "coded": len(wo), "yes": share(wo.count("yes"), len(wo)),
        "yes or partly": share(wo.count("yes") + wo.count("partly"), len(wo))}
    if "review_coverage.csv" in out:
        c, k = out["review_coverage.csv"]["codes"], out["review_coverage.csv"]["coded"]
        out["B3 MAIN RECALL: expected lines by the list after the review"] = {
            "coded": k, **{x: share(c.get(x, 0), k) for x in COVERAGE},
            "covered (same, narrower or broader)": share(sum(c.get(x, 0) for x in COVERAGE[:3]), k)}
    a = out["final_skills.csv"]["codes"]
    out["2.8 final skills not anticipated"] = share(a.get("no", 0), out["final_skills.csv"]["coded"])
    return out


# --- the review design (the plan's amendment, A4-A7) ------------------------------------

ANSWERS = ("yes_shown", "yes_not_shown", "partly", "no", "not_sure")
YES = ANSWERS[:2]
TOP, N_NEXT = 12, 20                # shown now; what N would be raised to (A4)
NOT_SURE_SHARE, FAST_SECONDS, SAME_ANSWER_CARDS, RAISE_N_GAP = 0.30, 3.0, 5, 0.10     # A7 and A4
PREDICTION, SUPPORTED_AT, FLOOR, MIN_PEOPLE = (0.50, 0.56), 0.50, 0.40, 8             # 13 Dec 2026, B1-B2


def uid(s: dict) -> str:
    return s["uri"].rsplit("/", 1)[-1]


def cards(d: dict) -> list[dict]:
    """The reviewed skills with an answer: the answer, the weight (1 / the probability of being a card), the
    linker rank and the place among the cards (0 first, 1 last)."""
    by_id = {uid(s): s for k in ("skills", "rejected", "undecided") for s in d["agent"][k]}
    n = len(suggested_event(d)["skills"])
    return [{**a, "id": i, "label": by_id[i]["label"], "w": 1 / by_id[i]["cap"]["p"], "rank": by_id[i]["cap"]["rank"],
             "v3": by_id[i]["cap"]["v3"], "place": (a["number"] - 1) / max(n - 1, 1)}
            for i, a in d["review"]["answers"].items()]


def chat_decisions(d: dict) -> list[tuple[int, dict]]:
    """(index, event) of each skill the assistant kept or removed in the conversation. Buttons have a source."""
    return [(i, e) for i, e in enumerate(d["agent"].get("events", []))
            if e["type"] in ("accepted", "rejected") and e.get("phase") == "chat" and not e.get("source")]


def refound_in_chat(sessions: list[dict]) -> dict:
    """Descriptive (12 Dec 2026, pilot): skills the first turn's judge rejected that a search in the conversation then
    returned as supported by the text (the judge's verdict depends on the batch), and how many are on the final list."""
    per = {}
    for d in sessions:
        ev = suggested_event(d) or {}
        rejected, found = set(ev.get("judge_rejected") or []), []
        for e in d["agent"].get("events", []):
            if e["type"] == "search":
                found += [i for i in e.get("supported", []) if i in rejected and i not in found]
        final = {uid(x) for x in d["agent"].get("skills", [])}
        per[d["_file"]] = {"found again": len(found), "kept": sum(i in final for i in found)}
    return {"per_session": per, "found again": sum(v["found again"] for v in per.values()),
            "kept": sum(v["kept"] for v in per.values())}


def after_click(d: dict) -> set[str]:
    """A10: the final-list skills whose last decision in the conversation is "keep", when one of the teacher's last two
    messages before it was a click on "Ask ESCO"."""
    said = [m for m in d.get("chat") or [] if m.get("role") == "user"]
    final = {uid(s) for s in d["agent"]["skills"]}
    last = {}
    for e in d["agent"].get("events", []):
        if e["type"] in ("accepted", "rejected") and e.get("phase") == "chat":
            last[e["skill"]] = e
    return {sk for sk, e in last.items() if e["type"] == "accepted" and sk in final
            and any(m.get("from_button") == "ask_expected" for m in [m for m in said if m["t"] <= e["t"]][-2:])}


def own_list(sessions: list[dict]) -> dict:
    """A10. The teacher's own list in the conversation: clicks on "Ask ESCO", and the final-list skills added just after
    such a click (after_click; reported apart in 2.8)."""
    clicks = {d["_file"]: [u for u in d.get("ui") or [] if u.get("kind") == "ask_expected"] for d in sessions}
    after = sum(len(after_click(d)) for d in sessions)
    return {"clicks": sum(map(len, clicks.values())), "sessions with a click": sum(bool(c) for c in clicks.values()),
            "items asked (distinct)": sum(len({u["number"] for u in c}) for c in clicks.values()),
            "final-list skills added just after a click": after}


def select_review(sessions: list[dict], since, until, releases, team, invited, pilot=frozenset()) -> tuple[list[dict], dict]:
    """A6. Included: the sessions with a completed review, with or without Finish."""
    flow, left = {}, sessions

    def rule(name, drop, detail=None):
        nonlocal left
        out = [d for d in left if drop(d)]
        flow[name] = {d["_file"]: detail(d) for d in out} if detail else [d["_file"] for d in out]
        left = [d for d in left if not drop(d)]

    def sentences(d):
        return len(numbered_sentences((d.get("agent") or {}).get("course") or {}))

    def events(d):
        return {e["event"] for e in d.get("first_turn") or []}

    rule("1 outside the study window", lambda d: (since and d["started"][:10] < since)
         or (until and d["started"][:10] > until))
    rule("2 not a study release", lambda d: (d.get("app_version") or {}).get("commit") not in releases)
    rule("2 not the review design", lambda d: d.get("design") != "review")
    rule("3a typed login or team", lambda d: d.get("login") == "typed" or d.get("participant") in team)
    rule("3a pilot", lambda d: d.get("participant") in pilot)
    rule("3b not invited", lambda d: bool(invited) and d.get("participant") not in invited)
    rule("4 nothing suggested (sentences in the page)", lambda d: not d.get("review") and "nothing suggested" in events(d),
         sentences)
    rule("4 the first turn failed", lambda d: not d.get("review") and "gave up" in events(d))
    rule("4 no page given", lambda d: not d.get("review"))
    rule("5 review not completed (answered, of)", lambda d: not d["review"].get("finished"),
         lambda d: [len(d["review"]["answers"]), len(suggested_event(d)["skills"])])
    seen, repeats = set(), set()
    for d in sorted(left, key=lambda d: d["started"]):
        key = (d["participant"], " ".join((d.get("course_name") or "").casefold().split()))
        if key in seen:
            repeats.add(d["_file"])
        seen.add(key)
    rule("6 repeat", lambda d: d["_file"] in repeats)
    flow["included, review completed but not finished"] = [d["_file"] for d in left if not d.get("finished")]
    return left, flow


def weighted(sessions: list[dict], hit, among=lambda c: True, weight=lambda c: c["w"]) -> dict:
    """The weighted share of the cards in `among` for which hit(card)."""
    cs = {d["_file"]: [c for c in cards(d) if among(c)] for d in sessions}
    return pooled(sessions, lambda d: sum(weight(c) for c in cs[d["_file"]] if hit(c)),
                  lambda d: sum(weight(c) for c in cs[d["_file"]]))


def review_shares(sessions: list[dict]) -> dict:
    """A5: each share over the first 12 (the headline: what the capped system shows), and beside it over the whole
    list, weighted, and over all cards, unweighted."""
    def three(hit):
        return {"first 12": weighted(sessions, hit, lambda c: c["rank"] <= TOP, lambda c: 1),
                "whole list, weighted (secondary)": weighted(sessions, hit),
                "whole list, weighted, without ranks 21+": weighted(sessions, hit, lambda c: c["rank"] <= N_NEXT),
                "all cards, unweighted": weighted(sessions, hit, weight=lambda c: 1)}
    first = {d["_file"]: [c["answer"] for c in cards(d) if c["rank"] <= TOP] for d in sessions}
    per = {f: share(a.count("yes_shown"), len(a)) for f, a in first.items()}
    each = [x for x in per.values() if x is not None]
    first12 = lambda c: c["rank"] <= TOP  # noqa: E731
    return {"sessions": len(sessions), "PRIMARY yes_shown": three(lambda c: c["answer"] == "yes_shown"),
            "PRIMARY median per session": spread(each), "per_session": per,
            "PRIMARY mean of session shares": round(statistics.mean(each), 3) if each else None,
            "PRIMARY t interval on participant means": t_interval(participant_shares(sessions)),
            "B4 yes_shown among all yes (all cards, unweighted; descriptive)": weighted(
                sessions, lambda c: c["answer"] == "yes_shown", lambda c: c["answer"] in YES, lambda c: 1),
            "B4 no among the first 12 (descriptive)": weighted(sessions, lambda c: c["answer"] == "no", first12, lambda c: 1),
            "all yes": three(lambda c: c["answer"] in YES),
            "each answer": {a: three(lambda c, a=a: c["answer"] == a) for a in ANSWERS},
            "answered no, the page is wrong": sum(c["page_error"] for d in sessions for c in cards(d)),
            "acceptance (2.1) of the reviewed skills": acceptance([d for d in sessions if d.get("finished")])["acceptance"]}


def participant_shares(sessions: list[dict]) -> list[float]:
    """Each participant's share of their first-12 cards answered yes_shown, over all their counted sessions."""
    by = {}
    for d in sessions:
        by.setdefault(d["participant"], []).extend(c["answer"] == "yes_shown" for c in cards(d) if c["rank"] <= TOP)
    return [sum(v) / len(v) for v in by.values() if v]


def t_interval(xs: list[float]) -> dict | None:
    """Mean and 95% t interval (13 Dec 2026, B5: reported beside the bootstrap)."""
    from scipy.stats import t
    if len(xs) < 2:
        return None
    m, h = statistics.mean(xs), float(t.ppf(0.975, len(xs) - 1)) * statistics.stdev(xs) / len(xs) ** 0.5
    return {"n": len(xs), "mean": round(m, 3), "ci95": [round(m - h, 3), round(m + h, 3)]}


def decision(sessions: list[dict]) -> dict:
    """13 Dec 2026, B1-B2: the primary measure's verdict (bootstrap interval of the pooled share) and the prediction."""
    people = len({d["participant"] for d in sessions})
    if people < MIN_PEOPLE:
        return {"participants": people, "verdict": f"feasibility study: fewer than {MIN_PEOPLE} participants, "
                                                   "per-session results only, no decision"}
    p = weighted(sessions, lambda c: c["answer"] == "yes_shown", lambda c: c["rank"] <= TOP, lambda c: 1)
    if not p["ci95"]:
        return {"participants": people, "pooled": p["share"], "verdict": None}
    (lo, hi), x = p["ci95"], p["n"] / p["of"]
    return {"participants": people, "pooled": p["share"], "ci95": p["ci95"],
            "verdict": "supported" if x >= SUPPORTED_AT and lo >= FLOOR else "undermined" if hi < FLOOR else "inconclusive",
            "prediction": list(PREDICTION), "interval contains the prediction": lo <= PREDICTION[0] and PREDICTION[1] <= hi}


def limit(sessions: list[dict], x):
    """B2: no interval from fewer than MIN_PEOPLE participants."""
    if len({d["participant"] for d in sessions}) >= MIN_PEOPLE:
        return x
    if isinstance(x, dict):
        return {k: None if k == "ci95" else limit(sessions, v) for k, v in x.items()}
    return [limit(sessions, v) for v in x] if isinstance(x, list) else x


def review_position(sessions: list[dict]) -> dict:
    """A5: yes_shown by place among the cards and by rank, every answer by place; A4: the rule to raise N."""
    thirds = {"first": (0, 1 / 3), "middle": (1 / 3, 2 / 3), "last": (2 / 3, 1.01)}
    ranks = {"1-4": (1, 4), "5-8": (5, 8), "9-12": (9, TOP), "13-20": (13, N_NEXT), "21+": (N_NEXT + 1, 10**6)}
    yes = lambda c: c["answer"] == "yes_shown"  # noqa: E731
    in_third = {k: (lambda c, lo=lo, hi=hi: lo <= c["place"] < hi) for k, (lo, hi) in thirds.items()}
    by_rank = {k: weighted(sessions, yes, lambda c, lo=lo, hi=hi: lo <= c["rank"] <= hi) for k, (lo, hi) in ranks.items()}

    def gap(ss):
        tot = Counter()
        for d in ss:
            for c in parts[d["_file"]]:
                tot[c[0], "all"] += c[1]
                tot[c[0], "yes"] += c[1] * c[2]
        return (tot["last", "yes"] / tot["last", "all"] - tot["next", "yes"] / tot["next", "all"]
                if tot["last", "all"] and tot["next", "all"] else None)
    parts = {d["_file"]: [("next" if c["rank"] > TOP else "last", c["w"], yes(c)) for c in cards(d) if TOP - 4 < c["rank"] <= N_NEXT]
             for d in sessions}
    g = gap(sessions)
    return {"yes_shown by place": {k: weighted(sessions, yes, f, lambda c: 1) for k, f in in_third.items()},
            "answers by place": {k: dict(Counter(c["answer"] for d in sessions for c in cards(d) if f(c)))
                                 for k, f in in_third.items()},
            "yes_shown by rank": by_rank,
            "raise N": {"ranks 9-12 minus 13-20": round(g, 3) if g is not None else None, "ci95": boot(sessions, gap),
                        "limit": RAISE_N_GAP, "N would become": N_NEXT, "within the limit": g <= RAISE_N_GAP if g is not None else None,
                        "note": "descriptive: too few drawn cards in this sample to decide N"}}


def answer_times(sessions: list[dict]) -> dict:
    def by(key):
        out = {}
        for d in sessions:
            for c in cards(d):
                if c.get("seconds") is not None:
                    out.setdefault(key(c), []).append(c["seconds"])
        return {k: spread(v) for k, v in sorted(out.items())}
    return {"seconds": by(lambda c: "all").get("all"), "by answer": by(lambda c: c["answer"]),
            "by place": by(lambda c: "1 first" if c["place"] < 1 / 3 else "2 middle" if c["place"] < 2 / 3 else "3 last"),
            "review_minutes": spread([(when(d["review"]["finished"]) - when(d["review"]["started"])).total_seconds() / 60
                                      for d in sessions]),
            "cards with a changed answer": sum(bool(c["changed"]) for d in sessions for c in cards(d)),
            "cards": sum(len(cards(d)) for d in sessions),
            "reloaded (times may be short)": [d["_file"] for d in sessions if d.get("resumed")]}


PHASES = ("start", "page", "review", "chat", "questions")
LONG_REVIEW_MIN = 12                       # A9: over this in the pilot, fewer cards


def phase_times(sessions: list[dict]) -> dict:
    """A5: minutes per phase with the page in view, over the sessions with a completed review (the questionnaire:
    those that answered it), and who skipped the conversation."""
    minutes = lambda d, k: (d.get("phase_seconds") or {}).get(k, 0) / 60  # noqa: E731
    done = [d for d in sessions if d.get("finished")]
    wrote = {d["_file"]: any(m["role"] == "user" and not m.get("intake") for m in d["chat"]) for d in done}
    touched = {d["_file"]: any(e.get("phase") == "chat" for e in d["agent"]["events"]) for d in done}
    by_person = {}
    for d in done:
        by_person.setdefault(d["participant"], []).append(wrote[d["_file"]])
    return {"minutes": {k: spread([minutes(d, k) for d in sessions if minutes(d, k) and (k != "questions" or d.get("answers"))])
                        for k in PHASES},
            "whole session": spread([sum(minutes(d, k) for k in PHASES) for d in done if d.get("answers")]),
            f"reviews over {LONG_REVIEW_MIN} minutes": sum(minutes(d, "review") > LONG_REVIEW_MIN for d in sessions),
            "no time saved": [d["_file"] for d in sessions if not d.get("phase_seconds")],
            "teachers who finished": len(by_person),
            "teachers who skipped the conversation (wrote nothing)": sum(not any(v) for v in by_person.values()),
            "sessions that wrote nothing": sum(not v for v in wrote.values()),
            "of which still changed the list with the buttons": sum(touched[f] and not v for f, v in wrote.items())}


def conversation(sessions: list[dict], codes: Path | None) -> dict:
    """A5: what changed after the review. A decision of the assistant that the teacher did not ask for (coded "no")
    is left out and counted as the assistant's error."""
    path, unasked, uncoded = (codes / "chat_decisions.csv") if codes else None, set(), None
    if path and path.exists():
        with open(path, newline="", encoding="utf-8-sig") as fh:
            got = list(csv.DictReader(fh))
        col = REVIEW_SHEETS["chat_decisions.csv"][-1]
        unasked = {(r["session"], int(r["event"])) for r in got if (r[col] or "").strip().lower() == "no"}
        uncoded = sum(not (r[col] or "").strip() for r in got)
    phases, per, more = {}, {}, 0
    for d in sessions:
        before, now = set(d["review"]["list"]), set(d["review"]["list"])
        extra = {uid(s) for k in ("skills", "rejected", "undecided") for s in d["agent"][k] if s.get("more")}
        for i, e in enumerate(d["agent"]["events"]):
            if e["type"] not in ("accepted", "rejected") or (d["_file"], i) in unasked or e.get("was") == e["type"]:
                continue                     # was == type: only the reason changed
            c = phases.setdefault(e["phase"], Counter())
            if e["type"] == "accepted":
                c["put back" if e.get("was") == "rejected" else "added"] += 1
            else:
                c["removed" if e.get("was") == "accepted" else "ruled out"] += 1
            if e["phase"] != "review":
                (now.add if e["type"] == "accepted" else now.discard)(e["skill"])
        more += len(now & extra)
        per[d["_file"]] = {"after the review": len(before), "final": len(now),
                           "added": len(now - before), "removed": len(before - now)}
    used = lambda d: any(m["role"] == "user" and not m.get("intake") for m in d["chat"])  # noqa: E731
    return {"by phase": {k: dict(v) for k, v in phases.items()}, "per_session": per,
            "list after the review": spread([v["after the review"] for v in per.values()]),
            "final list": spread([v["final"] for v in per.values()]),
            "added after the review": sum(v["added"] for v in per.values()),
            "removed after the review": sum(v["removed"] for v in per.values()),
            "added from More suggestions": more,
            "sessions that used the conversation": pooled(sessions, used, lambda d: 1),
            "decisions by the assistant": sum(len(chat_decisions(d)) for d in sessions),
            "of which the teacher did not ask (left out)": len(unasked), "not coded yet (counted)": uncoded}


def not_sure_at_finish(sessions: list[dict]) -> dict:
    """A5: the skills answered "not sure" that the Finish dialog offered to add. The answers stay "not sure"."""
    offered = [x for d in sessions for x in (d["review"].get("not_sure_at_finish") or {}).values()]
    return {"offered": len(offered), "added": sum(x["added"] for x in offered)}


def removals_after_review(sessions: list[dict]) -> dict:
    """2.2, in this design: the skills whose last change is a removal after the review."""
    c = Counter()
    for d in sessions:
        last = {e["skill"]: e["phase"] for e in d["agent"]["events"] if e["type"] in ("accepted", "rejected")}
        c.update(str(s.get("reject_reason")) for s in d["agent"]["rejected"] if last.get(uid(s)) in ("chat", "finish"))
    return dict(c)


def sensitivity_sets(sessions: list[dict]) -> dict:
    """A7: the sessions left in each sensitivity analysis."""
    by_person = {}
    for d in sessions:
        by_person.setdefault(d["participant"], []).extend(c["answer"] for c in cards(d))
    unsure = {p for p, a in by_person.items() if a and a.count("not_sure") / len(a) > NOT_SURE_SHARE}

    def careless(d):
        cs = cards(d)
        times = [c["seconds"] for c in cs if c.get("seconds") is not None]
        return bool(times and statistics.median(times) < FAST_SECONDS) or (
            len(cs) >= SAME_ANSWER_CARDS and len({c["answer"] for c in cs}) == 1)
    return {"degraded sessions or v3 failed": [d for d in sessions if not (d.get("linker") or {}).get("degraded")
                                               and suggested_event(d)["review"]["v3"] == "ok"],
            "teachers not sure on more than 30%": [d for d in sessions if d["participant"] not in unsure],
            "fast or identical answers": [d for d in sessions if not careless(d)]}


def analyse_review(sessions: list[dict], codes: Path | None) -> dict:
    done = [d for d in sessions if d.get("finished")]
    sheets = coded(codes, sessions, REVIEW_SHEETS) if codes else {}    # first: conversation() reads its codes
    overrides = Counter("put on the list" if c["on_list"] else "taken off" for d in sessions for c in cards(d) if c["override"])
    people = len({d["participant"] for d in sessions})
    return limit(sessions, {
        "reviews completed": len(sessions), "of which finished": len(done), "participants": people,
        f"feasibility study (fewer than {MIN_PEOPLE} participants)": people < MIN_PEOPLE,
        "B1 PRIMARY decision": decision(sessions),
        "A5 answers": review_shares(sessions), "A5 position and rank": review_position(sessions),
        "A5 answer times": answer_times(sessions), "A5 time per phase": phase_times(sessions),
        "A5 overrides": dict(overrides),
        "A5 conversation": conversation(done, codes), "A5 not sure, offered again at Finish": not_sure_at_finish(done),
        "2.2 removed after the review": removals_after_review(done),
        "2.4 text changes": text_changes(done), "2.5 skills from accepted changes": from_changes(done),
        "2.6 page length": page_length(done), "2.7 SUS and statements": sus(done),
        "2.8 expected vs final": {"expected_lines_per_session": spread([len(expected(d)) for d in sessions]), **sheets},
        "A10 own list in the conversation": own_list(done),
        "A9 first-turn rejections found again in the chat (descriptive)": refound_in_chat(done),
        "2.9 cost and time": cost_time(done),
        "2.10 degraded and failed": {**degraded(sessions),
                                     "v3": dict(Counter(suggested_event(d)["review"]["v3"] for d in sessions)),
                                     "replies flagged by the grounding check": sum(
                                         bool(m.get("grounding_issues")) for d in sessions for m in d["chat"])},
        "A7 sensitivity, without": {k: {"left out": [d["_file"] for d in sessions if d not in ss],
                                        **(limit(ss, review_shares(ss)) if ss else {})}
                                    for k, ss in sensitivity_sets(sessions).items()},
    })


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
    # files, not codes: the codes are private and stay out of the repo, the output and the shell's history
    codes_of = lambda path: Path(path).read_text(encoding="utf-8").split()  # noqa: E731
    ap.add_argument("--invited", type=codes_of, default=[], help="file of the invited participants' codes (review design)")
    ap.add_argument("--pilot", type=codes_of, default=[], help="file of the pilot participants' codes: never counted (review design)")
    a = ap.parse_args()
    files = sorted(Path(a.sessions).glob("*.json"))
    sessions = []
    for p in files:
        d = json.loads(p.read_text(encoding="utf-8"))
        sessions.append({**d, "_file": p.name})
    if not (a.since and a.until):
        print("note: study window not set (plan amendment pending): rule 1 not applied", file=sys.stderr)
    codes, releases = Path(a.codes) if a.codes else None, tuple(a.release or RELEASES)
    if any(d.get("design") == "review" for d in sessions):
        if not a.invited:
            print("note: no --invited file: rule 3b not applied", file=sys.stderr)
        included, flow = select_review(sessions, a.since, a.until, releases, set(a.team), set(a.invited), set(a.pilot))
        result = analyse_review(included, codes)
    else:
        included, flow = select(sessions, a.since, a.until, releases, set(a.team))
        result = analyse(included, codes)
    out = {"plan": "docs/study_analysis_plan.md", "files": len(files),
           "settings": {"since": a.since, "until": a.until, "releases": list(releases), "team_codes": len(a.team),
                        "invited_codes": len(a.invited), "pilot_codes": len(a.pilot)},
           "1 exclusions": flow, **result}
    text = json.dumps(out, indent=1, ensure_ascii=False, default=str)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
