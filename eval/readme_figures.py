"""The README's figures from the 3 Dec final round, the audits, the 5 Dec overfitting check and the 7 Dec injection test, computed from the results files, and a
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
        "dev strict": f"strict precision {dev['precision_strict']:.3f} {ci(dev['precision_strict_ci95'])}",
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
    return out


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
