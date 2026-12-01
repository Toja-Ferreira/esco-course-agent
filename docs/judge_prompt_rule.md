# Judge prompt: decision rule

Written on 1 Dec 2026, before the experiment was run.

**Question.** The judge (`SUGGEST_PROMPT`, used by the first turn, search, gap check and
re-check) dropped general skills the course plainly shows ("algorithms", "computer
programming" in Compiladores) and kept "teach X" for courses that teach X. Do two
additions and the course's name help?

**The new prompt** is the current one with:
- the course name given to the judge, before the course sentences;
- (a) "A skill that describes teaching or instructing others (e.g. 'teach mathematics',
  'teach computer science') is supported only if the course trains its students to teach.
  A course that teaches X supports X, not 'teach X'."
- (b) "A general skill is supported when the cited sentences show a specific instance of
  it (e.g. implementing a compiler shows computer programming; finite automata and parsing
  show algorithms). Still cite the sentences."

The exact text is `NEW_PROMPT` in `eval/judge_prompt.py`. The production prompt is not
changed by the experiment.

**Experiment.** The judge only, current prompt vs new prompt, batch 30, 3 runs each, on
the 6 dev courses plus Compiladores, with the candidates of the 1 Dec batch experiment
(course_lines_rerank, k=6, cached phrases). That experiment kept only the candidate
counts, so the candidates are regenerated with the same settings, checked against its
counts and its batch-30 suggestions, and saved. Course names: the dev course files have
none, so the name is derived from the file name ("Tourism Economics"); Compiladores uses
its session's name. Scored with the author's labels (the 93, v3, the batch sheet) and a
new blind sheet for suggestions none of them covers, Compiladores included.

**Rule (verbatim).** Adopt the new prompt only if, on the 6 dev courses
(course_lines_rerank, k=6, batch 30, cached phrases and candidates, 3 runs): right
suggestions per run at least the current prompt's; strict precision at least the current
prompt's minus 0.02; wrong per run no more than the current prompt's; and every teaching
skill I labelled right in plurilingual-intercultural-education is still kept in at least
2 of 3 runs. Compiladores is reported separately and doesn't decide.

**The teaching skills labelled right in plurilingual-intercultural-education**, fixed
before the run (from `results/2026-11-26_labels_human.csv` and
`results/2026-11-27_replay_new_unlabelled_v3.csv`; the batch sheet has none): language
teaching methods, apply teaching strategies, apply intercultural teaching strategies,
adapt teaching to target group, pedagogy.
