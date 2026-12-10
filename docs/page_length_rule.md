# Page-length test: rule

Written on 10 Dec 2026, before any run. To be committed before the first run.

**Questions.**
1. Strict precision falls from 0.558 on the 6 dev courses to 0.285 on the 6 held-out courses
   (a gap of 0.27; Claude's labels on both, `results/2026-12-03_final_scores.json`). Is it
   because the held-out pages are short?
2. What is the precision on full pages of units never used before, picked by a fixed rule?

**What is known already.** Over the 12 courses, page length goes with strict precision
(Spearman 0.61), but length can't be told apart from dev versus held-out
(`results/2026-12-05_overfit_report.md`). One held-out page is not thin: **Energia nos
Edifícios has 30 sentences and a strict precision of 0.276.** So length can't be the whole
cause, whatever this test finds. The other five have 4, 9, 11, 13 and 16 sentences.

## Arms

| Arm | Pages |
|---|---|
| A | the 6 dev courses, full pages (`courses/`) |
| B | the same 6, cut to the length of a thin held-out page |
| C | 6 units never used before, 15-30 sentences, drawn at random |

The pages are drawn by `eval/page_length.py` (seed 20261210) and saved, exactly as they will
be pasted, in `results/2026-12-10_page_length_pages.json`
(sha256 `746fc73df1dcc72f34bf935552986ce458ec42644e8a61b1f3dbcee4aa91baa5`).

**Arm B.** Each of the lengths 4, 9, 11, 13 and 16 is used once and one, drawn at random, twice
(13); they are then shuffled over the courses. Sentences are drawn at random and kept in page
order, and each section keeps its share of them (at least one).

| course | full page | drawn | arm B |
|---|---|---|---|
| industrial-electronics | 26 | 4 | 4 |
| maths-and-statistics | 30 | 13 | 13 |
| molecular-cell-biology-labs | 17 (27 with labels) | 9 | 9 (14 with labels) |
| plurilingual-intercultural-education | 15 | 16 | **uncut**: shorter than its drawn length |
| programming-fundamentals | 26 | 13 | 13 |
| tourism-economics | 22 | 11 | 11 |

- **Labels don't count as sentences.** The app's splitter counts a bare label ("C5.", "II.")
  as a sentence. The held-out pages have none, so the cut counts real sentences and a label
  stays with the sentence it numbers.
- **Change after the first draw:** the sentence counter was changed to count real sentences
  after the first cut was drawn and before any run or score; only that course's cut
  (molecular-cell-biology-labs) changed.

**Arm C.** Source: `~/Pof/dpuc.jsonl`, a local export of POF's DPUC table of 5 Sep 2026
(sha256 `7ed575d4a25e7a4ef5e8d7e6b647fff4620f2c3bf6a81bb3fffd27da09a87491`), the table the dev
and held-out pages came from. The pool has **1,583 units**:
- the latest row of each code that has both English fields and at least 300 characters, that
  the app's intake accepts and that is not in Portuguese;
- not used before: dev, held-out, the 2 spares, pre-study (the injection test used dev
  courses), nor a unit with their name or sharing their text (`USED` in the script);
- outside the dev subject areas, by the name pattern of the held-out selection;
- 15-30 sentences by the app's splitter, the dev pages' range; exact duplicate texts once.

The 6 drawn, in order:

| code | year | unit | sentences | without labels |
|---|---|---|---|---|
| 18139 | 2024 | Robótica | 16 | 16 |
| 40664 | 2024 | Teorias da Comunicação | 25 | 18 |
| 90440 | 2024 | Seminário em Tecnologias Digitais Emergentes | 23 | 23 |
| 42465 | 2024 | Anatomia Clínica | 19 | 16 |
| 46458 | 2024 | Gestão Financeira I | 25 | 24 |
| 40739 | 2024 | Gramática e Comunicação II | 28 | 28 |

The draw is fixed: no unit is swapped, for its subject or its results. Robótica is near the dev
subjects (electronics, programming) and the name pattern doesn't catch it; it was kept because
the draw is fixed. The texts were read once, to check that
they are in English and hold no personal data, before any system ran on them.

## Runs

- **System:** the study's, on the laptop: `course_lines_rerank`, the production judge prompt,
  k=6, batch 30. Never the VM. The app version is saved with the runs.
- **Turn:** 3 whole first turns per course per arm, 54 in all, each a fresh session through the
  app, as `eval/heldout_replay.py` did. Every arm goes through the same steps, unlike on
  3 Dec, when dev reused cached phrases and only the judge was run again.
- **Order:** run 1 of every page, then run 2, then run 3; within a run, A, B and C take turns.
- **Language** of the session: as in the 3 Dec audit for A, the same for B; alternating for C.
- **No fallback.** If the reranker doesn't load, or a call falls back to another profile,
  everything stops and the author is told. No arm runs on `default`.
- **Failures:** a turn that fails (an HTTP error, an LLM timeout) is run again once and the
  failure is reported; a second failure stops the test. No other turn is repeated.

## Labels

- Every distinct suggestion of every page gets a new label from blind Claude Opus subagents,
  with the 3 Dec rule, verbatim (`results/2026-12-03_heldout_labels_claude.prompt.md`).
  Earlier labels are not reused.
- One subagent per page text, 17 in all (the uncut page is the same in A and B, so its labels
  serve both). Each gets only its page as pasted and its suggestions, shuffled, with
  definitions and cited sentences, under a neutral file name. It is not told of the arms, the
  other pages, the course's source or the purpose. A and B of a course go to different
  subagents.
- Limit: a subagent sees how long its page is. That can't be hidden.
- Check on the labeller: agreement between arm A's new labels and the 3 Dec Claude labels,
  on the skills both cover.

## Reading rules

Per run: right, borderline and wrong, summed over the arm's 6 courses, mean of 3 runs. Strict
precision = right / all, lenient = (right + borderline) / all, pooled over runs and courses
(`eval/score_final.py`). Comparisons use unrounded values.

**Rule 1, A against B, all 6 courses.** "Drop" is strict precision in A minus B.

| strict drop | wrong per run, B minus A | verdict |
|---|---|---|
| at least **0.135** (half of 0.27) | at most **+2.0** | thin pages cause the drop: cutting the page alone gives at least half the gap |
| at least 0.135 | more than +2.0 | not the held-out pattern: precision falls, but through wrong suggestions. Not counted as support |
| less than 0.135 | any | not shown that thin pages cause the drop |

- The verdict uses the point estimates. The 95% interval of the drop (bootstrap over courses,
  A and B paired, 2,000 draws) is given next to it; if it includes 0, the verdict is
  reported as uncertain.
- The uncut course counts in the verdict and pulls the drop towards 0. The same figures on the
  5 cut courses are reported too; they don't decide.

**Rule 2, arm C.** C's figures are reported next to the held-out result (strict 0.285
[0.20, 0.36]), never instead of it. No threshold and no verdict. C differs from the held-out set in
more than length (random units against one per chosen subject), so C against held-out doesn't
decide question 1.

**Limits, whatever the result.** 6 courses per arm and one random cut per course. Cutting
removes content as well as length, and a page cut at random is not a page written short. A
verdict for thin pages means "at least half the gap", not all of it: see Energia nos Edifícios.

## Reported whatever the outcome

- Per course and per arm: page length, suggestions per run, right / borderline / wrong per run,
  strict and lenient precision; per arm also the 95% intervals over courses and the overlap
  across runs.
- Both rules' results, the drop with its interval, and the same on the 5 cut courses.
- The earlier dev (0.558) and held-out (0.285) figures next to the new ones, with Energia nos
  Edifícios named as the held-out page that isn't thin.
- The labeller check, every failed or repeated turn, and the actual LLM calls and cost.
- Saved in `results/<date>_page_length_test.json`, with the labels file next to it.

## Estimate

| | |
|---|---|
| First turns | 54 (3 arms × 6 pages × 3 runs) |
| LLM calls (deepseek-flash) | about 240, up to 270 with judge retries: 1 for search phrases, 2-4 for the judge, 1 to translate topics in Portuguese sessions |
| API cost | about **US$ 0.10** off-peak, **0.20** at peak, with no cache hits |
| GPU time | about 30 minutes |
| Labelling | 17 Claude Opus subagents, about 400-450 suggestions; Claude Code usage, no API bill |

From the 3 Dec audits' measured first turns (3-6 calls, 3,100-11,600 tokens, US$ 0.0008-0.0028
each off-peak with no cache hits, mean 0.0018; `results/2026-12-03_audit*_observations_slim.json`) and the prices in
`src/esco_agent/tracing.py` (read 2 Dec). Off-peak is outside 01:00-04:00 and 06:00-10:00 UTC
on weekdays. The number of suggestions is a guess from the 263 of 3 Dec.
