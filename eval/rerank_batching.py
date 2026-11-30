"""Per-phrase vs cross-phrase (one score_pairs call per course) reranking on the 123 dev lines.

Decides whether the agent may batch a turn's phrases (task 2, linker profiles): only if scores
and top-3 orders stay within 0.01. Needs a GPU and the reranker weights:
    python eval/rerank_batching.py > results/2026-11-26_rerank_batching.json
"""
import json, time
from collections import defaultdict
from esco_core.linker import SkillLinker, PROFILES
from esco_core.retrieval import clean
from esco_core.rerank import rerank_at_depth
fx = json.load(open("tests/reference/linker_35512d0_course_lines_top3.json"))
L = SkillLinker(device="cuda"); L.load_reranker(device="cuda")
D = PROFILES["course_lines_rerank"]["cross_depth"]
by_course = defaultdict(list)
for k, text in fx["lines"].items():
    by_course[k.split("|")[0]].append((k, clean(text)))
prep = {}
for c, items in by_course.items():
    for k, q in items:
        ranked = [u for u, _ in L.ranked(q, "course_lines_rerank")]
        prep[k] = (q, ranked, ranked[:D])
res = {"lines": 0, "top3_same": 0, "max_abs_diff": 0.0, "diffs_over_001": 0, "pairs": 0,
       "top3_diff_not_tie": [], "t_per_phrase": 0.0, "t_batched": 0.0}
for c, items in by_course.items():
    per = {}
    t = time.perf_counter()
    for k, _ in items:
        q, ranked, cands = prep[k]
        per[k] = dict(zip(cands, L.cross.score_pairs([(q, L.cross_text[u]) for u in cands])))
    res["t_per_phrase"] += time.perf_counter() - t
    pairs = [(k, u, (prep[k][0], L.cross_text[u])) for k, _ in items for u in prep[k][2]]
    t = time.perf_counter()
    s = L.cross.score_pairs([p for _, _, p in pairs])
    res["t_batched"] += time.perf_counter() - t
    bat = defaultdict(dict)
    for (k, u, _), v in zip(pairs, s):
        bat[k][u] = v
    for k, _ in items:
        res["lines"] += 1
        d = [abs(per[k][u] - bat[k][u]) for u in per[k]]
        res["pairs"] += len(d); res["max_abs_diff"] = max(res["max_abs_diff"], max(d))
        res["diffs_over_001"] += sum(x >= 0.01 for x in d)
        ranked = prep[k][1]
        a = rerank_at_depth(ranked, per[k], D)[:3]; b = rerank_at_depth(ranked, bat[k], D)[:3]
        if a == b:
            res["top3_same"] += 1
        else:
            for r, (x, y) in enumerate(zip(a, b), 1):
                if x != y and abs(per[k][x] - per[k][y]) >= 0.01:
                    res["top3_diff_not_tie"].append((k, r, round(abs(per[k][x] - per[k][y]), 4)))
print(json.dumps(res, indent=1))
