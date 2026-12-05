"""The README's figures from the 3 Dec final round, the audits and the 5 Dec overfitting check, computed from the results files, and a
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
    return out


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
