# Labelling instructions given to the blind Claude subagents (3 Dec 2026)

One subagent per held-out course (Claude Opus), each given only a file with the course
page (audit.page_of) and that course's rows of results/2026-12-03_judge_structure_unlabelled.csv
(skill, ESCO type and reuse level, ESCO definition, cited sentences). No key, no earlier
labels, no repository or web access. Verbatim rule:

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
