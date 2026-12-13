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

### 11 Dec 2026: the review design

In force from its release commit (rule 2), committed before the first invitation. The author settled the headline measure, the
limits in A4 and A7, and what happens to "not sure" at Finish on 11 Dec 2026. Written before any
study session exists: no study data had been seen. The sessions saved so far are tests by the team.

**To fill in before the first invitation**
- Study dates (rule 1): **14 to 20 December 2026**, both days included.
- Release commit the study runs on (rule 2): **536554a** (master after PR #15; replaces 1608711, which has no review).
  7ebf8a3 (master after PR #13) was the first release, superseded on 12–13 Dec by display fixes before any data.
- The team's code (rule 3a): the author's, the only one. The author has one POF account, an administrator, with
  the code beginning `800536`; there is no separate test account. The full code goes to the analysis (`--team`).
- The code files of the invited and of the pilot participants (A6; `docs/study_runbook.md`): `results/invited_codes.txt`
  and `results/pilot_codes.txt`, gitignored, kept on the study server only.
- The contact (A8), in the setting `STUDY_CONTACT`: the author's University of Aveiro email, shown on the start screen
  and in the invitation. Without the setting the start screen says "[por preencher]" / "[to fill in]".
  The data is kept until the results are published: no date to set.

**Approval.** The supervisor approved the data note (A8) on or before 11 Dec 2026. There was no formal ethics review.

#### A0. The study is on course units (UC)

**12 Dec 2026, a pre-data change requested by the project after the pilot,** before any study session. On 11 Dec the
study had moved to microcredentials (the rows marked "reverted" in A9); it is back on course units ("unidades
curriculares", UC), as this plan was written for. "Course", "course unit", "UC" and "page" mean what they say:
`course_name` holds the course unit's name, and page length (2.6) is the length of the text the teacher pasted.

- **What the teacher pastes:** the course unit's page in English, the whole page or only its learning outcomes,
  then its contents. A whole page is split by its headings: only the objectives, learning outcomes and contents
  are kept. Each part is checked for Portuguese, as in the first design. A page with no contents goes on without them.
- The review design itself (A1 to A10) is unchanged: cards, cap, order, question options and measures. Only the
  noun and the intake change back.
- The limitation that the order and the cap were tested on course units, not on microcredentials, no longer
  applies: the study is on course units again (`docs/ranking_cap_rule.md`).

#### A1. Why the design changes

In the first design "kept" mixed two things: the suggestion is correct, and the teacher wants it on
the list. Keeping took one click, or one for all; removing needed a reason. What the conversation
changed could not be separated from the first decision. Teachers now answer one question about each
reviewed skill before the conversation starts.

#### A2. Phases of a session, and what each measures

| Phase | The teacher | Measures |
|---|---|---|
| 1. Course unit and expected skills | names the course unit, writes the skills they expect, pastes the English page (whole, or the learning outcomes and contents) | context: expected skills, ESCO familiarity, text length |
| 2. Review | answers one question per card, up to 17 cards (top 12, up to 4 from ranks 13–20, up to 1 from 21+), with no chat | **the primary measure**; answers by rank and position; answer times; the list after the review |
| 3. Conversation | asks, adds or removes skills, asks for occupations or text | what the conversation changes; text changes; grounding of replies |
| 4. Finish | confirms the list, answers the questionnaire | the final list; SUS and statements; open answers |

The review can't be skipped when there are suggestions. It survives a page reload and a language switch.

**What this design can't show:** how teachers would use the tool on their own. It is a guided review. Its
second answer also draws attention to the text, so text changes are not reported as spontaneous.

#### A3. The review question

Shown with the skill's name, its ESCO definition and every cited sentence, in the session's language.

- PT: "A UC ensina esta competência, tal como a ESCO a define?"
- EN: "Does the course unit teach this skill, as ESCO defines it?"

| Code | PT | EN | On the list |
|---|---|---|---|
| `yes_shown` | Sim, e o texto mostra-o | Yes, and the text shows it | yes |
| `yes_not_shown` | Sim, mas o texto não o mostra | Yes, but the text doesn't show it | yes, marked as not in the text |
| `partly` | Só em parte: ensina algo próximo | Only partly: it teaches something close | no |
| `no` | Não | No | no |
| `not_sure` (a smaller option) | Não sei | Not sure | no (left undecided) |

- After `no`, an optional tick: "O texto diz que sim, mas está errado ou desatualizado" / "The text says
  so, but it is wrong or out of date".
- Each card shows whether the skill goes on the list. That follows from the answer; the teacher can change
  it, and the change is saved as an override. The list is therefore influenced by a default, so it is
  not the primary measure.
- Teachers can go back and change an answer until they end the review. The last answer counts; changes
  are reported.

#### A4. Which suggestions are reviewed: the cap

- **Order:** the skills the contrast step v3 (prompt sha256 `d9dc92ef8f41`, commit bd08817) does not call
  "related", then the ones it does; inside each part, by the linker's combined ranks, the sum of
  1 / (10 + rank) over the searches that found the skill. Ties keep the app's order. v3 deletes nothing.
  Confirmed on fresh units (`docs/ranking_cap_rule.md`, findings of 11 Dec 2026).
- **If v3 fails:** a group whose call fails counts as kept, as in the test. If the whole step fails, the
  order is the ranks alone. Both are logged and reported.
- **Cards, up to 17 cards (top 12, up to 4 from ranks 13–20, up to 1 from 21+):** the first 12, plus **4 drawn at random from ranks 13-20** and **1 from rank 21 on**;
  fewer if a band holds fewer. They are mixed and shown in the text's order, unmarked, so rank and position are
  not confounded and the teacher doesn't know which were drawn.
- **Draw:** one `random.Random(seed)`, with a new seed per first turn, saved in the session file: first 4 from
  ranks 13-20, then 1 from rank 21 on, each with `sample(the band in rank order, how many)`. Every suggestion is
  saved with its rank, v3 verdict and probability of being shown: 1 for the first 12, min(4, R) / R for each of the
  R suggestions in ranks 13-20 (4 / 8 when the band is full), and 1 / R for each of the R from rank 21 on.
- **Weights:** a card counts 1 / its probability: 1 for the first 12, 2 for ranks 13-20 when the band is full,
  and R for the one card from rank 21 on. A session's weights add up to its number of suggestions.
- The suggestions not reviewed appear after the review under "Mais sugestões (n)" / "More suggestions (n)".

**Raising N, from 12 to 20.** The test confirmed the order, not the number 12. After the study, compare the share of
`yes_shown` on **ranks 13-20** (weighted) with the share on **ranks 9-12**. If it is at most **0.10** lower,
ranks 13-20 are right "nearly as often", which speaks for showing **20**: the whole band that was compared.
**With this sample that is descriptive, not a test:** 12 sessions give at most 48 cards from each side, enough to
see a large loss, not to settle N, and the cards of one session are not independent. It is reported with both n
and the interval of the difference, and N is not changed on this result alone. The card from rank 21 on is not part
of the comparison: at most 12 in all, they show only whether anything worth keeping is left that far down.

#### A5. Measures

**Primary (replaces 2.1's acceptance):** the share of the **first 12** answered `yes_shown`, unweighted: what
the capped system shows. Every one of them with an answer is in the denominator, `not_sure` included.
Pooled over sessions, 95% bootstrap over participants (section 3), and the median per session.

**Secondary**
- The same share over the whole list, weighted as in A4: an estimate of the share of *all* first-turn
  suggestions that the teacher would answer so. It is noisy on long lists, where the one
  card from rank 21 on stands for all of them: with 31 suggestions it counts 11. The share of all cards, unweighted, is given beside it.
- All "Yes" answers (`yes_shown` or `yes_not_shown`) and the share of every answer, in the same three ways.
- "Not sure" at Finish: the skills answered `not_sure` and still undecided are offered once more in the Finish
  dialog, to add to the list or not. How many were offered and how many added is saved and reported apart from the
  review; the answer stays `not_sure` in every share above. An addition counts in the final list, in phase `finish`.
- The list after the review: its length, and the overrides in each direction.
- The final list: its length, and the skills added and removed after the review.
- Acceptance as defined in 2.1, on the reviewed skills' final status. It is no longer comparable with a
  session of the first design, because the list now follows from the answers.
- `no` answers with the tick "The text says so, but it is wrong or out of date": errors of the text, not of the system. Counted separately and
  kept in the denominators.
- Position (2.3): `yes_shown` by third of the position among the cards, and by rank (1-4, 5-8, 9-12, 13-20, 21 on).
- Answer time per card, by answer and by position; answers changed.

- **Time per phase:** the minutes the page was in view on the start screen, while pasting the text and waiting,
  in the review, in the conversation and in the questionnaire. Medians, over the sessions with a completed review
  (the questionnaire: those that answered it). A hidden or closed page doesn't count; leaving it open does.
- **Skipping the conversation:** how many teachers finished without writing a message, and how many of those
  sessions still changed the list with its buttons.

**2.2 (why skills were removed)** applies to removals in the conversation only. The review's answers
replace reasons for the first list.

**The conversation, measured separately.** Every change to the list is saved with its phase: `review`,
`chat` (the conversation and the list's buttons) or `finish` (the last check). Reported per phase: added,
removed, put back; what the conversation changed between the list after the review and the final list;
skills added from "More suggestions"; text changes (2.4, 2.5); and the share of sessions that used the
conversation at all.
- **A decision made by the assistant in the conversation counts only if the teacher asked for it.** The
  author reads the teacher's message before each one and codes it yes or no, on a sheet the script writes.
  Those coded no are left out of the conversation's changes and reported as errors of the assistant.
  Buttons always count.
- **Grounding flags** (an automatic check on each reply) are classified by hand, real problem or false
  alarm, on a sheet. Only real problems are reported as such; the raw count is given too.

**Context only:** how many skills teachers expected (2.8). Teachers are asked for the main ones,
"about 5; more if you want", in their own words, starting from 3 empty fields. One outcome can match several
ESCO skills, so this count confirms neither N nor the suggestions.

**Questionnaire (2.7):** the evidence statement now says the sentence "helped me answer"; the evidence and
conversation statements get "I didn't use it", counted as not applicable. The comparison with POF's
skill picker is kept, reworded: POF is "the University's platform for course unit pages". The three comments are marked optional, as they always were. SUS is unchanged.
- **The comparison with POF (`vs_pof`)** is analysed only among the teachers who didn't answer "not applicable". How
  many did is reported. It is descriptive only: few answers are expected.

**Exploratory,** reported as such
- Agreement between teachers' answers and labels of the same skills made blind to them, after the study,
  by the author and by Claude. Mapping: `yes_shown` = right; `yes_not_shown` and `partly` = borderline;
  `no` = wrong; `not_sure` left out. Raw agreement, kappa and AC1.
- The contrast step's versions v2 and v3, run offline on the study's suggestions: the answers given to
  the skills each would drop.

#### A6. Which sessions count (changes to section 1)

- **Rule 3, people.** In this order: (3a) login `typed`, a team code or a pilot
  participant's code (António, and the teacher of the 11 Dec pilot): **left out**, even if invited. (3b) Not
  invited: left out. There is no "insider" category. If someone else who knew the system turns out to be
  invited, that is written here before their session.
- **How "invited" is decided.** A participant's code is computed from the email, as the app does it, with the app's
  secret salt. The codes of the invited emails are computed on the VM (`eval/invite_codes.py`) and kept in a private
  file that git ignores; the pilot participants' codes in another. The analysis reads both files (`--invited`,
  `--pilot`) and reports only how many codes each has. **No email enters the repository.** If someone signs in with
  another address than the one invited, the code of that address is added to the file, and how many times that
  happened is reported.
- **Rule 4 is split:**
  - *The first turn failed* and no later attempt worked: a degraded session, reported, in no measure.
  - *Nothing was suggested:* the review is skipped. Reported with the text's length, in no share; it
    counts as a session in which the system had nothing to offer.
  - *No text was given:* reported.
- **Rule 5, how far the session went:**
  - A completed review counts for the review's measures **even without Finish.**
  - An incomplete review is reported (how many cards answered, of how many) and left out of the measures.
  - The final list, the conversation's changes and the questionnaire need Finish, as before.
- **Rule 6, repeats:** the first session of a participant and course *with a completed review* counts.

#### A7. Sensitivity analyses

The primary and the secondary shares are also given without:
1. sessions with `linker.degraded`, and sessions in which v3 failed, wholly or for a group;
2. teachers who answered `not_sure` on **more than 30%** of their reviewed skills (6 or more of up to 17 cards (top 12, up to 4 from ranks 13–20, up to 1 from 21+); with fewer cards, the same 30%);
3. fast or identical answers: sessions with a median answer time under **3 seconds** per card, or with the
   same answer on every card when there are 5 or more. This limit serves the sensitivity analysis only: no
   session is excluded from the main results for it.

Answer time is the time the card was on a visible page before its first answer. A reload starts the
card's time again; reloaded sessions are listed.

#### A8. Participants' data

What the start screen and the invitation tell teachers (wording in `docs/study_texts.md`). On the start screen, one short
line is always shown (stored under a code, not the email); the full note is one click away under "Detalhes" / "Details",
and is in the invitation.
- **Who processes it.** The course unit's name and text and the conversation are sent to DeepSeek, a third party outside the
  European Union, which runs the language model. The expected skills, the review's answers and the questionnaire
  are not sent as such (an expected skill is sent only if the teacher clicks "Ask ESCO" on it, as a chat message; A10); the assistant is told which skills are on the list, and which are not, as that is
  needed for the conversation.
- **What the study stores,** one file per session: the course unit's name and text, the expected skills, the
  review's answers and times, the conversation, the list and its changes, what was opened on the screen, the
  questionnaire, the teacher's role in POF and whether they had used ESCO, the language used, and a code derived from the
  email. Not the email itself. Everything the teacher pastes is stored as written, text the intake refuses included.
- **For how long:** until the results are published (a criterion, not a date). Then the session files are deleted;
  this plan's results stay.
- **Contact:** the author's University of Aveiro email, shown on the start screen and in the invitation (`STUDY_CONTACT`).

The supervisor approved this note; there was no formal ethics review. Still to write down: what DeepSeek keeps and for
how long under its own terms, and how a participant asks for their data to be deleted.

- **A second copy, in Langfuse** (a tracing tool), not mentioned on screen. The pilot and the study run with tracing on,
  to find errors in the assistant. Langfuse runs on the same University server as the app, so nothing goes to another
  company. For each turn it
  holds the course unit's text, the conversation, the prompts and replies of the model, the skill list with the review's
  answers, times and costs, with the session's id and the participant's code, **never the email**. Not the expected skills
  or the questionnaire. Only the research team has access. This copy is deleted **one month after the study ends, by 20 January 2027**
  (the traces with environment `study`; runbook, 5.5), long before the session files.
- **No measure uses the traces:** the analysis reads the session files only. A failure of Langfuse can lose traces, never a
  session.
- Tracing was decided after the supervisor approved the data note. The note's wording to teachers is still true, as it
  says what is stored and until when, and this copy is kept for a shorter time. Supervisor informed by email on 12 Dec 2026.

#### A9. Pilot

Two steps before the first invitation. **Neither counts in the study.**

**1. Technical dry run, not the pilot.** Claude agents that are told nothing about the code, the design or the
measures go through the whole session as a teacher would, in a browser on the laptop: in PT and EN, with a
normal page, a page with about 40 suggestions, a page with no suggestions, and a reload in the middle of the
review. They report flows that break and texts that are unclear. Their answers are not data of any kind: not
labels, not teachers' answers, not times.

**2. Human pilot.** António. It runs inside the real
POF and measures the time per phase (A5) and where people get confused. **Pilot participants, António and the
teacher of pilot 1 below, don't take part in the study:** their codes are left out by rule 3a.

**What the pilot may change:** wording, layout, and the number of review cards if the review takes over
**12 minutes**.

**What it may not change:** the review question, the measures, or the cap logic (the order, the first 12, the random
draws by band and their weights). Fewer cards therefore means fewer drawn cards, since the primary measure
needs the first 12.

**Every change made after the pilot** is dated and listed here, before the first invitation:

**Pilot 1, 11 Dec:** one teacher, inside POF, with the first design (before this amendment), so it says nothing
about the review or its time. It doesn't count in the study. The dry run was the same day, with this design.

| Date | Change | Why |
|---|---|---|
| 11 Dec | The start screen says the page's text must be in English and the conversation can be in Portuguese or English | pilot 1 |
| 11 Dec | Expected skills: the assistant doesn't see the list; it is only used afterwards, for comparison | pilot 1 |
| 11 Dec | Expected skills: "List the main skills, about 5; more if you want", instead of at most 5. Still 3 empty fields and a button to add more. The session takes about 25 minutes with about 5 skills, up to about 35 with a dozen (an estimate) | pilot 1: the teacher listed 13 |
| 11 Dec | In the conversation, the teacher's own list comes back, with "Ask ESCO" on each item (A10) | pilot 1: the teacher wrote the list and never saw it again |
| 11 Dec | Closing questions: "I didn't use it" for the evidence statement, what POF is, all comments marked optional, gender-neutral Portuguese | dry run |
| 11 Dec | Closing questions: the thank-you screen and missing answers are brought into view, ratings work with the keyboard, a reload keeps the answers | dry run |
| 11 Dec | A page with no suggestions: "there is no other text" is accepted in a sentence; step 2 is not ticked; the empty list says what to do | dry run |
| 11 Dec | After the review the list is numbered 1, 2, 3..., and every skill keeps its number to the end | dry run |
| 11 Dec | Labels: a skill answered "Yes, but the page doesn't show it" says so, instead of "not in the text"; a skill answered "Only partly" is "not on the list", not "removed"; text for something already taught is not called a change to the course unit | dry run |
| 11 Dec | Text changes: a numbered text gets a free number and its place in the order; a new draft for the same skill replaces the undecided one | dry run |
| 11 Dec | Occupations with none of their essential skills on the list go last | dry run |
| 11 Dec | The warning on a reply names the quote that wasn't found; quotes keep their section numbers; searches are shown in English in English sessions | dry run |
| 11 Dec | "Keep all" names the numbers, so it leaves out skills answered "Not sure" | dry run |
| 11 Dec | "Before you finish" shows definitions and undecided text changes; "Next" is always in view; the start screen gives the total time; "course unit" throughout | dry run |

None of the changes above touches the review question, the cap, the order of the suggestions or the measures.

**Changes before the pilot of this design, for the study's population.** Decided by the author on 11 Dec 2026.

| Date | Change | Why |
|---|---|---|
| 11 Dec (reverted 12 Dec) | The start asks for the English learning outcomes, then the English contents, and says where they are in the proposal. The text is checked line by line for Portuguese. A whole proposal or mixed text gets a message saying what to paste. "Não tenho" / "none" for missing English contents | the study's population is microcredentials, whose proposals mix Portuguese and English; the teacher only pastes the English outcomes and contents |
| 11 Dec (reverted 12 Dec) | "Microcredential" instead of "course unit" in every text, **the review question included: only its noun changes** | the study's population is microcredentials |
| 11 Dec (reverted 12 Dec) | "The text" instead of "the page" in the answers to the review question and their labels; "the proposal" where the teacher applies a text change | a microcredential has a proposal, not a page; the teacher only pastes the English outcomes and contents |
| 11 Dec (reverted 12 Dec) | The comparison with POF is reworded for microcredentials, with "not applicable", and analysed only among those who didn't choose it | the study's population is microcredentials; few of these teachers are expected to have used POF's picker |
| 11 Dec | Pilot participants are left out, and the category "insider, flagged" is dropped, with its sensitivity analysis | decided by the author: no one else qualifies |
| 11 Dec | Removing a skill closes its undecided text changes; they open again if the skill is put back. They are counted apart, not as rejected by the teacher, so the share of accepted changes (2.4) keeps its definition | dry run: they stayed "to decide" |
| 11 Dec | A skill the teacher leaves undecided in the conversation is shown in the list as suggested, undecided, and asked about at Finish | dry run: the assistant said so, but the list didn't show it |
| 11 Dec | Tracing is on for the pilot and the study (A8); this plan said off | decided by the author: to find errors in the assistant |
| 11 Dec | "Finish" pressed during a reply says so and opens when the reply ends; a button's message no longer wipes what the teacher was writing; an answered question is no longer red | dry run |

The answers' codes, the cap, the order of the suggestions and the measures stay the same.

**Back to course units: 12 Dec 2026, before any study session, requested by the project after the pilot** (A0).

| Date | Change | Why |
|---|---|---|
| 12 Dec | The study is on course units again: "unidade curricular" / "UC" and "course unit" in every text, the review question included ("A UC ensina esta competência, tal como a ESCO a define?"), with the same options | requested by the project after the pilot |
| 12 Dec | The intake of the first design comes back: the whole English page or only the learning outcomes, then the contents; a whole page is split by its headings, keeping the objectives, learning outcomes and contents; each part is checked for Portuguese | course unit pages are in English in POF and have these headings |
| 12 Dec | The comparison with POF says "the University's platform for course unit pages"; its "not applicable" answer stays, and so does its analysis among those who didn't choose it | a teacher may still not have used POF's picker |

**From the pilot: 12 Dec 2026, before any study session** (pilot of 12 Dec and the revert's follow-ups).

| Date | Change | Why |
|---|---|---|
| 12 Dec | The assistant opens in English unless the teacher chose Portuguese (the PT/EN switch, in POF's top bar inside POF and on the start screen outside it; the choice is remembered in the browser). A change of POF's own toggle during a session still switches it. The session file records the language at the start (`language_at_start`), every switch with its phase (`language_switches`: time, from, to, `stage`, turns), the language at the end (`language`) and the SUS version (`answers.sus_language`) | pilot: a Portuguese screen with English input was confusing |
| 12 Dec | The answers and their labels say "the text", not "the page": "Sim, e o texto mostra-o" / "Yes, and the text shows it", "Sim, mas o texto não o mostra" / "Yes, but the text doesn't show it", the tick "O texto diz que sim, mas está errado ou desatualizado" / "The text says so, but it is wrong or out of date", and the labels that repeat them. Where a text change is applied, it is still "the page" | the teacher may paste only the learning outcomes and contents, not the whole page |
| 12 Dec | The intake's length cap goes from 6,500 to 20,500 characters, so a whole English page is split instead of refused | a long page was refused before its headings were read |
| 12 Dec | On the start screen, in this design only, the label above the expected skills says "Que competências desenvolve esta UC?" (EN unchanged: "Which skills does this course unit develop?") | in one line, "Continuar" stays in view at 1366×768 |
| 12 Dec | "Não se aplica (nunca o usei)" / "Not applicable (I have never used it)" stays on the comparison with POF | a teacher may not have used POF's picker |
| 12 Dec | In the conversation, a skill a search has just found is described to the assistant as "found just now by this search, new to the teacher, not decided", no longer "suggested, not decided". Wording only: what is found, offered, logged and counted is unchanged | pilot: the reply called two newly found skills "already suggested" |
| 12 Dec | **Descriptive count, added before any study data:** skills the first turn's judge rejected that a search in the conversation then returned as supported by the text, and how many of them the teacher kept on the final list; per session and in total (`refound_in_chat`). No test, no effect on any other measure | pilot: the judge's verdict depends on the candidates judged with it |
| 12 Dec | Text the intake refuses (for example a page in Portuguese) is stored whole, like every message; the 300-character cut of a refused proposal is gone with the microcredential intake (A8) | there is no whole proposal to refuse |

**From the release check: 12 Dec 2026, before any study session** (the release, 7ebf8a3, checked in POF). Display fixes,
not design changes: what is suggested, asked, logged and counted is unchanged.

| Date | Change | Reason |
|---|---|---|
| 12 Dec | ESCO's names and definitions are shown as plain text: Portuguese ESCO marks foreign words in italics with HTML tags (12 definitions and 2 names, for example `<i>software</i>`), and 3 English definitions have `&amp;`; these were shown literally. Everywhere they are shown or given to the assistant: the review cards, the list, the search results, the Finish dialog and the result. Search, the judge and the session files keep ESCO's text as it is | a Portuguese card showed `<i>software</i>` |
| 12 Dec | Inside POF, the assistant's PT/EN switch is the only language control on its page: POF's own sidebar toggle is hidden there (it comes back on POF's other pages, and POF's language is not changed). English stays the default | POF's toggle said PT while the assistant was in English |
| 12 Dec | While the teacher pastes the text, the list panel (still empty) is not shown: the chat and its box are centred at a reading width (780 px). The panel appears when the conversation starts; the review and the conversation look as before | the empty panel took half the screen |
| 12 Dec | Short transitions (150–250 ms, CSS only, none under reduced motion): the review fades in, a new card slides in from the side it comes from, the list slides in with the conversation, new messages and new skills on the list rise into place. Nothing waits for them. A card's "seconds" count from the end of its transition (200 ms; at once under reduced motion); an answer given during it is kept, with the time so far. `phase_seconds` of the review and of the conversation count likewise from the end of their transition (200 and 240 ms) | the screen jumped between phases and cards; a change of card was easy to miss |

Everything else of the review design stays: cards, cap, order, question options, phases, the own list (A10), the data
note (A8) and the questionnaire's structure. The answers' codes are unchanged; the session file gains `language_at_start`.

#### A10. The teacher's own list in the conversation

**Decided by the author on 11 Dec 2026, before the first invitation.**

- **What changed.** In the conversation (phase 3) the list the teacher wrote on the start screen is shown again, read-only,
  above the skill list ("A sua lista" / "Your list"). Each item has a button, "Perguntar à ESCO" / "Ask ESCO", that sends a
  normal chat message: «A ESCO tem uma competência para "…"?» / «Does ESCO have a skill for "…"?». The item is then marked
  as asked. The assistant sees an item only if the teacher clicks it or writes it, so the start screen's "the assistant
  doesn't see this list" stays true. Each click is saved in the session file (`ui`: kind `ask_expected`, the item's
  number, the time); the message carries `from_button: ask_expected`.
- **Why.** Pilot 1: the teacher wrote the list and never saw it again, and felt it was wasted effort.
- **What it can and can't change.** The review (phase 2, the primary measure, A5) comes before it and is untouched. The
  first-turn suggestions are fixed before it. It can raise the coverage of expected lines (2.8) through skills added in
  the conversation, and the share of sessions that used the conversation (A5).
- **How the analysis treats it.** Reported apart (`A10 own list in the conversation`): clicks, sessions with a click,
  items asked, and **final-list skills added just after a click** (their last decision in the conversation is "keep",
  and one of the teacher's last two messages before it was a click). 2.8's coverage is reported both ways: by the
  first-turn suggestions (unaffected) and over the final list, with the skills added after a click given apart. A click is
  the teacher asking: its decisions count, as buttons do (A5).

### 13 Dec 2026: decision rule, prediction, minimum n and coverage

Written on 13 Dec 2026, before any study session: no study data had been seen. The release stays **536554a** (rule 2);
nothing in the app changes. The thresholds and the prediction come from committed label results only
(`docs/ranking_cap_rule.md`, `results/2026-12-10_ranking_test_scores.json`); the pilot sessions were not used. The
script computes every number below (`eval/study_analysis.py`, keys beginning `B`).

#### B1. Decision rule and prediction for the primary measure

The primary measure is A5's: the pooled share of the first 12 cards answered `yes_shown` ("Yes, and the text shows it").

- **Supported** if the pooled share is at least **0.50** and the lower bound of its 95% interval is at least **0.40**.
- **Undermined** if the upper bound is below **0.40**.
- **Inconclusive** otherwise.
- The interval that decides is the percentile bootstrap over participants (section 3). The t interval of B5 is
  reported beside it but doesn't decide.
- **Stated prediction:** a pooled share of **0.50–0.56**. It comes from the committed top-12 strict precision on fresh
  units (0.507 with the author's labels, 0.564 with Claude's). The report says whether the interval contains this
  whole range.

#### B2. Minimum number of participants

- Pooled intervals are given only with **8 or more participants**, and B1 is applied only then. This holds for every
  pooled interval, sensitivity analyses (A7) included.
- With fewer, the report gives per-session results only and calls the study a **feasibility study**. The script then
  leaves out every interval and gives no decision.
- The report gives the number of teachers invited, from the invitations sent. The code file can hold more codes than
  people, because an address a teacher actually signed in with is added (A6).

#### B3. Coverage of the expected skills: the main recall measure

- **Main recall measure:** how well the expected skills (`expected_skills_list`) are covered by the list at the end of
  the review. This is the list before the conversation (`review.list`), from every completed review, finished or not (A6).
- **Codes, one per expected line:** **same**, **narrower**, **broader** or **absent**, under this written rule:
  - *same:* a skill on the list names what the line describes, at about the same breadth;
  - *narrower:* the best matching skill covers only part of what the line describes;
  - *broader:* the best matching skill is a more general skill that includes the line;
  - *absent:* no skill on the list matches the line.
  - If several skills match, the line takes the first code in this order: same, narrower, broader.
- **Blind coding:** the author codes the lines on a sheet (`review_coverage.csv`) that shows only the expected line and
  the skill names on the list, sorted alphabetically. The rows of all sessions are shuffled together (seed 0). The sheet
  shows no session, participant, answer or other outcome. A separate key file (`review_coverage_key.csv`) joins the rows
  back after coding.
- **Reported:** the share of lines with each code, and the share covered (same, narrower or broader), pooled.
- **Secondary:** 2.8's coverage over the final list stays, reported with and without the skills added just after an
  "Ask ESCO" click (A10). On the expected-lines sheet such skills are listed in their own column, and the line is coded
  a second time without them.

#### B4. Two named secondary measures (descriptive, no tests)

- The share of `yes_shown` among all "Yes" answers (`yes_shown` or `yes_not_shown`), over all cards, unweighted.
- The share of `no` among the first 12 cards.

#### B5. Rules settled before the data

- **Repeats:** for the same participant and course unit, the first session counts, which is the first with a completed
  review (A6, rule 6, unchanged).
- **Pooling:** the share is a ratio over all cards, as in A5. Beside it the report gives the mean of the session shares
  and a plot of every session's share (from the script's `per_session`).
- **Intervals:** the percentile bootstrap over participants (section 3), plus a t interval on participant means. A
  participant's share uses all of their first-12 cards. Both are reported.
- **Agreement:** answers are mapped to right, borderline or wrong before any κ is computed, and the mapping is A5's:
  `yes_shown` is right; `yes_not_shown` and `partly` are borderline; `no` is wrong; `not_sure` is left out. It is not
  changed after seeing the labels.
- **Weighted shares:** normalised by the sum of the weights (A4). Reported with and without the cards from rank 21 on.

#### B6. Claude's blind labels of the study's suggestions

For A5's agreement analysis, Claude gets only two things for each session:

- the course text as the judge read it (`agent.course`), which is the public course unit page's objectives,
  learning outcomes and contents;
- the suggestions, with their ESCO names and definitions, looked up by URI.

Claude never gets the conversation, the answers, the lists, the participant's code, the session's file name or any
other identifier.

#### B7. Wording

- Figures from labels, not from teachers, are described as "likely optimistic", not as an "upper bound".
- No text says the study tests something that no measure in this plan covers.
- Checked on 13 Dec in this plan and in `docs/study_texts.md`: no such claim was found. 2.9's "upper bound" stays,
  because it is about cost at peak prices, which really is an upper bound.
