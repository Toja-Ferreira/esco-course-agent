# Top-12 cap: rule for the fresh test

Written on 10 Dec 2026, before any unit was drawn or run. Committed with the scripts
(`eval/ranking_cap.py`, `eval/label_skills.py`). **The pass marks are the author's proposal and
wait for the author's OK (see "Chances of passing"). Nothing runs before that.**

**Question.** On 126 development turns, showing the 12 best suggestions by "v3's kept skills first, then
combined linker ranks" beat the app's current order (`docs/findings.md`, 10 Dec 2026). v3's prompt and
the 12 were both chosen on those courses. Does it hold on units never used before?

## Units

- **Pool:** the unused units classified for the subject-area test: English text, 15–30 real sentences
  (bare labels not counted), exact duplicates once. Left out: every unit used in any arm or set (dev,
  held-out, spare, pre-study, page-length C, subject-area D and E), 41846 (names a teacher) and the 30
  units of the area check. 1,752 remain.
- **Draw:** codes sorted, then shuffled with `random.Random("20261212:units")`; the first 12. A unit is
  skipped if half or more of its sentences are also in a used or already drawn unit. No other unit is
  swapped, whatever its subject or results. No split by subject area.
- **The author's 6:** `random.Random("20261212:author").sample(sorted(drawn), 6)`, fixed with the draw.
- The text comes from `~/Pof/dpuc.jsonl` (export of 5 Sep 2026); POF's live text may differ.
- The pages are saved and committed before the first turn.

## Runs

- As in the page-length and subject-area tests: 3 whole first turns per unit (36), on the laptop, the
  study system with `course_lines_rerank` and the contrast step off, session languages alternating.
- **If the reranker doesn't load or a call falls back, everything stops.** A failed turn is run again
  once and reported; a second failure stops the test.
- Every search's ranked hits are saved with the turn.
- **v3** then judges each run's suggestions once. Its prompt is frozen: `PROMPT` in
  `src/esco_agent/contrast.py`, sha256 starting `d9dc92ef8f41`; the script stops if it differs. If a
  call fails twice, its group counts as kept, as in the app, and is reported.

## The two lists

From the same suggestions of the same run, cut at 12 (all of them if there are fewer):
- **Current:** the app's order: course-specific skills, then transversal, each in page order.
- **v3 + ranks:** the skills v3 keeps, then the ones it calls "related"; inside each part, by the sum
  of 1 / (10 + rank) over the searches that found the skill (the whole text and every phrase). Ties
  keep the app's order.

## Labels

- Every distinct suggestion of the 12 units, in one round, by blind Claude Opus subagents, one per page,
  with the 3 Dec rule verbatim (`results/2026-12-03_heldout_labels_claude.prompt.md`).
- The author labels all suggestions of the 6 units with the same rule and the same information (page,
  skill, ESCO type, definition, cited sentences): `python3 eval/label_skills.py`.
- **Blind:** skills are in random order. Neither labeller sees ranks, v3's verdicts, the number of runs
  or the other's labels. The author doesn't open the runs, the contrast file, the key or Claude's labels
  before finishing. The script computes no score until both label sets are complete.

## Pass marks (proposed)

Pooled over runs and units, unrounded, v3 + ranks against the current order, top 12. All must be met,
with Claude's labels (12 units) **and** with the author's (6 units):

| | mark |
|---|---|
| strict precision | higher by at least 0.06 |
| its 95% interval (bootstrap over units, 2,000 draws) | excludes 0, with Claude's labels; only reported for the author's |
| right skills below the cut of v3 + ranks | at most 25% of the right skills suggested |
| lenient precision | not lower by more than 0.02 |

- **Passed:** the review shows the top 12 by v3 + ranks.
- **Failed, on any mark:** no cap; the review uses a random sample of 15 of the suggestions.

## Chances of passing, estimated before the test

`python eval/ranking_cap.py chances`. From the 24 units of arms D and E, drawn 12 at a time. Those are development data, so this is
optimistic. The author's labels exist for the dev courses only; here they are simulated from Claude's
verdict on each skill and how the author labelled the dev skills with that verdict.

| | Claude's labels | the author's labels (simulated) |
|---|---|---|
| strict gain: median, 5th–95th percentile | +0.11, 0.07 to 0.14 | +0.05, −0.01 to 0.11 |
| right skills below the cut: median, 5th–95th | 18%, 9–26% | 39%, 23–51% |
| chance: gain at least 0.06 | 99% | 37% |
| chance: at most 25% below the cut | 93% | 8% |
| chance: every mark except the interval | 92% | 2% |

- **With the author's labels the test would most likely fail, whatever the ranking.** The author called 62% of
  the dev skills that Claude called borderline right. A list with more than 16 right skills puts over
  25% of them below a cut at 12 even with a perfect order; in 59% of the simulated draws that alone
  breaks the mark.
- **Alternative for the author's labels, for the author to decide:** strict precision higher than the
  current order's (above 0), and the top 12 holds at least 80% of the right skills it could hold
  (right in the top 12 / the smaller of 12 and the right skills of the run). Claude's marks and the
  lenient mark stay. Estimated chance that both label sets pass: about 67%.
- The two sets of marks answer different questions. The proposed one also asks whether 12 is enough by
  the author's labels; the alternative asks only whether the order fills the 12 well.

## Limits, whatever the result

- The test compares two orders at 12. It doesn't show that 12 is better than 10 or 15; the sampled
  skills in the study's review are for that.
- 6 units is few: the author's interval will be wide.
- The author knows how v3 behaves and chose the marks, so is blind to the lists, not to the idea.
- Claude's labels have been stricter than the author's. Compare only within a label set.

## Reported whatever the outcome

- Both lists, both label sets: strict and lenient precision, right skills kept and below the cut, per
  unit and pooled; every mark; the strict gain's interval; the alternative measure above.
- Agreement between the author and Claude on the 6 units.
- Failed or repeated turns, v3 calls that failed, and the actual calls and cost.

## Estimate

| | |
|---|---|
| First turns | 36, about 170 calls, about 20 minutes, US$ 0.06 off-peak, 0.12 at peak |
| v3 | about 80 calls, US$ 0.01 to 0.02 |
| Claude's labels | 12 subagents, about 290 suggestions, about 0.5M tokens of Claude Code usage |
| The author's labels | about 145 suggestions (105–185) on 6 pages: about 1.5 to 3 hours at 30–60 seconds each plus 3 minutes per page (a guess, not measured). The tool saves every answer, so it can be split |
