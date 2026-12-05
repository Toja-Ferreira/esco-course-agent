# Judge regression check in CI: rule

Written on 5 Dec 2026, after measuring the check's own spread and before turning it on
(`.github/workflows/eval.yml`). Revised the same day, still before turning it on (see
**Revision** below): the first version (bd748ad) used two courses on which the check could not
see the last real change to the judge.

**What it checks.** `eval/judge_ci.py` runs the judge only, as production runs it
(`suggest_skills`, the prompt of `src/esco_agent/suggest.py` at 3ba4300, batches of 30, the
default model `deepseek-chat`), on the cached candidates of 1 Dec
(`results/2026-12-01_judge_batch_candidates.json`: course_lines_rerank, k=6) of 2 dev courses,
and counts its suggestions with the author's labels (the four sheets in `eval/score_final.py`'s
`AUTHOR`). The candidates and labels are fixed, so the result changes only if the judge does:
its prompt, its code, or the model behind `deepseek-chat`.

- **molecular-cell-biology-labs** (86 candidates) and **tourism-economics** (57): the two dev
  courses where the 1 Dec prompt change showed most (right per run 17–20 → 26–28 and 7 → 9).

Their pages are in `tests/fixtures/courses/`, the same text as esco-skill-linker's
`data/courses/esco-tool/`. Course names come from the file names, as in the 1 and 3 Dec runs.

**Spread.** Summed over the 2 courses ("doubtful" = wrong + unlabelled):

| runs | right | borderline | wrong | unlabelled | doubtful |
|---|---|---|---|---|---|
| 5 Dec, `eval/judge_ci.py`, 5 runs (`results/2026-12-05_judge_ci_spread_v2.json`) | 37, 38, 38, 36, 38 | 8, 9, 9, 8, 9 | 2, 2, 1, 1, 1 | 0, 0, 0, 1, 0 | 2, 2, 1, 2, 1 |
| 3 Dec final round, production's judge (`results/2026-12-03_judge_structure_runs.json`, current arm) | 37, 37, 35 | | | | 2, 2, 2 |
| 1 Dec, the judge prompt adopted that day (`results/2026-12-01_judge_prompt_runs.json`, new arm) | 37, 36, 36 | | | | 1, 1, 1 |
| 1 Dec, **the previous prompt** (same file, current arm): the regression the check must catch | 24, 27, 26 | | | | 2, 2, 2 |

Worst of the 8 runs of production's judge: 35 right, 2 doubtful.

**Rule (verbatim).** The check passes if, summed over the 2 courses, the judge makes at least
**32** right suggestions and at most **4** that are wrong or unlabelled. Otherwise it fails.

- Margins: 3 below the worst right count, 2 above the worst doubtful count (as in the first
  version). On the runs above, every run of the previous prompt fails (24–27 right) and every
  run of the adopted or production judge passes (35–38).
- An unlabelled suggestion counts against the check: a change that makes the judge suggest
  skills nobody has labelled fails until they are labelled. The output lists them; label them
  blind in a new sheet and add it to `LABELS` in `eval/judge_ci.py` (a dated amendment here).
- A pass is not a measure of quality and a failure is not a verdict: a failure means the judge
  changed enough to score it properly (`eval/score_final.py`'s dev scoring, all 6 courses)
  before merging. If DeepSeek changes the model behind `deepseek-chat`, the check should fail
  or shift; then measure the spread again and amend this rule with the date.

**Cost.** About US$ 0.0042 per run: 5 judge calls, about 8,400 input tokens (7,400 of them
cached) and 3,200 output tokens, at deepseek-flash's peak prices (US$ 0.30 per million input,
0.006 cached, 1.20 output; `eval/score_judge_batch.py`, as given by the author on 1 Dec 2026).
About 3 s of judging. Weekly plus pull requests: a few cents a month.

**Revision (5 Dec 2026, before turning it on).** The first version used
plurilingual-intercultural-education and programming-fundamentals (right ≥ 27, doubtful ≤ 6;
5 runs in `results/2026-12-05_judge_ci_spread.json`: 30 right each time). Checked against the
1 Dec runs, the previous prompt also scores 30–31 right and 2 doubtful on those two courses: the
check would have passed a revert of the 1 Dec prompt change. A check run once more with a judge
prompt told to mark every candidate covered also passed (30 right): the model ignored that
instruction, so it showed nothing either way. The courses were chosen again by where the 1 Dec
change showed, the spread measured again, and the thresholds set with the same margins.
