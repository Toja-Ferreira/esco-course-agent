# Teacher study: analysis plan

Written on 5 Dec 2026, before any study session exists. The data are the session files the
web app saves (`results/sessions/` on the VM), one file per session: one teacher, one course
unit. The pre-study and pilot sessions are test data, not study data.

`eval/study_analysis.py` computes every number below from a folder of session files. Any
change to this plan after this commit is added under **Amendments** with its date, and says
whether study data had been seen. An analysis not in this plan is reported as post hoc.

## 1. Which sessions count

Applied in this order. The report gives how many sessions each rule removed.

1. **Study window.** Sessions started (`started`) from the study's first invitation to its
   close. Both dates go into the amendments before the first invitation is sent.
2. **Study release.** `app_version.commit` is the release the study runs on: 1608711, or a
   later release named in an amendment before its first study session.
3. **Not a teacher.** `login` is `typed` (local development; the study deployment requires a
   university or POF login), or `participant` is one of the research team's codes (listed in
   the amendments before the first invitation). Roles are not used: teachers may hold any
   POF role.
4. **No suggestions.** The session has no `suggested` event (`agent.events`): the teacher never
   gave a course page, or the first turn failed and was not retried. Reported separately:
   which of the two (`first_turn` has a `gave up` without a later `ok`).
5. **Not finished.** `finished` is empty. Reported (how many, after how many turns), and
   left out of every measure below, which all need the final list.
6. **Repeat.** The same `participant` and the same course (`course_name`, case and spacing
   ignored) as an earlier included session. Only the first finished session counts; repeats
   are reported separately.

Degraded sessions (`linker.degraded`: the reranker fell back or a turn ran on another linker
version) are included. Every measure in 2.1–2.3 is also given without them (sensitivity).

No session is left out for what the teacher decided, wrote or answered.

## 2. Measures

Every number comes with its n (sessions, participants, skills). "Pooled" sums over sessions.

### 2.1 Acceptance of the first turn's suggestions (primary)

- **First-turn suggestions:** the skills with a `shown_position` (the judge's list as first
  shown). Their final status at Finish: **kept** (`agent.skills`), **removed**
  (`agent.rejected`) or **undecided** (`agent.undecided`). A skill removed and kept again
  counts by its final status.
- **Acceptance** (primary) = kept / (kept + removed), per session and pooled.
- **Strict acceptance** = kept / all first-turn suggestions (undecided count as not kept).
- **Undecided share** = undecided / all first-turn suggestions.
- Per course: one row per included session (course, language, suggestions, kept, removed,
  undecided, acceptance).
- Overall: the pooled shares with 95% CIs, and the median of the per-session acceptance.
- Skills added later in the conversation (no `shown_position`) are counted separately
  (added, kept, removed): they are not the judge's first list.

### 2.2 Why skills were removed

- Over removed first-turn suggestions: the share of each `reject_reason`: `not_in_text`,
  `not_taught`, `misleading_name`, `other` (and none recorded), pooled and per session.
- `not_in_text` / removed is the teacher-judged evidence failure: the cited sentence does not
  show the skill.
- The notes given with `other` are coded by hand after the study: categories formed from the
  notes, each note in one category, all notes quoted in the report.
- Removals of later-added skills: the same table, separately.

### 2.3 Position in the list

The first list is ordered course-specific skills first, then transversal ones, each group in
page order, so a position effect and those two orderings are confounded. Exploratory.

- Normalised position p = (`shown_position` − 1) / (n − 1), with n the session's number of
  first-turn suggestions; sessions with n < 2 are left out. Decided suggestions only (kept or
  removed).
- Removal rate (removed / decided) by third of p (p < 1/3, 1/3 ≤ p < 2/3, p ≥ 2/3), pooled.
- Test: the difference in mean p between removed and kept suggestions; permutation test that
  shuffles kept/removed within each session (10,000 permutations, seed 0, two-sided).
- The same within course-specific suggestions only (positions renumbered within the group),
  and the removal rate of transversal vs course-specific suggestions.
- Place in the page: the first cited sentence (`first_sentence`) / the page's sentence count,
  removal rate by third (the lost-in-the-middle check of 23 Nov).

### 2.4 Text changes

- Per session, from `agent.text_changes`: drafted (all), passed the check (`verified`),
  failed the check, then by final status: accepted, rejected, left proposed or failed.
  Accepted in the teacher's own wording (`edited_by_teacher`); mode (`show`, `teach`).
- Change acceptance = accepted / (accepted + rejected), pooled.
- Share of sessions with at least one change drafted, and with at least one accepted.

### 2.5 Skills from accepted text changes

- Skills on the final list whose evidence is an accepted change: its target (the skill it was
  written for) or found in its text by the re-check after it was accepted (`source`
  "accepted change N"; target vs re-check from `text_change` and `origin`).
- Per session and pooled: how many, and their share of the final list.

### 2.6 Page length and removals

- Page length = the number of sentences in the course text the judge read (`agent.course`,
  split as the judge splits it).
- Per session: page length vs acceptance (2.1) and vs the `not_in_text` share of decided
  suggestions. Spearman's rho with a 95% CI. Also suggestions per sentence. Exploratory (the
  5 Dec held-out finding: thin pages get more borderline suggestions).

### 2.7 SUS and the statements

- `answers.sus_score` (standard scoring, 0–100) for each included session with answers; one
  per participant (their first included session; the others reported).
- Mean, SD, median, 95% CI, and the share at or above 68 (the usual average). The language of
  the items (`answers.sus_language`: the validated European Portuguese version or English).
- Each statement (`evidence`, `conversation`, `added_value`, `text_suggestions`, `vs_pof`):
  the count at each point 1–5 and "not applicable", and the median of 1–5.
- The open answers are coded by hand like the removal notes and quoted.

### 2.8 Expected skills and the final list

- `expected_skills_list`: the skills the teacher wrote, in their words, before any suggestion.
- Coded by hand after the study, per expected line: covered by a skill on the final list
  (yes / partly / no), and if so whether that skill was a first-turn suggestion or added
  later. Per final-list skill: anticipated (matches an expected line) or not.
- Coded by the author; an independent Claude coder codes the same sheet blind to the author's
  codes; agreement is reported, and the author's codes are used.
- Share of expected lines covered (yes; yes or partly), pooled and per session; share of
  final-list skills not anticipated; expected lines and final-list length per session.

### 2.9 Cost and time

- Cost per session = `usage` (every LLM call, the topic translations included) × DeepSeek's
  deepseek-flash peak prices given by the author on 1 Dec 2026: US$ 0.30 per million input
  tokens, 0.006 cached input, 1.20 output. An upper bound: off-peak is half.
- Session time = `finished` − `started`. First-turn wait = the `suggested` event's time − the
  teacher's last message before it. Teacher turns after the first list.
- Median, IQR and range for each; total cost.

### 2.10 Degraded and failed parts

- Sessions with `linker.degraded`, with `fallback_reason`, the rerank outcomes
  (ok / timeout / turn limit / error) and the version each first turn ran on.
- LLM calls given up or interrupted (`llm_timeouts`), first turns given up and retried
  (`first_turn`), page reloads (`resumed`).
- Counts and shares of included sessions; the sensitivity analysis is in 2.1–2.3.

## 3. Statistics

- Descriptive first. 95% CIs are percentile bootstraps over participants (a teacher's
  sessions resampled together), 10,000 resamples, seed 0, for pooled shares, means and
  Spearman's rho.
- Tests only where named (2.3); exploratory, with no correction for multiple comparisons, and
  reported as such.
- A measure a session cannot give (no answers, no removals) leaves that session out of that
  measure only; the n says so.

## Amendments

None yet.
