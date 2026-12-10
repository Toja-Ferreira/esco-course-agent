# Subject-area test: rule

Written on 10 Dec 2026 and approved by the author before any classification or run. Committed
with the script and the prompt before anything runs (`435c4fc`).

**Amended on 10 Dec 2026, after the classification and the check by hand, before any unit was
drawn:** arms D and E have 12 units each instead of 10, D with 2 from each dev narrow field; the
draw's exact steps, the result of the check, the assigned dev areas and four limits were added;
the estimate was updated. The questions, thresholds and verdicts are unchanged.

**Amended again on 10 Dec 2026, after the draw and before the first turn:** the 24 drawn units, a
sensitivity analysis without 2 of them, and the production-engineering overlap as a limit. No unit
was replaced, and the main analysis is unchanged.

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
  - **Result (10 Dec 2026, checked by the author): 30 of 30 agreed,** 10 of 10 in the dev areas
    and 20 of 20 others. Passed; no unit leaves the pool.
- **Result of the classification** (`results/2026-12-10_subject_area_fields.json`): 783 unused
  units inside the dev areas, 1,023 outside.

| dev course | detailed field | narrow field | unused units in it |
|---|---|---|---|
| plurilingual-intercultural-education | 0114 | 011 education | 53 |
| tourism-economics | 0311 | 031 social and behavioural sciences | 121 |
| molecular-cell-biology-labs | 0511 | 051 biological and related sciences | 70 |
| maths-and-statistics | 0541 | 054 mathematics and statistics | 102 |
| programming-fundamentals | 0613 | 061 information and communication technologies | 165 |
| industrial-electronics | 0714 | 071 engineering and engineering trades | 272 |

## Arms

| Arm | Courses | Suggestions |
|---|---|---|
| A | the 6 dev courses | 10 Dec runs, reused |
| D | 12 unused units in the dev areas: 2 from each of the 6 narrow fields, drawn at random | new |
| E | 12 unused units outside the dev areas, drawn at random from all of them | new |
| C | the 6 page-length arm C units | 10 Dec runs, reused; extra data |
| H | the 6 held-out courses | 3 Dec runs, reused; extra data |

- D and E are drawn from the classified pool (15-30 real sentences) with seed 20261211, and saved
  and committed before any run. Codes are sorted first, then Python's
  `random.Random("20261211:D:<narrow field>").sample(codes, 2)` for each narrow field of D and
  `random.Random("20261211:E").sample(codes, 12)` for E. No unit is swapped, for its subject or
  its results.
- **Drawn on 10 Dec 2026** (`eval/subject_area.py draw`), saved exactly as they will be pasted in
  `results/2026-12-10_subject_area_pages.json`:
  - D: 40690, 40713, 40709, 40341, 40766, 40896, 42708, 45737, 18076, 41445, 40836, 46452.
  - E: 48137, 42869, 18148, 47119, 47478, 18149, 47377, 45156, 40520, 43654, 42039, 42188.
- C and H don't decide anything. A course of theirs whose narrow field is a dev area is named and not
  counted as outside.

## Runs

- As in `docs/page_length_rule.md`: 3 whole first turns per course (72 in all), on the laptop,
  with `course_lines_rerank`, D and E taking turns, the session language alternating in each arm.
- **If the reranker doesn't load or a call falls back, everything stops** and the author is told.
- A failed turn is run again once and reported; a second failure stops the test.

## Labels

- One round for all of A, C, D, E and H: every distinct suggestion gets a new label. Earlier
  labels are not reused.
- Blind Claude Opus subagents with the 3 Dec rule, verbatim
  (`results/2026-12-03_heldout_labels_claude.prompt.md`), one per course page, 42 in all. Files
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
- **Sensitivity analysis:** the same gaps, intervals and verdict without two units whose field is
  doubtful, reported next to the main verdict. **It doesn't decide it.**
  - 42188 (E): classified 0011 basic programmes; it teaches research methods for a doctoral
    programme in energy systems and climate change. Likely misclassified, possibly 071, a dev area.
  - 41445 (D): classified 0613 software; mostly optimisation and simulation, with a short software
    part. A loose fit.

## Limits, whatever the result

- With 6 dev courses the interval of A - D is wide, about ±0.10, so H2 may well come out uncertain.
- H2 is "dev courses against new courses in the same fields". The dev courses may also differ in
  other ways, such as how they were chosen.
- Narrow fields are broad. Statistics counts with mathematics, as it should, but a narrow field
  can also join subjects that differ: 071 holds both electronics and chemical engineering. So D
  can hold units unlike the dev course of their area. That makes D and E more alike and works
  against H1. Subjects that are close but in different narrow fields count as outside.
- **031 is broad.** 97 of its 121 unused units are politics, psychology or sociology and 24 are
  economics, so "the same area as tourism economics" is loose. Tourism units (101) count as outside.
- **Three reused courses fall inside the dev areas:** Energia nos Edifícios (held-out, strict
  precision 0.276 on 3 Dec; 071), Robótica (arm C; 071) and Seminário em Tecnologias Digitais
  Emergentes (arm C; 061). So H and C aren't purely outside data.
- **The candidate lists of A, C and H are rebuilt** from their saved search phrases, without LLM
  calls; they were not saved during those runs.
- **Production engineering is in both arms:** 40836 and 41445 in D, 18148 and 18149 in E. That makes
  the arms more alike and works against H1.
- Both D units of 031 are sociology, so D has no economics unit.
- D gives each dev narrow field the same weight, whatever its size; E follows the pool, so large
  fields outside the dev areas (business, health) weigh more in it.
- The area is one model answer per course; a wrong one for a dev course moves a whole area.
- H was run on 3 Dec with an earlier version of the app; A and C on 10 Dec.

## Reported whatever the outcome

- The detailed and narrow fields of the 18 known courses, the units per field, and the result of the check by hand.
- Per course and per arm: right / borderline / wrong per run, strict and lenient precision; per
  arm also the 95% intervals over courses.
- Both gaps with their intervals, the verdict, the sensitivity analysis, C and H next to them.
- Every failed or repeated turn, and the actual calls and cost.

## Estimate

| | |
|---|---|
| Classification | done: 1,824 calls, US$ 0.13 |
| First turns of D and E | 72 turns, about 310 calls, about US$ 0.10 off-peak, 0.21 at peak |
| Labelling | 42 subagents, about 820 suggestions (A 165, C 106, H 126, D and E about 420), about 1.7M tokens of Claude Code usage, more with the reasons and candidate lists |
| Rebuilding the candidates of A, C and H | 54 runs of the linker on the laptop GPU, no LLM calls |

## Correction (10 Dec 2026, after the run; the text above is unchanged)

"Three reused courses fall inside the dev areas" is incomplete. **There is a fourth: Teorias da
Comunicação (arm C, 40664), classified 0314, narrow field 031.** The scoring already handled it: it
goes by the classified field, so the arm C figure for outside courses uses the other 3 units only
(40739, 42465, 46458). No figure or verdict changes.
