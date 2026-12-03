# Judge rule on course-structure sentences: decision rule

Written on 3 Dec 2026, before the experiment was run.

**Question.** The judge cites sentences that only describe the course itself (its
objectives, contents or assessment, e.g. «Thus, the objectives focus on:») as evidence for
skills about curricula, objectives, assessment or teaching. Does a rule against it help?

**The new prompt** is the current judge prompt (`suggest.SUGGEST_PROMPT`, the 1 Dec
prompt with the course name and the teaching and general-skill rules) with one more rule,
after the others:

> A sentence that only describes the course or its structure (its objectives, contents or
> assessment, e.g. «Thus, the objectives focus on:») is not evidence for a skill about
> curricula, objectives, assessment or teaching.

The exact text is `NEW_RULE` in `eval/judge_structure.py`. The production prompt is not
changed by the experiment.

**Experiment.** The judge only, current prompt vs new prompt, on the 6 dev courses, with
the cached search phrases and candidates of 1 Dec (`results/2026-12-01_judge_batch_candidates.json`:
course_lines_rerank, k=6), batch 30, 3 runs each, the arms' order alternating per run.
Course names as on 1 Dec. Scored with the author's labels (the 93, v3, the 1 Dec batch and
prompt sheets) and one new blind sheet (shuffled, key separate) of every suggestion none of
them covers, which also holds the first-turn suggestions of the 3 Dec audit's 6 held-out
courses that have no label, so that the final replay is fully labelled. Those do not decide.

**Rule (verbatim).** Add the rule only if, on the 6 dev courses (cached phrases and
candidates, batch 30, 3 runs each, current prompt vs new prompt): right per run is at
least the current prompt's; strict precision is at least the current prompt's minus 0.02;
wrong per run is no higher; and the 5 plurilingual teacher-training skills are each still
kept in at least 2 of 3 runs.

Definitions as in `eval/score_judge_prompt.py`: per run, the labelled suggestions of the 6
courses summed; strict precision = right / (right + borderline + wrong), pooled over runs
and courses; an earlier sheet's label wins.

**The 5 plurilingual teacher-training skills** (plurilingual-intercultural-education, all
labelled right; the same as in `docs/judge_prompt_rule.md`): language teaching methods
(89a1fa04-5a83-4c56-9b25-48ef48cdbc69), apply teaching strategies
(59eb177a-2f30-4943-8b30-5f87dd51a80d), apply intercultural teaching strategies
(e3ef4981-2cba-4b34-b273-728c3a33d04f), adapt teaching to target group
(b2a9587a-49a4-4384-b134-0d394be806e3), pedagogy (a117f32c-662b-4dd9-b739-1230dd04cb60).
