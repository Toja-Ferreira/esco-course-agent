"""The grounding check before and after PR #6, on every checked reply of saved sessions.

Offline, no LLM calls. The old checker is src/esco_agent/grounding.py at 050e660 (master
before PR #6), loaded from git; the new one is the working tree's. Both run on the same
state, rebuilt from each session file: the transcript, the final list and the skills' English
ESCO definitions (texts.parquet). Session files don't save definitions, offered skills or
occupations, so the counts are rebuilt-state counts, not the live ones; the comparison holds
because both checkers see the same state. As live, every reply after the first turn is
checked, with the messages before its turn as `earlier`.

Each quote flag gets a label: "app wording" (in the app's own wording, accepted since PR #6),
"quote pairing" (gone for the other reason, the pairing of straight quotes), "self-quote" (in
the assistant's earlier replies, which the check never accepts) or "not found" (in no
source: a misquote or an invented quote). Sessions in a private folder (default: pre-study,
which is not in the repo) are written as kind and label only: no file name, participant hash
or reply text.

    python eval/grounding_regression.py --out results/2026-12-07_grounding_regression.json
"""

from __future__ import annotations

import argparse
import glob
import json
import subprocess
import sys
import types
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
OLD = "050e660"
FOLDERS = ("results/pre-study", "results/injection-test")
PRIVATE = ("results/pre-study",)


def old_checker():
    src = subprocess.run(["git", "show", f"{OLD}:src/esco_agent/grounding.py"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    mod = types.ModuleType("grounding_old")
    exec(compile(src, f"{OLD}:grounding.py", "exec"), mod.__dict__)
    return mod


def english_definitions() -> dict[str, str]:
    import pandas as pd

    from esco_core.linker import data_dir
    t = pd.read_parquet(data_dir() / "texts.parquet", columns=["conceptUri", "language", "description"])
    t = t[t["language"] == "en"]
    return {u.rsplit("/", 1)[-1]: d or "" for u, d in zip(t["conceptUri"], t["description"])}


def turns(session: dict, definitions: dict[str, str]):
    """(turn index, reply, rebuilt state) for every turn after the first; the turn index is
    also `earlier`: the messages before the turn."""
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    a = session.get("agent") or {}
    tr = a.get("transcript") or []
    msgs = []
    for i, m in enumerate(tr):
        c = m["content"] if isinstance(m["content"], str) else ""
        msgs.append(HumanMessage(c) if m["role"] == "human" else
                    ToolMessage(c, tool_call_id=str(i), name=m.get("tool", "x")) if m["role"] == "tool"
                    else AIMessage(c))
    known = []
    for key in ("skills", "undecided", "rejected"):
        for k in a.get(key, []):
            i = k["uri"].rsplit("/", 1)[-1]
            known.append({**k, "id": i, "description": definitions.get(i, "")})
    humans = [i for i, m in enumerate(tr) if m["role"] == "human"]
    for h, nxt in zip(humans[1:], humans[2:] + [len(tr)]):
        reply = "\n\n".join(m["content"] for m in tr[h + 1:nxt] if m["role"] == "ai" and m["content"]) or "…"
        state = {"sections": a.get("course", {}), "messages": msgs[:nxt], "known": known, "offered": {},
                 "occupations": [], "text_changes": a.get("text_changes", []),
                 "language": a.get("language") or session["language"]}
        yield h, reply, state


def run(folders=FOLDERS, private=PRIVATE) -> dict:
    from esco_agent import grounding as new
    old, definitions = old_checker(), english_definitions()
    flags = {"old": Counter(), "new": Counter()}
    earlier_replies = {}            # flag -> the assistant's replies before its turn
    files = replies = 0
    live = Counter()
    for folder in folders:
        for f in sorted(glob.glob(str(ROOT / folder / "*.json"))):
            s = json.loads(Path(f).read_text(encoding="utf-8"))
            files += 1
            live[folder] += sum(1 for m in s["chat"] if m["role"] == "assistant" and m.get("grounding_issues"))
            for turn, reply, state in turns(s, definitions):
                replies += 1
                for name, mod in (("old", old), ("new", new)):
                    for i in mod.check_reply(reply, state, earlier=turn, course_name=s.get("course_name")):
                        key = (folder, Path(f).name, turn, i["kind"], i["text"])
                        flags[name][key] += 1
                        earlier_replies[key] = new._norm(" ".join(
                            m.content for m in state["messages"][:turn] if m.type == "ai"))
    o, n = flags["old"], flags["new"]
    kinds = sorted({k[3] for k in o | n})

    def label(k) -> str:
        if k[3] != "quote_not_found":
            return k[3]
        q = new._norm(k[4])
        if any(q in w for w in new.app_wording()):
            return "app wording"
        if k in o and k not in n:
            return "quote pairing"
        # quote marks inside the quote ('what does number 1 lack?') were "…" in the earlier reply
        def bare(t):
            return " ".join(t.replace("'", "").split())
        return "self-quote" if bare(q) in bare(earlier_replies[k]) else "not found"

    def items(c):
        return [{"folder": k[0], "kind": k[3], "label": label(k)} if k[0] in private else
                {"folder": k[0], "file": k[1], "turn": k[2], "kind": k[3], "label": label(k), "text": k[4]}
                for k in sorted(c)]
    return {
        "old": f"{OLD}:src/esco_agent/grounding.py", "new": "working tree src/esco_agent/grounding.py",
        "state": "rebuilt from the session files (transcript, final list, English ESCO definitions); "
                 "not the live counts",
        "private_folders": list(private),
        "session_files": files, "replies_checked": replies,
        "live_replies_with_issues": dict(live),
        "table": [{"folder": fo, "kind": k,
                   "old": sum(v for x, v in o.items() if x[0] == fo and x[3] == k),
                   "new": sum(v for x, v in n.items() if x[0] == fo and x[3] == k)}
                  for fo in folders for k in kinds],
        "gone": items(o - n), "new_flags": items(n - o),
        "unchanged_quote_not_found": [x for x in items(o & n) if x["kind"] == "quote_not_found"],
    }


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--private", nargs="*", default=list(PRIVATE),
                   help="folders written as kind and label only (default: %(default)s)")
    args = a.parse_args()
    r = run(private=tuple(args.private))
    args.out.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{r['session_files']} session files, {r['replies_checked']} replies")
    for t in r["table"]:
        print(f"  {t['folder']:<24} {t['kind']:<30} {t['old']:>4} → {t['new']}")
    for k in ("gone", "new_flags", "unchanged_quote_not_found"):
        print(f"{k}: {len(r[k])}")
        for x in r[k]:
            print(f"  {x['folder']} {x.get('file', '(private)')} {x['kind']} [{x['label']}]"
                  + (f": {x['text'][:120]!r}" if "text" in x else ""))


if __name__ == "__main__":
    main()
