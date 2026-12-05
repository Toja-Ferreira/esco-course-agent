# Overfitting check: original vs final system, dev vs held-out (5 Dec 2026)

Data: `results/2026-12-05_overfit_check.json`, made by `python eval/overfit_check.py score`.
Analysis only: no change to the app, its prompts or its decisions.

- **Original system:** the default linker profile and the judge prompt from before abd4037.
  - Dev: the 27 Nov replay (k=6, cached phrases), `2026-11-27_replay_k6_default.json`.
  - Held-out: 3 new first turns per course through the app on pre-study, the same way the
    final system was run on 3 Dec (`2026-12-05_overfit_heldout_original.json`). The prompt was
    swapped in from the script only, and the script checked that every judge call used it.
- **Final system:** course_lines_rerank with the production judge prompt, the same runs as
  `2026-12-03_final_scores.json`. Its two cells match the 3 Dec figures exactly.
- **Labels:** Claude's in all four cells, from the blind subagents with the 3 Dec rule.
  - 30 suggestions had no Claude label yet; they are in `2026-12-05_overfit_labels_claude.csv`.
  - Reason codes are in `2026-12-05_overfit_reasons_claude.csv`; the instructions are in
    `..._reasons_claude.prompt.md`.

## 1. The 2×2 table (Claude's labels; the intervals are 95% bootstraps over courses)

| per run | original, dev | final, dev | original, held-out | final, held-out |
|---|---|---|---|---|
| right / borderline / wrong | 60.0 / 36.0 / 3.3 | 75.0 / 55.7 / 3.7 | 22.0 / 37.3 / 6.0 | 26.0 / 60.7 / 4.7 |
| strict precision | 0.604 [0.47, 0.74] | 0.558 [0.48, 0.62] | 0.337 [0.21, 0.44] | 0.285 [0.20, 0.36] |
| lenient precision | 0.966 [0.94, 0.99] | 0.973 [0.94, 0.99] | 0.908 [0.78, 0.98] | 0.949 [0.89, 0.98] |

- **The final system does not beat the original on strict precision, even on dev.** What
  it adds is suggestions: more right ones (+15 per run on dev, +4 on held-out) and more
  borderline ones (+20 and +23). The author's labels say the same about dev: original 86.0
  right per run, 0.866 [0.81, 0.91]; final 112.3, 0.836 [0.77, 0.90]. Every dev suggestion
  of both systems has an author label.
- **The fall from dev to held-out is the same for both systems:** strict precision drops
  0.27 for each (0.604 → 0.337 and 0.558 → 0.285). Lenient precision stays at 0.91–0.97.
- **On held-out, the final system's gain in right suggestions is smaller:** +18% (22 → 26
  per run) against +25% on dev (60 → 75), and its extra suggestions are mostly borderline.

## 2. Why held-out suggestions are borderline (reason codes, final system)

The table counts distinct suggestions: held-out rows are borderline and wrong, dev rows are
borderline only, all labelled by the same labeller.

| course | a topic only | b broader | c narrower | d generic | e other sense | f other |
|---|---|---|---|---|---|---|
| held-out: energia nos edifícios | 16 | 4 | 1 | 3 | 2 | 8 |
| held-out: história da arquitetura | 12 | 5 | 0 | 1 | 2 | 1 |
| held-out: legislação urbanística | 8 | 3 | 1 | 1 | 1 | 2 |
| held-out: fundamentos do design | 7 | 1 | 1 | 2 | 4 | 0 |
| held-out: química agro-florestais | 2 | 4 | 0 | 0 | 1 | 1 |
| held-out: fisioterapia | 2 | 2 | 0 | 0 | 1 | 0 |
| **held-out, all (99)** | **47** | **19** | **3** | **7** | **11** | **12** |
| of which wrong (8) | 0 | 0 | 0 | 0 | 6 | 2 |
| **dev borderline, all (58)** | **11** | **25** | **5** | **8** | **1** | **8** |
| industrial electronics | 1 | 11 | 0 | 1 | 0 | 0 |
| maths and statistics | 4 | 2 | 1 | 2 | 0 | 0 |
| molecular biology labs | 1 | 5 | 0 | 2 | 1 | 6 |
| plurilingual education | 3 | 2 | 0 | 2 | 0 | 0 |
| programming fundamentals | 0 | 2 | 2 | 1 | 0 | 2 |
| tourism economics | 2 | 3 | 2 | 0 | 0 | 0 |

- **Held-out borderline is mostly (a), "only the topic is named"** (47 of 91 borderline):
  the page lists a subject, and the skill is an activity that nothing shows students doing.
- **Dev borderline is mostly (b), "broader than the course shows"** (25 of 58); (a) is 11.
- Held-out wrong is mostly (e), a different sense that only shares words (6 of 8).
- (f) notes are mostly "implied but not named" or "a neighbouring scope", e.g. Portuguese
  urban law for "architecture regulations" or a lab notebook for "keep records of work progress".

## 3 and 4. Course properties and strict precision per course

How properties were measured:
- Each page is split the way the app splits it.
- Sentences are as the judge sees them, after removing repeats.
- No page has an Objectives section: all 12 have Learning outcomes and Contents.
- A bare topic line is a Contents line of at most 8 words once numbering, bullets and
  (references) are removed. This is a word count, not a parse.
- Suggestions are per run, final / original.

| set | course | sentences | contents lines (bare) | suggestions f / o | strict final | strict original | borderline share, final |
|---|---|---|---|---|---|---|---|
| dev | industrial electronics | 26 | 15 (12) | 23.0 / 19.7 | 0.435 | 0.458 | 0.57 |
| dev | maths and statistics | 30 | 22 (22) | 26.0 / 21.7 | 0.654 | 0.692 | 0.35 |
| dev | molecular biology labs | 27 | 9 (4) | 34.3 / 22.0 | 0.583 | 0.591 | 0.39 |
| dev | plurilingual education | 15 | 5 (1) | 16.7 / 13.7 | 0.480 | 0.366 | 0.42 |
| dev | programming fundamentals | 26 | 16 (16) | 22.3 / 15.3 | 0.672 | 0.913 | 0.28 |
| dev | tourism economics | 22 | 12 (10) | 12.0 / 7.0 | 0.417 | 0.571 | 0.58 |
| held-out | fundamentos do design | 9 | 6 (5) | 12.0 / 12.7 | 0.083 | 0.079 | 0.72 |
| held-out | legislação urbanística | 13 | 5 (1) | 16.7 / 10.3 | 0.360 | 0.484 | 0.62 |
| held-out | química agro-florestais | 16 | 10 (10) | 8.7 / 8.3 | 0.462 | 0.440 | 0.50 |
| held-out | fisioterapia | 4 | 1 (1) | 5.0 / 4.0 | 0.200 | 0.250 | 0.73 |
| held-out | história da arquitetura | 11 | 5 (2) | 16.3 / 7.7 | 0.306 | 0.435 | 0.69 |
| held-out | energia nos edifícios | 30 | 24 (23) | 32.7 / 22.3 | 0.276 | 0.358 | 0.68 |

- **Bare topic lines show no pattern.** The Spearman correlation over the 12 courses is 0.12
  with strict precision and −0.13 with the borderline share. Maths and programming are all
  bare lines and score highest; energia is nearly all bare lines and scores low.
- **Page length goes with precision:** ρ 0.61 with strict, −0.67 with the borderline share.
  The number of suggestions does too, at ρ 0.48. But 5 of the 6 held-out pages are short
  (4–16 sentences) while every dev page has 15–30, so with 12 courses this can't be told
  apart from dev versus held-out.
- **No single course drives the held-out average.** Without energia (33 suggestions per
  run), the final system's strict precision is 0.290 [0.16, 0.39] against 0.285 with it. The
  original's is 0.326 [0.15, 0.46] against 0.337.
- **Course by course, the final system is not better on held-out.** It is lower than the
  original on 4 of the 6 held-out courses and on 5 of the 6 dev courses. The biggest drops
  are programming (0.913 → 0.672), tourism (0.571 → 0.417) and história da arquitetura
  (0.435 → 0.306).
- Fundamentos do design is low under both systems (0.08), with the most (e) codes. It has a
  9-sentence page with six short contents headings.

## Conclusion

The check doesn't fit the overfitting reading, because the final system doesn't beat the
original on dev strict precision either. Both systems lose the same 0.27 from dev to
held-out, and wrong suggestions stay rare in all four cells. So, by the reading set in
advance, the cause of the low held-out score is the courses, not the tuning. The tuning's
real effect is more suggestions: about a quarter more fully right ones on dev and a sixth
more on held-out, plus many more borderline ones in both.

On held-out, what makes a suggestion borderline is mostly that the page names a topic
without showing students doing anything with it. The held-out pages are also shorter. On
dev, borderline is mostly about scope (a skill broader than the course).

Limits:
- There are 6 courses per set, so the intervals overlap in every comparison.
- All labels come from one labeller, which is stricter than the author (agreement 0.64,
  κ 0.25 on dev).
- The bare-line measure is a word count.
- The teachers' decisions in the study remain the primary measure.
