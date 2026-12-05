# Judge regression check in CI: rule

Written on 5 Dec 2026, after measuring the check's own spread and before turning it on
(`.github/workflows/eval.yml`).

**What it checks.** `eval/judge_ci.py` runs the judge only, as production runs it
(`suggest_skills`, the prompt of `src/esco_agent/suggest.py` at 3ba4300, batches of 30, the
default model `deepseek-chat`), on the cached candidates of 1 Dec
(`results/2026-12-01_judge_batch_candidates.json`: course_lines_rerank, k=6) of 2 dev courses,
and counts its suggestions with the author's labels (the four sheets in `eval/score_final.py`'s
`AUTHOR`). The candidates and labels are fixed, so the result changes only if the judge does:
its prompt, its code, or the model behind `deepseek-chat`.

- **plurilingual-intercultural-education** (76 candidates): the course the "teach X only if the
  course trains teachers" rule was written for.
- **programming-fundamentals** (85 candidates): a general skill shown by a specific instance.

Their pages are in `tests/fixtures/courses/`, the same text as esco-skill-linker's
`data/courses/esco-tool/`. Course names come from the file names, as in the 1 and 3 Dec runs.

**Spread.** Summed over the 2 courses:

| runs | right | borderline | wrong | unlabelled |
|---|---|---|---|---|
| 5 Dec, `eval/judge_ci.py`, 5 runs (`results/2026-12-05_judge_ci_spread.json`) | 30, 30, 30, 30, 30 | 7, 7, 6, 6, 7 | 3, 3, 3, 3, 2 | 1, 0, 0, 0, 0 |
| 3 Dec final round, the same judge, these 2 courses (`results/2026-12-03_judge_structure_runs.json`, current arm) | 30, 30, 30 | 6, 7, 6 | 3, 3, 2 | 0, 0, 0 |

Worst of the 8 runs: 30 right; 4 wrong or unlabelled (3 + 1, the first 5 Dec run: "design
application interfaces", unlabelled, in programming-fundamentals).

**Rule (verbatim).** The check passes if, summed over the 2 courses, the judge makes at least
**27** right suggestions and at most **6** that are wrong or unlabelled. Otherwise it fails.

- Margins: 3 below the worst right count (10%), 2 above the worst wrong-or-unlabelled count.
- An unlabelled suggestion counts against the check: a change that makes the judge suggest
  skills nobody has labelled fails until they are labelled. The output lists them; label them
  blind in a new sheet and add it to `LABELS` in `eval/judge_ci.py` (a dated amendment here).
- A pass is not a measure of quality and a failure is not a verdict: a failure means the judge
  changed enough to score it properly (`eval/score_final.py`'s dev scoring, all 6 courses)
  before merging. If DeepSeek changes the model behind `deepseek-chat`, the check should fail
  or shift; then measure the spread again and amend this rule with the date.

**Cost.** About US$ 0.0045 per run: 6 judge calls, about 9,600 input tokens (8,400 of them
cached) and 3,400 output tokens, at deepseek-flash's peak prices (US$ 0.30 per million input,
0.006 cached, 1.20 output; `eval/score_judge_batch.py`, as given by the author on 1 Dec 2026).
About 3 s of judging.
