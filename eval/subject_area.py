"""Subject-area test: the ISCED-F field of each unit (docs/subject_area_rule.md).

    python eval/subject_area.py estimate --export ~/Pof/dpuc.jsonl   # units and cost, no calls
    python eval/subject_area.py classify --export ~/Pof/dpuc.jsonl   # one call per unit
    python eval/subject_area.py sheet --export ~/Pof/dpuc.jsonl      # 30 units to check by hand
    python eval/subject_area.py draw --export ~/Pof/dpuc.jsonl       # the pages of arms D and E

The model sees the outcomes and contents only: no course name, code or purpose.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "eval")]
import audit  # noqa: E402
import page_length as pl  # noqa: E402

SEED = 20261211
PROMPT = ROOT / "eval" / "subject_area.prompt.md"
OUT = ROOT / "results" / "2026-12-10_subject_area_fields.json"
SHEET = ROOT / "results" / "2026-12-10_subject_area_check.csv"
PAGES = ROOT / "results" / "2026-12-10_subject_area_pages.json"
N_DEV, N_OTHER = 10, 20
PER_AREA, N_E = 2, 12
DROPPED = {"41846"}         # its text names a teacher
AT_ONCE = 8


def fields() -> dict:
    """The codes and names listed in the prompt."""
    return dict(re.findall(r"^(\d{4}) (.+)$", PROMPT.read_text(encoding="utf-8"), re.M))


def texts(export: Path) -> dict:
    """key -> {"group", "name", "sections"}: dev, held-out, arm C, then the unused units."""
    arm_c = [p for p in json.loads(pl.PAGES.read_text(encoding="utf-8"))["pages"] if p["arm"] == "C"]
    out = {}
    for c in audit.DEV + audit.TEST_COURSES:
        group, folder = ("dev", ROOT / "courses") if c in audit.DEV else ("held-out", audit.TEST)
        out[c] = {"group": group, "name": audit.title(c),
                  "sections": json.loads((folder / f"{c}.json").read_text(encoding="utf-8"))}
    for p in arm_c:
        out[p["course"]] = {"group": "arm C", "name": p["title"], "sections": p["sections"]}
    for u in pl.units(export, pl.USED | DROPPED | {p["course"] for p in arm_c}):
        if len(pl.real(u["sections"])) in pl.LENGTHS:
            out[u["cod_uc"]] = {"group": "unused", "name": u["name"], "sections": u["sections"]}
    return out


def message(sections: dict) -> str:
    return "\n\n".join(f"{name}:\n{text}" for name, text in sections.items())


def field_of(reply: str) -> str | None:
    """The code the model answered, or None if it isn't one of the listed fields."""
    try:
        code = json.loads(reply)["field"]
    except (ValueError, KeyError, TypeError):
        return None
    return code if isinstance(code, str) and code in fields() else None


async def classify(export: Path) -> None:
    """One answer per unit; an invalid one is asked once more. Answers already saved are kept."""
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from esco_agent import llm_calls, usage
    from esco_agent.assistant import deepseek_models
    model, _, llm = deepseek_models()
    prompt, todo, gate = PROMPT.read_text(encoding="utf-8"), texts(export), asyncio.Semaphore(AT_ONCE)
    sha = hashlib.sha256(prompt.encode()).hexdigest()
    saved = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"units": {}, "cost_usd": 0, "calls": 0}
    assert saved.get("prompt_sha256", sha) == sha, "the saved answers come from another prompt"
    done = saved["units"]

    async def one(key: str, unit: dict) -> None:
        async with gate:
            for _ in range(2):
                counter, at = usage.start(), datetime.now(timezone.utc)
                reply = await llm_calls.call(llm, [("system", prompt), ("user", message(unit["sections"]))], "field")
                saved["cost_usd"] += pl.cost_usd(counter, at)
                saved["calls"] += counter["calls"]
                code = field_of(reply.content)
                if code:
                    done[key] = {"group": unit["group"], "field": code}
                    return
            print(f"{key}: no valid field, {reply.content[:80]!r}", flush=True)

    results = await asyncio.gather(*(one(k, u) for k, u in todo.items() if k not in done), return_exceptions=True)
    errors = [r for r in results if r]
    OUT.write_text(json.dumps({**saved, "model": model, "temperature": 0, "prompt": PROMPT.name, "prompt_sha256": sha,
                               "units": {k: done[k] for k in todo if k in done}}, indent=1) + "\n", encoding="utf-8")
    print(f"{len(done)} of {len(todo)} classified, {saved['calls']} calls, US$ {saved['cost_usd']:.3f}")
    if errors:
        sys.exit(f"{len(errors)} calls failed, first: {errors[0]!r}. Run again for the rest.")


def narrow(code: str) -> str:
    """ISCED-F's narrow field: the first 3 digits of a detailed one."""
    return code[:3]


def dev_areas(units: dict) -> list[str]:
    return sorted({narrow(u["field"]) for u in units.values() if u["group"] == "dev"})


def pick(units: dict) -> list[str]:
    """10 unused units in the dev areas, taking turns between the areas, and 20 others."""
    rng = random.Random(f"{SEED}:check")
    dev = dev_areas(units)
    unused = sorted(k for k, u in units.items() if u["group"] == "unused")
    rng.shuffle(unused)
    queues = [[k for k in unused if narrow(units[k]["field"]) == a] for a in dev]
    inside = [q[i] for i in range(N_DEV) for q in queues if i < len(q)][:N_DEV]
    chosen = inside + [k for k in unused if narrow(units[k]["field"]) not in dev][:N_OTHER]
    rng.shuffle(chosen)
    return chosen


def sheet(export: Path) -> None:
    if SHEET.exists():
        sys.exit(f"{SHEET} exists")
    units, names, all_texts = json.loads(OUT.read_text(encoding="utf-8"))["units"], fields(), texts(export)
    if set(units) != set(all_texts):
        sys.exit("not every unit is classified")
    with open(SHEET, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["cod_uc", "name", "outcomes and contents", "field", "field name", "agree/disagree", "better field", "note"])
        for k in pick(units):
            code = units[k]["field"]
            w.writerow([k, all_texts[k]["name"], message(all_texts[k]["sections"]), code, names[code], "", "", ""])
    for k, u in units.items():
        if u["group"] != "unused":
            print(f"{u['group']:9}{k[:50]:52}{u['field']} {names[u['field']]}")


def draw(units: dict) -> dict:
    """Arm -> codes, by the steps in docs/subject_area_rule.md."""
    dev = dev_areas(units)
    pool = {k: narrow(u["field"]) for k, u in sorted(units.items()) if u["group"] == "unused"}
    return {"D": [k for a in dev for k in random.Random(f"{SEED}:D:{a}").sample(
                [k for k in pool if pool[k] == a], PER_AREA)],
            "E": random.Random(f"{SEED}:E").sample([k for k in pool if pool[k] not in dev], N_E)}


def save_pages(export: Path) -> None:
    if PAGES.exists():
        sys.exit(f"{PAGES} exists")
    with open(SHEET, newline="", encoding="utf-8-sig") as f:
        answers = [r["agree/disagree"] for r in csv.DictReader(f)]
    if answers != ["agree"] * (N_DEV + N_OTHER):
        sys.exit("the check sheet isn't all agreed: units marked disagree must leave the pool first")
    units, names, every = json.loads(OUT.read_text(encoding="utf-8"))["units"], fields(), texts(export)
    pages = []
    for arm, codes in draw(units).items():
        for i, k in enumerate(codes):
            sections, field = every[k]["sections"], units[k]["field"]
            title = every[k]["name"].title()
            assert pl.intake(title, sections) == sections, k          # the app uses exactly this text
            pages.append({"arm": arm, "course": k, "title": title, "language": "pt" if i % 2 == 0 else "en",
                          "field": field, "field_name": names[field], "sentences": len(pl.numbered_sentences(sections)),
                          "real_sentences": len(pl.real(sections)), "sections": sections})
            print(f"{arm} {k} {title[:60]:60} {field} {names[field][:48]:48} {pages[-1]['real_sentences']}")
    PAGES.write_text(json.dumps({"seed": SEED, "pages": pages}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def estimate(export: Path) -> None:
    from collections import Counter
    from esco_agent.tracing import PEAK_PRICES
    every = texts(export)
    system, chars = len(PROMPT.read_text(encoding="utf-8")), sum(len(message(u["sections"])) for u in every.values())
    fixed, own, out = system * len(every) / 3.5, chars / 3.5, 15 * len(every)     # 3.5 characters a token, rounded up
    print(Counter(u["group"] for u in every.values()), f"{system} prompt characters, {chars / len(every):.0f} per unit")
    for name, rate in (("no cache", PEAK_PRICES["input"]), ("prompt cached", PEAK_PRICES["input_cached_tokens"])):
        peak = (fixed * rate + own * PEAK_PRICES["input"] + out * PEAK_PRICES["output"]) / 1e6
        print(f"{name}: US$ {peak / 2:.2f} off-peak, {peak:.2f} at peak ({(fixed + own) / 1e6:.2f}M input tokens)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("estimate", "classify", "sheet", "draw"))
    ap.add_argument("--export", type=Path, required=True)
    a = ap.parse_args()
    if a.step == "classify":
        asyncio.run(classify(a.export))
    else:
        {"estimate": estimate, "sheet": sheet, "draw": save_pages}[a.step](a.export)
