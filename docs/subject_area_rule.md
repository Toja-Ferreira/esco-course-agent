# Subject-area test: rule

Written on 10 Dec 2026 and approved by the author before any classification or run. Committed
with the script and the prompt before anything runs.

**Question.** New full pages score lower in strict precision than the dev courses (0.487
against 0.621, `results/2026-12-10_page_length_test.json`). Why?
- **H1, subject area:** the system does worse on subjects unlike the dev courses'.
- **H2, fit to the dev courses:** the system was tuned on those 6 courses and does worse on any
  other course, whatever its subject.

## Course text

It comes from `~/Pof/dpuc.jsonl`, an export of POF's DPUC table of 5 Sep 2026 (sha256
`7ed575d4a25e7a4ef5e8d7e6b647fff4620f2c3bf6a81bb3fffd27da09a87491`). **POF's live text may
differ.** Only the code, year, semester, name and the two English text fields are read.

## Subject area

**The area is a model's classification, not POF data.** The export has no scientific area or
department. **If the official PACO list is obtained, the split will be redone with it as a
check**, and both results reported.

- **Classified:** the 1,806 unused units with 15-30 real sentences (bare labels not counted,
  exact duplicates once), and the 6 dev, 6 held-out and 6 page-length arm C courses. "Unused"
  excludes `USED` in `eval/page_length.py`, arm C, and unit 41846, whose text names a teacher.
- **Into:** one detailed field of ISCED-F 2013 (4 digits), out of 80. The names are ESCO's
  (`skillGroups_en.csv`). The "not further defined", "inter-disciplinary" and "not elsewhere
  classified" codes are left out, so every unit gets a specific field.
- **By:** DeepSeek, temperature 0, one call per unit, with the fixed prompt
  `eval/subject_area.prompt.md`. It sees the outcomes and contents only: no code, name or
  purpose. A text that mentions its own course name is left as it is (14 unused units, 1 dev).
- **Dev areas** = the *narrow* fields (first 3 digits) of the 6 dev courses, at most 6. A unit is
  inside the dev areas if its narrow field is one of them. They are fixed by that one run, before
  any unit is drawn.
- **Check by hand:** the author marks 30 unused units agree or disagree: 10 in the dev areas
  (taking turns between the narrow fields) and 20 others, drawn with seed 20261211
  (`results/2026-12-10_subject_area_check.csv`). **Arms D and E are not drawn before that.**
  - The classification is used if the author agrees with at least 8 of the 10 and 16 of the 20.
    Otherwise the test stops and the author decides.
  - A unit marked "disagree" leaves the pool. No other field is changed by hand.

## Arms

| Arm | Courses | Suggestions |
|---|---|---|
| A | the 6 dev courses | 10 Dec runs, reused |
| D | 10 unused units in the dev areas, drawn at random | new |
| E | 10 unused units outside the dev areas, drawn at random | new |
| C | the 6 page-length arm C units | 10 Dec runs, reused; extra data |
| H | the 6 held-out courses | 3 Dec runs, reused; extra data |

- D and E are drawn with seed 20261211 from the classified pool, and saved and committed before
  any run. No unit is swapped, for its subject or its results.
- C and H don't decide anything. A course of theirs whose narrow field is a dev area is named and not
  counted as outside.

## Runs

- As in `docs/page_length_rule.md`: 3 whole first turns per course (60 in all), on the laptop,
  with `course_lines_rerank`, D and E taking turns, the session language alternating in each arm.
- **If the reranker doesn't load or a call falls back, everything stops** and the author is told.
- A failed turn is run again once and reported; a second failure stops the test.

## Labels

- One round for all of A, C, D, E and H: every distinct suggestion gets a new label. Earlier
  labels are not reused.
- Blind Claude Opus subagents with the 3 Dec rule, verbatim
  (`results/2026-12-03_heldout_labels_claude.prompt.md`), one per course page, 38 in all. Files
  have neutral names and are in mixed order; arm, source and purpose are hidden.

## Why a suggestion isn't right (exploratory: no thresholds, no verdict)

For every suggestion labelled borderline or wrong, the labeller gives one main reason:
1. **Topic only:** the text only names the topic.
2. **No closer skill:** ESCO has no closer skill. The labeller checks the linker's candidates for
   that course and names the closest alternative if there is one.
3. **Other,** with a short note.

- Reason 2 is reported in two parts: no closer candidate, and a closer one named.
- **Verdicts come first.** The labeller gets the candidates and the question about reasons only
  after its verdicts for that page are saved, so neither can change a verdict. The 3 Dec rule
  stays verbatim.
- **Candidates** = every skill the linker returned for the course, over its 3 runs. The app has no
  single reranked top 50 per course: the reranker orders the top 50 of each search phrase, the
  app keeps the best few of each and merges them (about 70-80 per run), and scores can't be
  compared between phrases. So the labeller sees the whole merged list, not a cut of it.
- **D and E:** the run script saves the candidates with every run; a run without them stops the test.
- **A, C and H:** their runs saved the search phrases and the number of candidates, not the list.
  It is rebuilt by sending the saved phrases and text to the linker again, with no LLM call.
  The suggestions stay as they were. A rebuilt list whose length differs from the saved number,
  or that lacks a suggested skill, is reported.
- **Limit:** "no closer skill" means none among the candidates, not none in all of ESCO.

Reported per arm and per narrow field, descriptive only.

## Reading rules

Strict precision = right / all, pooled over runs and courses. Gaps use unrounded values.

| D - E | A - D | verdict |
|---|---|---|
| at least 0.10 | less than 0.10 | H1 supported: subject area |
| less than 0.10 | at least 0.10 | H2 supported: fit to the dev courses |
| at least 0.10 | at least 0.10 | both supported |
| less than 0.10 | less than 0.10 | neither supported |

- Each gap has a 95% interval (bootstrap over courses, the arms drawn separately, 2,000 draws).
  **If the interval of a gap the verdict rests on includes 0, the verdict is reported as
  uncertain.** It rests on the gaps that reach 0.10. "Neither supported" means not shown, not
  that there is no effect.
- Wrong suggestions per run are reported for every arm, next to the verdict.

## Limits, whatever the result

- With 6 dev courses the interval of A - D is wide, about ±0.10, so H2 may well come out uncertain.
- H2 is "dev courses against new courses in the same fields". The dev courses may also differ in
  other ways, such as how they were chosen.
- Narrow fields are broad. Statistics counts with mathematics, as it should, but a narrow field
  can also join subjects that differ: 071 holds both electronics and chemical engineering. So D
  can hold units unlike the dev course of their area. That makes D and E more alike and works
  against H1. Subjects that are close but in different narrow fields count as outside.
- The area is one model answer per course; a wrong one for a dev course moves a whole area.
- H was run on 3 Dec with an earlier version of the app; A and C on 10 Dec.

## Reported whatever the outcome

- The detailed and narrow fields of the 18 known courses, the units per field, and the result of the check by hand.
- Per course and per arm: right / borderline / wrong per run, strict and lenient precision; per
  arm also the 95% intervals over courses.
- Both gaps with their intervals, the verdict, C and H next to them.
- Every failed or repeated turn, and the actual calls and cost.

## Estimate

| | |
|---|---|
| Classification | 1,824 calls, 2.3M input tokens: **US$ 0.13-0.36** off-peak, 0.25-0.73 at peak, depending on how much of the prompt DeepSeek caches |
| First turns of D and E | 60 turns, about 260 calls, about US$ 0.09 off-peak |
| Labelling | 38 subagents, about 750 suggestions (A 165, C 106, H 126, D and E about 350), about 1.5M tokens of Claude Code usage, more with the reasons and candidate lists |
| Rebuilding the candidates of A, C and H | 54 runs of the linker on the laptop GPU, no LLM calls |
