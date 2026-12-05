# Reason codes added by blind Claude subagents (5 Dec 2026)

One subagent per course (Claude Opus), given only a file with the course page
(audit.page_of) and that course's rows of results/2026-12-05_overfit_reasons_unlabelled.csv:
the final system's held-out suggestions that Claude labelled borderline or wrong on 3 Dec,
and its dev suggestions that Claude labelled borderline (skill, ESCO definition, cited
sentences, the 3 Dec verdict). No key, no system names, no other labels, no repository or
web access. The labelling rule of 3 Dec, verbatim, for context:


- Read all the cited sentences together, and in their place on the page (find them on the
  page: a heading or list item means what its context makes it mean).
- Judge the skill as its ESCO definition describes it, not by its name alone.
- right: the cited sentences show the course teaches what the definition describes. For a
  knowledge skill: the sentences name or cover the topic. For a skill/competence (an
  activity): the students are shown doing it, or clearly trained to do it.
- borderline: related or partly covered; the topic is only touched, or narrower or broader
  than the definition; for an activity, only the topic is named, not the doing; or too
  generic to be sure.
- wrong: a different sense (shared words only), or the sentences don't support it.
- A "teach X" skill (teaching or instructing others) is right only if the course trains
  teachers (trains its students to teach). A course that teaches X supports X, not "teach X".
- A sentence about the course itself (e.g. "the objectives focus on:", a description of
  its contents or assessment) is not evidence for a skill about curricula, objectives,
  assessment or teaching.

The task, verbatim:

For each row, give the ONE reason code that best explains why the suggestion is not fully
right (the verdict is given; do not change it):
(a) only the topic is named, with no student activity shown;
(b) the skill is broader than what the course shows;
(c) the skill is narrower than, or a specific case of, what the course shows;
(d) a generic or transversal skill;
(e) a different sense that only shares words;
(f) other: say what in reason_note.
If two codes fit, pick the one that decides the verdict. reason_note: at most one short
sentence (required for f, optional otherwise).
