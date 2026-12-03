"""The top occupation for each of the 13 audit courses (3 Dec), before and after the
rule that an occupation must list at least 2 of the skills once there are 3 or more
(esco_core.occupations.min_matched_for; 3 Dec audit, finding 10). Data only: the
skill lists come from the audit's saved sessions, the ranking is the ESCO server's
(OccupationIndex.search_occupations, weights 1.0, the app's k). Two lists per course:
  audit    the list when the session asked for occupations (its "occupations" event)
  all      every skill of the first answer kept (its "suggested" event)

    python eval/occupation_rule.py --sessions <audit session dir> \\
        --out results/<date>_occupation_rule.json
"""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

SKILL = "http://data.europa.eu/esco/skill/"
K = 8                     # assistant.OCCUPATIONS_K
FEW_SKILLS = 5            # assistant.FEW_SKILLS: below this, the reply gets a note


def top(index, ids: list[str], min_matched: int) -> dict | None:
    hits = index.search_occupations({SKILL + i: 1.0 for i in ids}, k=K, max_matched=None,
                                    min_matched=min_matched)
    if not hits:
        return None
    h = hits[0]
    return {"label": h.label, "isco": h.isco_group, "score": round(h.score, 3),
            "matched": [c.skill_label for c in h.matched]}


def main() -> None:
    from esco_core.linker import data_dir
    from esco_core.occupations import OccupationIndex, min_matched_for
    a = argparse.ArgumentParser()
    a.add_argument("--sessions", required=True)
    a.add_argument("--out", type=Path, required=True)
    args = a.parse_args()
    index = OccupationIndex(data_dir())
    out = []
    for f in sorted(glob.glob(f"{args.sessions}/*.json")):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        events = d["agent"]["events"]
        lists = {"audit": next(e["from_skills"] for e in events if e["type"] == "occupations"),
                 "all": next(e["skills"] for e in events if e["type"] == "suggested")}
        row = {"course": d["session"].removeprefix("audit-")}
        for name, ids in lists.items():
            need = min_matched_for(len(ids))
            after = top(index, ids, need) or top(index, ids, 1)
            row[name] = {"skills": len(ids), "min_matched": need,
                         "fell_back": need > 1 and top(index, ids, need) is None,
                         "note": len(ids) < FEW_SKILLS,
                         "before": top(index, ids, 1), "after": after}
        out.append(row)
        for name in lists:
            r = row[name]
            print(f"{row['course'][:28]:<28} {name:<5} {r['skills']:>2} skills: "
                  f"{r['before']['label'][:45]:<45} -> {r['after']['label'][:45]}"
                  + (" (fell back)" if r["fell_back"] else "") + (" [note]" if r["note"] else ""))
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
