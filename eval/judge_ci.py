"""The judge regression check for CI (docs/eval_ci_rule.md).

The judge only, as production runs it (suggest_skills, its prompt and batch size), on the
cached candidates of 1 Dec (results/2026-12-01_judge_batch_candidates.json) for 2 dev courses
(pages in tests/fixtures/courses/), scored with the author's labels. Needs DEEPSEEK_API_KEY.

    python eval/judge_ci.py [--out result.json]     # exit 1 if the rule fails
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))

from score_judge_batch import PRICES, cost  # noqa: E402
from score_profiles import VERDICTS, read_labels  # noqa: E402

from esco_agent import usage  # noqa: E402
from esco_agent.suggest import load_sections, suggest_skills  # noqa: E402

RES = ROOT / "results"
COURSES = ("molecular-cell-biology-labs", "tourism-economics")
PAGES = ROOT / "tests" / "fixtures" / "courses"
CANDIDATES = RES / "2026-12-01_judge_batch_candidates.json"
LABELS = (RES / "2026-11-26_labels_human.csv", RES / "2026-11-27_replay_new_unlabelled_v3.csv",
          RES / "2026-12-01_judge_batch_unlabelled.csv", RES / "2026-12-01_judge_prompt_unlabelled.csv")
# docs/eval_ci_rule.md (bd748ad), summed over the 2 courses
RIGHT_MIN, WRONG_OR_UNLABELLED_MAX = 32, 4
BALANCE = "DeepSeek balance exhausted: top up or replace the key; not a regression."


def balance_exhausted(exc: BaseException | None) -> bool:
    """DeepSeek's 402 "Insufficient Balance" (api-docs.deepseek.com/quick_start/error_codes),
    however deep in the exception chain."""
    while exc is not None:
        if getattr(exc, "status_code", None) == 402 or "insufficient balance" in str(exc).lower():
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def verdict(total: dict) -> tuple[bool, str]:
    doubtful = total["wrong"] + total["unlabelled"]
    ok = total["right"] >= RIGHT_MIN and doubtful <= WRONG_OR_UNLABELLED_MAX
    return ok, (f"{'PASS' if ok else 'FAIL'}: right {total['right']} (needs >= {RIGHT_MIN}), wrong or unlabelled "
                f"{doubtful} (needs <= {WRONG_OR_UNLABELLED_MAX}); docs/eval_ci_rule.md")


def course_name(course: str) -> str:
    """As in the 1 and 3 Dec runs (eval/judge_prompt.py): from the file name."""
    return course.replace("-", " ").title().replace(" And ", " and ")


async def judge_course(judge_llm, course: str, cands: list, labels: dict) -> dict:
    counter = usage.start()            # per task: each course counts its own calls
    t0 = time.monotonic()
    res = await suggest_skills(cands, judge_llm, load_sections(str(PAGES / f"{course}.json")),
                               course_name=course_name(course))
    n = dict.fromkeys((*VERDICTS, "unlabelled"), 0)
    by = {v: [] for v in ("wrong", "unlabelled")}
    for s in res["suggested"]:
        v = labels.get((course, s["id"]), "unlabelled")
        n[v] += 1
        if v in by:
            by[v].append(s["label"])
    return {"course": course, "candidates": len(cands), "suggested": len(res["suggested"]), **n,
            "wrong_skills": by["wrong"], "unlabelled_skills": by["unlabelled"],
            "seconds": round(time.monotonic() - t0, 1), "cost_usd": round(cost(counter), 5), **counter}


async def main() -> dict:
    from dotenv import load_dotenv

    from esco_agent.assistant import deepseek_models
    load_dotenv(ROOT / ".env")         # local runs; CI sets DEEPSEEK_API_KEY from its secret
    model, _, judge_llm = deepseek_models()
    cands = json.loads(CANDIDATES.read_text(encoding="utf-8"))["candidates"]
    labels = read_labels(*LABELS)
    per = await asyncio.gather(*(judge_course(judge_llm, c, cands[c], labels) for c in COURSES))
    total = {k: sum(p[k] for p in per) for k in (*VERDICTS, "unlabelled", "suggested")}
    total["cost_usd"] = round(sum(p["cost_usd"] for p in per), 5)
    return {"judge_model": model, "prices": PRICES, "courses": per, "total": total}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    a = ap.parse_args()
    try:
        out = asyncio.run(main())
    except Exception as exc:
        if balance_exhausted(exc):
            sys.exit(BALANCE)          # exit 1, with this message instead of a traceback
        raise
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    for c in out["courses"]:
        print(f"{c['course']}: right {c['right']}, borderline {c['borderline']}, wrong {c['wrong']} "
              f"{c['wrong_skills']}, unlabelled {c['unlabelled']} {c['unlabelled_skills']}")
    t = out["total"]
    print(f"total: right {t['right']}, borderline {t['borderline']}, wrong {t['wrong']}, unlabelled {t['unlabelled']}"
          f" of {t['suggested']} suggested; US$ {t['cost_usd']}")
    ok, line = verdict(t)
    print(line)
    sys.exit(0 if ok else 1)
