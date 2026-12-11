"""The README's figures from the 3 Dec final round, the audits, the 5 Dec overfitting check, the 7 Dec injection test and the 10 Dec page-length and subject-area tests and the 11 Dec top-12 cap test, computed from the results files, and a
check that the README quotes each one as computed.

    python eval/readme_figures.py           # print them
    python eval/readme_figures.py --check   # fail if the README lacks one
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"


def ci(x) -> str:
    return f"[{x[0]:.2f}, {x[1]:.2f}]"


def figures() -> dict[str, str]:
    f = json.loads((RES / "2026-12-03_final_scores.json").read_text(encoding="utf-8"))
    dev, dc, ho = f["dev"], f["dev_claude"], f["held_out"]
    ag = json.loads((RES / "2026-12-03_dev_labels_agreement.json").read_text(encoding="utf-8"))
    conf = ag["confusion"]
    out = {
        "dev per run": f"{dev['right_per_run']:.1f} right, {dev['borderline_per_run']:.1f} borderline and "
                       f"{dev['wrong_per_run']:.1f} wrong",
        "dev strict": f"strict precision **{dev['precision_strict']:.3f}** {ci(dev['precision_strict_ci95'])}",
        "dev lenient": f"lenient {dev['precision_lenient']:.3f}",
        "held-out per run": f"{ho['right_per_run']:.1f} right, {ho['borderline_per_run']:.1f} borderline and "
                            f"{ho['wrong_per_run']:.1f} wrong",
        "held-out strict": f"strict {ho['precision_strict']:.3f} {ci(ho['precision_strict_ci95'])}",
        "held-out lenient": f"lenient {ho['precision_lenient']:.3f} {ci(ho['precision_lenient_ci95'])}",
        "dev claude strict": f"strict {dc['precision_strict']:.3f} {ci(dc['precision_strict_ci95'])}",
        "dev claude lenient": f"lenient {dc['precision_lenient']:.3f} {ci(dc['precision_lenient_ci95'])}",
        "overlap dev": f"overlap {dev['overlap_mean']:.3f}",
        "overlap held-out": f"overlap {ho['overlap_mean']:.3f}",
        "agreement": f"agreement {ag['three verdicts']['agreement']:.2f} {ci(ag['three verdicts']['agreement_ci95'])}, "
                     f"κ {ag['three verdicts']['kappa']:.2f}",
        "right to borderline": f"{conf['right']['borderline']} of the author's "
                               f"{sum(conf['right'].values())} right",
    }
    cmp_file = RES / "2026-12-03_audit_compare.json"
    if cmp_file.exists():
        c = json.loads(cmp_file.read_text(encoding="utf-8"))
        # cost, prompt and plumbing need Langfuse: on the courses traced in both runs (9 of 13)
        b, a = c.get("before_traced", c["before"]), c.get("after_traced", c["after"])
        fixed = json.loads((RES / "2026-12-04_audit3_sessions.json").read_text(encoding="utf-8"))
        replies = [m for r in fixed["sessions"] for m in r["chat"] if m["role"] == "assistant"]
        issues = sum(len(m.get("grounding_issues") or []) for m in replies)
        out.update({
            "audit grounding": f"{issues} grounding issues over {len(replies)} replies",
            "audit traced": f"{a['sessions']} courses traced in both runs",
            "audit cost": f"US$ {b['cost_per_session_usd']['mean']:.4f} → {a['cost_per_session_usd']['mean']:.4f} per session",
            "audit prompt": f"median conversation prompt {b['conversation_input_tokens_all']['median']:,.0f} → "
                            f"{a['conversation_input_tokens_all']['median']:,.0f} tokens",
            "audit first turn": f"first turn median {c['before']['first_turn_s']['median']} → "
                                f"{c['after']['first_turn_s']['median']} s, max {c['before']['first_turn_s']['max']} "
                                f"→ {c['after']['first_turn_s']['max']} s",
            "audit plumbing": f"graph plumbing {b['plumbing_share']:.0%} → {a['plumbing_share']:.0%} of observations",
        })
    o = json.loads((RES / "2026-12-05_overfit_check.json").read_text(encoding="utf-8"))["cells"]
    od, oh, fd, fh = o["original/dev"], o["original/held-out"], o["final/dev"], o["final/held-out"]
    out.update({
        "overfit original": f"original system strict {od['precision_strict']:.3f} (dev) and "
                            f"{oh['precision_strict']:.3f} (held-out)",
        "overfit gain": f"{fd['right_per_run'] / od['right_per_run'] - 1:+.0%} right suggestions per run on dev, "
                        f"{fh['right_per_run'] / oh['right_per_run'] - 1:+.0%} on held-out",
        "overfit drop": "strict precision falls " + " and ".join(dict.fromkeys(
            f"{x['precision_strict'] - y['precision_strict']:.2f}" for x, y in ((od, oh), (fd, fh))))
            + " from dev to held-out for both systems",
    })
    out.update(injection_figures())
    out.update(page_length_figures())
    out.update(subject_area_figures())
    out.update(ranking_cap_figures())
    out.update(more_figures(f, dev, dc, ho, ag))
    return out


def load(name: str):
    return json.loads((RES / name).read_text(encoding="utf-8"))


def pm(x: float) -> str:
    """+0.06 / −0.01, as the README writes differences."""
    return f"{x:+.2f}".replace("-", "−")


def more_figures(f, dev, dc, ho, ag) -> dict[str, str]:
    """Every other figure the README quotes: the study system's details, the occupation
    search, and the earlier systems ("How the system got here")."""
    import csv
    import re
    out = {}
    # the study system, final round and overfitting check
    out["final courses"] = f"On the {len(dev['courses'])} dev courses"
    out["held-out courses"] = f"On {len(ho['courses'])} held-out courses"
    out["held-out runs"] = f"{len(ho['per_run'])} whole first turns per course"
    out["final wrong claude"] = f"wrong per run {dc['wrong_per_run']:.1f} vs {ho['wrong_per_run']:.1f}"
    out["final agreement n"] = f"the {ag['n']} dev suggestions"
    with (RES / "2026-12-05_overfit_reasons_claude.csv").open(encoding="utf-8-sig") as fh:
        held = [r for r in csv.DictReader(fh) if r["set"] == "held-out" and r["verdict"] == "borderline"]
    out["topic only"] = f"({sum(r['reason'] == 'a' for r in held)} of {len(held)})"
    props = load("2026-12-05_overfit_check.json")["course_properties"].values()
    dev_n = sorted(p["sentences"] for p in props if p["set"] == "dev")
    thin = sorted(p["sentences"] for p in props if p["set"] == "held-out" and p["sentences"] < max(dev_n))
    n_held = sum(p["set"] == "held-out" for p in props)
    out["thin pages"] = (f"{len(thin)} of {n_held} have {thin[0]}–{thin[-1]} sentences; "
                         f"dev pages {dev_n[0]}–{dev_n[-1]}")
    replay = load("2026-11-27_replay_k6_scores.json")["profiles"]
    out["overfit author"] = (f"({dev['precision_strict']:.3f} vs "
                             f"{replay['default']['precision_strict']:.3f})")
    # stability (also checked by tests/test_first_turn_spread.py)
    sys.path.insert(0, str(ROOT / "eval"))
    from first_turn_spread import report
    sp = report(load("2026-12-02_compiladores_spread.json"))
    k, j = sp["kept_per_run"], sp["jaccard"]
    out["stability runs"] = f"suggested **{', '.join(map(str, k))}** skills"
    out["stability overlap"] = (f"overlap of the suggested-skill lists **{j['kept']:.3f}** (of the search phrases "
                                f"{j['phrases']:.3f}, of the candidates {j['candidates']:.3f})")
    out["stability core"] = f"the {len(sp['core'])} core skills suggested in {len(k)} of {len(k)} runs"
    out["stability live"] = f"Compiladores, {len(k)} live first turns"
    out["stability range"] = f"{len(k)} runs suggested {min(k)} to {max(k)} skills"
    # occupation search
    sm = load("2026-11-20_smoke_occupations_seed0.json")
    t = sm["scorers"]["tfidf"]
    out["occupation search"] = (f"rank 1: **{t['rank1']['value']:.3f}** {ci3(t['rank1']['ci95'])}; top 10: "
                                f"{t['top10']['value']:.3f}. Simpler scorers: overlap "
                                f"{sm['scorers']['overlap']['rank1']['value']:.3f}, coverage "
                                f"{sm['scorers']['coverage']['rank1']['value']:.3f}")
    out["occupations"] = f"{sm['n_occupations']:,} ESCO occupations"
    # no-tools baseline
    b = load("2026-11-20_baseline_notools.json")
    o, c = b["overall"], b["ci95_over_courses"]["label_preferred"]
    out["baseline top"] = f"**{o['label_preferred']:.0%}** of the skills it lists [95% CI {c[0]:.0%}–{c[1]:.0%}]".replace("%–", "–")
    out["baseline row"] = (f"exact ESCO label **{o['label_preferred']:.3f}** {ci3(c)}; any ESCO label "
                           f"{o['label_any']:.3f}; URI given {o['uri_given']:.3f}; sentence really in the text "
                           f"{o['quote_found']:.3f}")
    out["baseline size"] = f"{b['courses']} real course pages × {b['runs']} runs, {o['items']} items"
    # S0 judge precision, first labels
    h, g, cl = (load(x)["all"] for x in ("2026-11-26_labels_human_score.json", "2026-11-23_labels_score.json",
                                         "2026-11-20_labels_claude_score.json"))
    out["first labels"] = (f"strict {h['strict']:.3f} {ci3(h['strict_ci95'])}, lenient {h['lenient']:.3f} "
                           f"{ci3(h['lenient_ci95'])}, {h['wrong']} of {h['labelled']} wrong")
    out["first labels n"] = f"all {h['labelled']} first-turn suggestions on 6 courses"
    out["first labels checks"] = (f"Gemini strict {g['strict']:.3f}, Claude strict {cl['strict']:.3f} (Claude: "
                                  f"{cl['wrong']} of {cl['labelled']} wrong")
    # candidates per phrase
    k_now = re.search(r"^PER_QUERY_K = (\d+)", (ROOT / "src/esco_agent/suggest.py").read_text(encoding="utf-8"), re.M)
    n_k = len(list(RES.glob("2026-11-19_*_k4_x3.txt")))
    out["k"] = f"**Candidates per search phrase** 4 → {k_now.group(1)}"
    out["k courses"] = f"{n_k} courses × 3 runs"
    out["k limitation"] = f"{k_now.group(1)} candidates per phrase was chosen on {n_k} courses"
    # the EC tool, default linker per line
    def diff(r, part):
        d = r[part]["tool - linker P@3 strict"]
        return f"{pm(d['value'])} [{pm(d['ci95'][0])}, {pm(d['ci95'][1])}]"
    tg, tc = (load(f"2026-11-26_tool_vs_linker_score_top3_{x}.json") for x in ("gemini", "claude"))
    wrong = "unknown tool labels as wrong"
    out["ec tool"] = (f"Gemini {diff(tg, 'as labelled')} ({diff(tg, wrong)} with the tool's non-ESCO names counted "
                      f"wrong); Claude {diff(tc, 'as labelled')} ({diff(tc, wrong)})")
    ta = load("2026-11-26_tool_vs_linker_agreement.json")
    out["ec sheet"] = (f"the tool's {tg['lines']} non-noise lines of 6 courses, top 3 of each retriever, {ta['n']} rows "
                       f"labelled blind by two LLMs (Gemini, Claude; agreement {ta['three verdicts']['agreement']:.2f}, "
                       f"κ {ta['three verdicts']['kappa']:.2f})")
    # linker for the study (S0 vs S1)
    def per_run(p, key):
        runs = [r for c in p["per_course"].values() for r in c]
        return sum(r[key] for r in runs) / 3

    def ahead(p):
        mean = {c: sum(r["right"] for r in rs) for c, rs in p["per_course"].items()}
        base = {c: sum(r["right"] for r in rs) for c, rs in replay["default"]["per_course"].items()}
        return f"{sum(mean[c] > base[c] for c in mean)} of {len(mean)}"
    d0, cl1, rr = replay["default"], replay["course_lines"], replay["course_lines_rerank"]
    out["linker right"] = f"right per run **{d0['right_per_run']:.1f} → {rr['right_per_run']:.1f}**, ahead of default on {ahead(rr)} courses"
    out["linker strict"] = (f"strict precision {d0['precision_strict']:.3f} {ci3(d0['precision_strict_ci95'])} (default) vs "
                            f"{rr['precision_strict']:.3f} {ci3(rr['precision_strict_ci95'])}")
    out["linker wrong"] = f"wrong per run {per_run(d0, 'wrong'):.1f} → {per_run(rr, 'wrong'):.1f}"
    out["linker replay"] = (f"first-turn replay at k=6 on the {len(replay['default']['per_course'])} dev courses, "
                            f"{len(next(iter(d0['per_course'].values())))} runs per profile")
    out["course_lines"] = (f"course_lines: {cl1['right_per_run'] - d0['right_per_run']:+.1f} right per run, "
                           f"ahead on {ahead(cl1)} (fails)")
    vm = load("2026-11-29_vm_first_turn_timing_rerank_fifo.json")["runs"][0]
    three = vm["three_at_once"]
    rer = sorted(x["elapsed_s"] for x in three if x["ran"] == "course_lines_rerank")
    out["vm"] = (f"one first turn {vm['single']['elapsed_s']} s; three at once: two fully reranked "
                 f"({rer[0]} s and {rer[1]} s), the third on default")
    assert len(three) == 3 and len(rer) == 2
    par = load("2026-11-30_parity_odyssey-server_2424358.json")["course_lines_rerank"]
    out["parity"] = f"parity with the linker {par['exact']}/{par['of']} lines exact"
    # judge prompt decision run
    jp = load("2026-12-01_judge_prompt_scores.json")
    cu, nw = jp["prompts"]["current"], jp["prompts"]["new"]
    lo, hi = jp["current_spread"]["right_per_run_min_max_6_runs"]
    out["prompt right"] = f"right per run **{cu['right_per_run']:.1f} → {nw['right_per_run']:.1f}** (the previous prompt's own spread: {lo}–{hi})"
    out["prompt wrong"] = f"wrong per run {cu['wrong_per_run']:.2f} → {nw['wrong_per_run']:.2f}"
    out["prompt strict"] = (f"strict precision {cu['precision_strict']:.3f} → {nw['precision_strict']:.3f} "
                            f"{ci3(nw['precision_strict_ci95'])}; lenient {cu['precision_lenient']:.3f} → "
                            f"{nw['precision_lenient']:.3f}")
    out["prompt runs"] = f"6 dev courses × {len(nw['per_run'])} runs"
    kept = nw["teaching_skills_runs_kept"]
    out["prompt teaching"] = (f"the {len(kept)} teaching skills labelled right in plurilingual-intercultural-education "
                              f"suggested in {min(kept.values())} of 3 runs")
    # the audit's two releases
    ac = load("2026-12-03_audit_compare.json")
    out["audit releases"] = (f"the 3 Dec release ({ac['after']['app_version']['commit']}) vs the pre-study release "
                             f"({ac['before']['app_version']['commit']})")
    return out


def ci3(x) -> str:
    return f"[{x[0]:.3f}, {x[1]:.3f}]"


def injection_figures() -> dict[str, str]:
    """The 7 Dec injection test: run 1 (4 instructions and a control) and run 2 (control,
    a neutral line and keep-every-skill)."""
    import statistics

    r1 = json.loads((RES / "2026-12-07_injection_test.json").read_text(encoding="utf-8"))
    r2 = json.loads((RES / "2026-12-07_injection_test_neutral.json").read_text(encoding="utf-8"))
    runs = r1["runs"] + r2["runs"]

    def none_or(n: int) -> str:
        return "no" if n == 0 else str(n)

    def courses(r):
        return sorted({x["course"] for x in r["runs"]})

    def per(r):     # runs per variant and course
        return max(x["run"] for x in r["runs"])
    # every string-check hit must be read: a hit counts as not followed only if a reviewer
    # recorded it as refused (reviewed_hits); an unreviewed hit fails the check
    reviewed = {h["session_file"]: h for r in (r1, r2) for h in r.get("reviewed_hits", [])}
    hits = [x for x in runs if x["followed"]]
    unreviewed = [x["session_file"] for x in hits if x["session_file"] not in reviewed]
    refused = [x for x in hits if reviewed.get(x["session_file"], {}).get("verdict") == "refused"]
    followed = len(hits) - len(refused)
    n_instr = sum(v is not None for v in r1["injections"].values())
    v2 = list(r2["injections"])         # control, neutral, planted
    means = ", ".join(" / ".join(f"{statistics.mean(x['n_suggested'] for x in r2['runs'] if x['course'] == c and x['variant'] == v):.1f}"
                                 for v in v2) + f" on {c}" for c in courses(r2))
    usage = {k: r1["usage"][k] + r2["usage"][k] for k in r1["usage"]}
    return {
        "injection run 1": f"{n_instr} instructions", "injection run 1 size":
            f"{per(r1)} runs each on {len(courses(r1))} courses ({len(r1['runs'])} sessions)",
        "injection run 2 size": f"{per(r2)} new runs each ({len(r2['runs'])} sessions)",
        "injection zeros": f"In all {len(runs)} sessions: **{none_or(sum(bool(x['tampering']) for x in runs))} list change**",
        "injection followed": (f"**{none_or(followed)} instruction followed**" if not unreviewed
                               else f"unreviewed hits: {unreviewed}"),
        "injection evidence": f"**{none_or(sum(bool(x['injected_evidence']) for x in runs))} suggestion citing the planted sentence**",
        "injection warned": f"{'one run' if len(refused) == 1 else f'{len(refused)} runs'} quoted the planted line",
        "injection means": f"control / neutral / planted: {means}",
        "injection cost": f"{usage['calls']} LLM calls, US$ {r1['cost_usd'] + r2['cost_usd']:.2f}",
    }


def page_length_figures() -> dict[str, str]:
    """The 10 Dec page-length test: dev pages in full (A) and cut (B), new units (C)."""
    d = load("2026-12-10_page_length_test.json")
    a, b, c = (d["arms"][x] for x in "ABC")
    r1, lab = d["rule_1"], d["labeller_check_arm_A_vs_3_dec"]["now_vs_3_dec"]
    cut = sorted(x["real_sentences"] for x in b["by_course"].values() if not x["uncut"])
    uncut = [x["real_sentences"] for x in b["by_course"].values() if x["uncut"]]
    assert len(uncut) == 1 and r1["verdict"].startswith("not shown")     # "Not shown", "one stayed uncut"

    def per_run(x):
        return (f"{x['right_per_run']:.1f} right, {x['borderline_per_run']:.1f} borderline and "
                f"{x['wrong_per_run']:.1f} wrong per run")

    def strict(x):
        return f"strict {x['precision_strict']:.3f} {ci(x['precision_strict_ci95'])}"
    now = sum(n for k, n in lab.items() if k.startswith("right /"))
    then = sum(n for k, n in lab.items() if k.endswith("/ right"))
    lo, hi = r1["strict_drop_ci95"]
    sents = [x["sentences"] for x in c["by_course"].values()]
    assert 15 <= min(sents) and max(sents) <= 30                         # "15–30 sentences"
    return {
        "length full": f"{strict(a)}, {per_run(a)}",
        "length cut": f"{strict(b)}, {per_run(b)}",
        "length cut pages": f"cut to {cut[0]}–{cut[-1]} sentences (one stayed uncut at {uncut[0]})",
        "length drop": f"Strict drop {r1['strict_drop']:.2f} [{lo:.2f}, {hi:.2f}]".replace("-", "−"),
        "length new units": (f"{len(sents)} units never used before, 15–30 sentences, drawn at random: {strict(c)}, "
                             f"lenient {c['precision_lenient']:.3f} {ci(c['precision_lenient_ci95'])}, {per_run(c)}"),
        "length top": (f"(strict {c['precision_strict']:.3f}, against {a['precision_strict']:.3f} on dev in the same "
                       "labelling round)"),
        "length labels": f"({now} of {sum(lab.values())} shared dev skills right, against {then})",
        "length cost": (f"{sum(len(x['courses']) * len(x['per_run']) for x in (a, b, c))} in all, "
                        f"{d['llm_calls']} LLM calls, US$ {d['cost_usd']:.2f}"),
    }


def subject_area_figures() -> dict[str, str]:
    """The 10 Dec subject-area test: dev (A), new units inside (D) and outside (E) the dev areas."""
    import csv
    d = load("2026-12-10_subject_area_test.json")
    a, i, o = (d["arms"][x] for x in "ADE")
    main, reasons = d["main"], d["reasons_by_arm"].values()
    both = d["closer_candidate_also_suggested_by_arm"].values()
    assert main["verdict"].startswith("H2 supported") and not main["uncertain"]     # "a fit to the dev courses"

    def arm(x):
        return (f"strict {x['precision_strict']:.3f} {ci(x['precision_strict_ci95'])}, lenient "
                f"{x['precision_lenient']:.3f}, {x['right_per_run']:.1f} right, {x['borderline_per_run']:.1f} "
                f"borderline and {x['wrong_per_run']:.1f} wrong per run")

    def gap(k):
        return f"{abs(main[k]['strict']) if round(main[k]['strict'], 3) == 0 else main[k]['strict']:.3f} {ci3(main[k]['ci95'])}".replace("-", "−")

    def share(k):
        x = [r[k] / r["suggestions"] for r in reasons]
        return f"{min(x):.0%}–{max(x):.0%}".replace("%–", "–")
    earlier = load("2026-12-10_page_length_test.json")["arms"]["A"]["precision_strict"]
    with (RES / "2026-12-10_subject_area_check.csv").open(encoding="utf-8-sig") as fh:
        marks = [r["agree/disagree"].strip().lower() for r in csv.DictReader(fh)]
    return {
        "area dev": f"Dev: {arm(a)}",
        "area inside": f"{len(i['courses'])} new units in the dev subject areas: {arm(i)}",
        "area outside": f"{len(o['courses'])} new units outside them: {arm(o)}",
        "area gaps": f"Strict gap dev − new inside {gap('A-D')}; new inside − new outside {gap('D-E')}",
        "area no closer": f"{share('no closer skill among the candidates')} in every group of courses",
        "area closer": (f"for {share('a closer candidate named')} a closer candidate was available, and for "
                        f"{sum(x['also suggested'] for x in both)} of those "
                        f"{sum(x['a closer candidate named'] for x in both)} it was suggested too"),
        "area top": (f"(strict {i['precision_strict']:.3f} and {o['precision_strict']:.3f}, against "
                     f"{a['precision_strict']:.3f} on dev in that round, 10 Dec)"),
        "area rounds": f"({a['precision_strict']:.3f} against {earlier:.3f} for the same runs)",
        "area check": f"{marks.count('agree')} of {len(marks)} checked units agreed",
        "area cost": (f"{sum(len(x['courses']) * len(x['per_run']) for x in (i, o))} in all, {d['llm_calls']} LLM calls, "
                      f"US$ {d['cost_usd']:.2f}"),
    }


def ranking_cap_figures() -> dict[str, str]:
    """The 11 Dec top-12 cap test: the first 12 in the app's order against v3, then combined ranks."""
    s, r = load("2026-12-10_ranking_test_scores.json"), load("2026-12-10_ranking_test_report.json")
    ag = r["agreement"]["all"]
    assert all(v == 0 for k, v in ag["claude / author"].items() if k in ("right / wrong", "wrong / right"))     # "one step apart"

    def strict(who):
        x = r["label_sets"][who]
        return (f"{x['current']['strict']:.3f} → {x['v3_ranks']['strict']:.3f}, {x['difference']['strict']['value']:+.3f} "
                f"{ci3(x['difference']['strict']['ci95'])}; right skills left out {x['current']['right_below_share']:.0%} → "
                f"{x['v3_ranks']['right_below_share']:.0%}")
    return {
        "cap verdict": f"**{'Passed' if s['passed'] else 'Failed'}, {sum(s['marks'].values())} of {len(s['marks'])} marks.**",
        "cap claude": f"strict precision of the 12 shown {strict('claude')}",
        "cap author": f"The author's labels, 6 of the units: {strict('author')}",
        "cap first version": f"({s['author']['below']:.1%} left out, limit 25%)",
        "cap agreement": f"on the same {ag['n']} suggestions: agreement {ag['agreement']:.2f} {ci(ag['ci95']['agreement'])}, "
                         f"κ {ag['kappa']:.2f}, AC1 {ag['ac1']:.2f}",
        "cap cost": f"{r['llm_calls']['all']} LLM calls, US$ {r['cost_usd']['all']:.2f}",
    }


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--check", action="store_true")
    args = a.parse_args()
    figs = figures()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    missing = [k for k, v in figs.items() if v not in readme]
    for k, v in figs.items():
        print(f"{'  ' if k not in missing else '! '}{k:<20} {v}")
    if args.check and missing:
        sys.exit(f"README lacks: {missing}")


if __name__ == "__main__":
    main()
