# Judge batch size: decision rule

Written on 1 Dec 2026, before the experiment was run.

**Question.** The first turn's judge reads its candidates in batches of 30 (`JUDGE_BATCH`).
In the Compiladores session (`~/compiladores_session.json`, 0aa6c3c, course_lines_rerank)
it kept 2 of 73. Replays showed the verdict on a general skill ("algorithms") depends on
the other candidates in its batch: "missing" among the reranker's close near-misses,
"covered" in a smaller or less related batch. Would smaller batches do better?

**Experiment.** The 6 dev courses plus Compiladores (its page from the session file),
course_lines_rerank, k=6 candidates per phrase, the cached search phrases (dev courses:
`results/2026-11-27_replay_phrases.json`; Compiladores: the session's 22), 3 runs each.
Each run judges the same candidates with batches of 30 (as now), 10 and 1 (one candidate
per call). Scored with the author's labels: the 93 (`results/2026-11-26_labels_human.csv`),
the v3 sheet (`results/2026-11-27_replay_new_unlabelled_v3.csv`) and a new blind sheet for
suggestions neither covers (one sheet, shuffled, key separate).

**Rule (verbatim).** Change the batch size only if, on the 6 dev courses, the new size has
at least +5 right suggestions per run over batch 30, strict precision no lower than batch
30 minus 0.03, at most 1 more wrong per run, a first turn at most 15 s longer on the
laptop, and judge cost per session at most 3× batch 30. Compiladores is reported
separately and doesn't decide. If more than one size passes, choose the larger batch.
