"""Conversation-prompt inventory (3 Dec 2026), analysis only: tokens per section and rule of
the conversation's system prompt (assistant.SYSTEM), the tool definitions sent with every
conversation call (assistant.TOOLS), CURRENT STATE for a small, a medium and a large list,
and the judge prompt's sections (suggest.SUGGEST_PROMPT; reported, not to be changed).

Tokens: the DeepSeek-V3 tokenizer (deepseek-ai/DeepSeek-V3 tokenizer.json, the family of
deepseek-chat), on the text alone: the chat template adds a few tokens per message.
CURRENT STATE: first-turn lists of the held-out replay (results/2026-12-03_heldout_replay.json),
all undecided, Portuguese names and definitions, as render_state shows them.

    python eval/prompt_inventory.py --tokenizer <dir with tokenizer.json> \\
        --out results/2026-12-03_prompt_inventory.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def sections(system: str) -> list[tuple[str, str]]:
    """The system prompt as (name, text): intro, each sentence of the language paragraph,
    the rules header, each rule, the CURRENT STATE header."""
    head, rules = system.split("\nRules:\n", 1)
    rules, state = rules.split("\nCURRENT STATE\n", 1)
    intro, language = head.strip().split("\n\n", 1)
    out = [("intro", intro)]
    for i, s in enumerate(re.split(r"(?<=[.)])\s+(?=[A-Z])", language.strip()), 1):
        out.append((f"language.{i}", s))
    out.append(("rules header", "Rules:"))
    for i, r in enumerate(x for x in rules.strip().split("\n") if x.strip()):
        out.append((f"rule {i + 1}", r))
    out.append(("state header", "CURRENT STATE\n" + state))
    return out


def judge_sections(prompt: str) -> list[tuple[str, str]]:
    parts = [("intro", prompt.split("Course: ")[0]),
             ("course name", "Course: {course_name}\n\n"),
             ("course sentences", prompt.split("Course sentences")[1].split("Candidate skills")[0]),
             ("candidates", prompt.split("Candidate skills")[1].split("For EVERY")[0])]
    rules = "For EVERY" + prompt.split("For EVERY")[1].split("Reply with JSON")[0]
    for i, r in enumerate(re.split(r"\n(?=- )", rules)):
        parts.append(("verdict header" if i == 0 else f"rule {i}", r))
    parts.append(("reply format", "Reply with JSON" + prompt.split("Reply with JSON")[1]))
    return parts


def main() -> None:
    import pandas as pd
    from tokenizers import Tokenizer

    from esco_agent.assistant import SYSTEM, TOOLS, render_state
    from esco_agent.suggest import SUGGEST_PROMPT
    a = argparse.ArgumentParser()
    a.add_argument("--tokenizer", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    args = a.parse_args()
    tok = Tokenizer.from_file(str(args.tokenizer / "tokenizer.json"))
    n = lambda t: len(tok.encode(t).ids)

    system = SYSTEM.format(language="European Portuguese", state="")
    parts = [{"part": k, "tokens": n(t), "text": t} for k, t in sections(system)]
    tools = [{"tool": t["function"]["name"], "tokens": n(json.dumps(t, ensure_ascii=False))} for t in TOOLS]

    skills = pd.read_parquet(ROOT / "data" / "skills.parquet")
    kind = dict(zip(skills["conceptUri"].str.rsplit("/", n=1).str[-1], skills["skillType"]))
    runs = json.loads((ROOT / "results" / "2026-12-03_heldout_replay.json").read_text(encoding="utf-8"))["runs"]
    first = {r["course"]: r for r in runs if r["run"] == 1}
    states = []
    for size, course in (("small", "metodologias-de-avaliacao-em-fisioterapia"),
                         ("medium", "legislacao-e-administracao-urbanistica"),
                         ("large", "energia-nos-edificios")):
        known = [{**s, "type": kind.get(s["id"], ""), "in_text": True, "status": "pending",
                  "origin": "search 'x'"} for s in first[course]["suggested"]]
        text = render_state(known, language="pt")
        states.append({"size": size, "course": course, "skills": len(known), "tokens": n(text),
                       "tokens_per_skill": round(n(text) / len(known), 1)})

    judge = [{"part": k, "tokens": n(t)} for k, t in judge_sections(SUGGEST_PROMPT)]
    out = {"tokenizer": "deepseek-ai/DeepSeek-V3", "system_tokens": n(system), "system": parts,
           "tools_tokens": sum(t["tokens"] for t in tools), "tools": tools, "current_state": states,
           "judge_prompt_tokens": n(SUGGEST_PROMPT), "judge_prompt": judge}
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"system prompt {out['system_tokens']} tokens (without CURRENT STATE)")
    for p in parts:
        print(f"  {p['part']:<14} {p['tokens']:>4}  {p['text'][:90]}")
    print(f"tools {out['tools_tokens']}:", {t['tool']: t['tokens'] for t in tools})
    print("CURRENT STATE:", states)
    print(f"judge prompt {out['judge_prompt_tokens']}:", {p['part']: p['tokens'] for p in judge})


if __name__ == "__main__":
    main()
