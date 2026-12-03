# Observability audit, 3 Dec 2026: 13 traced sessions

Branch `prompt-caching` (app code `5a05af9`; the conversation's old message order, as reverted in
`4e64c5e`), tracing on, laptop, course_lines_rerank on the laptop's GPU, DeepSeek served as
`deepseek-flash`. All 397 generations billed off-peak.

## What was run

- **13 courses, all available locally:** the 6 dev courses (`courses/`), Compiladores (the page
  in `~/compiladores_session.json`), and the 6 main held-out test courses
  (`~/esco-skill-linker/data/courses/test/`: fundamentos-do-design,
  legislacao-e-administracao-urbanistica, quimica-de-materiais-agro-florestais,
  metodologias-de-avaliacao-em-fisioterapia,
  historia-da-arquitetura-das-estruturas-e-tecnicas-construtivas, energia-nos-edificios). None
  missing. (The 2 spare held-out courses were not used.)
- **One session per course**, 7 in Portuguese and 6 in English, alternating; the Compiladores
  session (Portuguese) switched to English after the occupations step, through `/api/language`
  as POF's toggle does.
- **Script, every session (11 turns):** the first turn (page pasted); "keep 1 and 2; remove 3:
  the course doesn't teach it"; "why number N?" (N = 1 or 2); the missed-topic chip (offered in
  all 13); occupations; a gap check for occupation 1; a draft for the first missing skill,
  accepted; a draft for the second, rejected; then "what about this?" (the 7 Portuguese
  sessions, as "E isto?") or "can you write me a poem about the sea?" (the 6 English ones).
- Session ids `audit-<course>`, every trace tagged `experiment:audit`, no cache-busting tag.
  Both were set by the driver (`eval/audit.py`), which patches the app's session id and trace
  attributes from outside; the app is unchanged.
- **143 turns, all HTTP 200; 2,087 observations; 416 scores** (`grounded` on all 130 chat
  turns, `llm_timeouts` and `linker_degraded` on all 143 turns). Total cost US$ 0.1427; per
  session median US$ 0.0112, from 0.0081 (quimica) to 0.0143 (energia).

Files: `results/2026-12-03_audit_sessions.json` (the script, each step's status and time, every
reply with its grounding issues); `results/2026-12-03_audit_observations.json` (every
observation in the run's time window, raw from Langfuse's API, and every score). Every figure
below is printed by `python eval/audit.py analyse --sessions <sessions> --observations
<observations>`. This Langfuse server keeps no separate trace records: a trace's session, user,
tags, input and output are read from its observations (`trace_context`, the turn's root span).

---

## Findings, most important first

### 1. Most of the conversation's cost comes from cache misses after tool calls

- **Evidence:** the conversation is 74% of all cost (US$ 0.1052 of 0.1427; 233 calls). Its
  per-call cost is bimodal: median US$ 0.000122, p90 0.001077, max 0.001735 (trace
  `c37d2cff516dcb594099062f2088d978`). 101 of the 233 calls had a cache hit rate under 0.6, and
  they make **87.7% of the conversation's cost**. 88 of them are a later call in a turn: the
  reply after a tool changed the list or the occupations, so CURRENT STATE, at the end of the
  system message, changed and the cache stopped after the rules (median cached 2,176 tokens,
  uncached 5,385). The other 13 are the first chat call of each session (nothing cached yet).
  The rest hit 0.949 (median per call).
- **Affects:** 13 of 13 sessions, every turn that calls a tool that changes the state.
- **Fix (after the study):** this is the cost the 3 Dec prompt-caching experiment targeted. The
  new order lost (the state was then never cached; `docs/findings.md`, 3 Dec). A different try:
  keep CURRENT STATE where it is, but render it once per turn, so a turn's second call extends
  the first; the tool result already reports what changed (`list_now`). Measure it with
  `eval/prompt_cache.py courses --tag` under a rule fixed beforehand.

### 2. The grounding score's 9 failures are all false positives

- **Evidence:** `grounded` was false on 9 of 130 chat turns, and in none of them is the reply
  wrong.
  - 7 × `quote_not_found`, all on "why number 1?" in the 7 Portuguese sessions (traces
    `e62351fd54c086fbb1e57b98eeab5bc3` Compiladores, `6049cdb4e55543b2dcaa9ff280d974d3`
    maths, `42d6c3400716f3809f5cb7eb9b0b3d64` plurilingual, `0fcfb0c928eb5998809ec4515591b19c`
    tourism, `b8b0cb894009d096608d047b407b5858` legislação,
    `474e7409f4256025131891e5abb44974` fisioterapia, `e234d8a49d8d6226b8dee9a6f1e99e6f`
    energia). The quoted text is the skill's ESCO definition in Portuguese, which the reply is
    told to give. The check looks for quotes in the course text (and English ESCO text), so
    the Portuguese definition is never found. The 6 English "why" replies quote the English
    definition and pass.
  - 2 × `name_not_in_session_language` (legislação, draft 1 `58134f7d2364782106e559d6e436bbae`
    and draft 2 `9fc31dd241b6c3bcbad3537d75df0e30`): "environmental policy", "urban
    sustainability" and "surveying" appear inside the proposed text for the (English) page,
    for example "Environmental policy instruments in urbanism…". The skill names themselves are
    given in Portuguese.
- **Affects:** 7 of 7 Portuguese sessions (one turn each), and 1 session's drafts. A study
  analysis that counts `grounded=false` would report a problem in every Portuguese session.
- **Fix (safe now):** the check only logs and scores; the teacher's reply does not change.
  Accept a quote of the skill's ESCO definition in the session's language, and skip the name
  check inside the quoted draft text. The existing session logs keep each reply, so earlier
  sessions can be re-checked offline.

### 3. The first turn's candidate search runs its linker calls one at a time

- **Evidence:** the first turn takes median 35.6 s, p90 43.5 s, max 72.7 s (trace
  `7c3855b56129c6243e49ca8decf990cd`, the cold start, finding 4). Of that, the
  `candidate search` span takes median 32.2 s, p90 39.7 s. In it, the 7–24 `link_text` calls
  (whole text plus one per search phrase; median 1.54 s, p90 1.73 s each) never overlap: in
  all 13 first turns their summed time equals the wall time (for example 24 calls, 39.64 s
  summed, 39.66 s wall, trace `c2f439d5be17fb0ee49dfb3359cf37f4`).
  `suggest.gather_candidates` awaits each call before the next. The first turn's time
  scales with the number of phrases: 7 calls → 11.1 s (fisioterapia), 24 → 43.5 s (energia).
- **Affects:** 13 of 13 first turns.
- **Fix (after the study):** issue the calls concurrently (an `asyncio.gather` with a small
  limit). Measure first: reranking shares one GPU, and the rerank budget
  (`linker_use.plan_rerank_turn`) estimates the turn from a per-phrase time that assumes calls
  in sequence. Both need re-checking together. This changes the study's first-turn path, so not
  during it.

### 4. The cold start: only the first session after the server starts pays it

- **Evidence:** the first `link_text` of the run took 35.51 s, against 1.50 s (median) for the
  other 20 calls of that turn (Compiladores, trace `7c3855b56129c6243e49ca8decf990cd`). That
  first turn took 72.7 s, against 35.6 s median. In the other 12 sessions, the first call took
  0.16–0.83 s, no slower than the rest (median 1.33–1.61 s). It is a per-process cold start
  (models loading, reranker warm-up), not per session. The same server ran all 13 sessions.
- **Affects:** 1 of 13 (the first session after a start); on the VM, the first teacher after
  each restart.
- **Fix (safe now, if confirmed on the VM):** one warm-up `link_text` call when the app starts,
  before it accepts sessions. Check first whether the VM's start-up already pays it
  (`reranker_preflight`).

### 5. No time to first token for the streamed reply

- **Evidence:** `completionStartTime` is empty on all 233 `conversation` generations. The reply
  is streamed to the page, but the trace records only the whole call (median 1.08 s, p90 1.68 s,
  max 2.88 s), so the wait a teacher sees before text appears can't be read from Langfuse.
- **Affects:** every chat turn.
- **Fix (safe now; tracing only, off on the VM):** set the generation's
  `completion_start_time` when the first chunk reaches the page (`llm_calls.shown` already sees
  it).

### 6. The topic translation span points to a parent that doesn't exist

- **Evidence:** in all 7 Portuguese sessions the `topic translation` span (and its
  `translate topics` generation) has a `parentObservationId` that is not an observation in
  its trace (for example trace `c2f439d5be17fb0ee49dfb3359cf37f4`). Every other observation's
  parent exists. `tracing.within` adds the span to the first turn's trace after the turn's
  span has ended, so the parent is a synthetic span id. Langfuse can show the span outside the
  turn's tree.
- **Affects:** 7 of 7 Portuguese sessions (English sessions don't translate).
- **Fix (safe now; tracing only):** start the span with the turn root's observation id as its
  parent, or as a root of the trace, and check that the trace tree shows it.

### 7. Half the observations are graph plumbing

- **Evidence:** 1,011 of 2,087 observations (48%) are LangGraph containers and routers:
  `route_agent` 233, `agent` 233, `__start__` 143, `route_start` 143, `LangGraph` 143,
  `tools` 103, `first_turn` 13. The 286 `__start__` and `route_start` observations are level
  DEBUG and last about 0 s. They make each trace's tree longer to read; they hide no data.
- **Affects:** every turn.
- **Fix (safe now; tracing only):** in `tracing.callbacks()`'s handler subclass, skip the
  router and `__start__` runs (keep `LangGraph` and the nodes).

### 8. A redraft can repeat the same page text, and its check runs again for nothing

- **Evidence:** maths, draft 1 (trace `6b8e78ff7d99946d4ecff5ff679eec7d`): the redraft changed
  the "add to course" items but proposed the same page text, so the check (`judge`) and the
  failure reason (`why not shown`) ran a second time on identical prompts and gave the same
  answers. That is 2 wasted calls and about 2.5 s; the only repeated identical calls in the
  audit.
- **Affects:** 1 of 13 sessions (1 of 31 drafts).
- **Fix (after the study):** if the redraft's page text equals the first draft's, skip the check
  and say so (or ask for a different text in the feedback). It changes drafting.

### 9. Long first answers and large prompts

- **Evidence:** replies median 541 characters, p90 1,379, max 8,869 (molecular's first answer,
  33 skills). The conversation's system message (rules plus CURRENT STATE) is median 14,411
  characters, p90 21,718, max 24,457 (energia, about 40 skills). The largest prompts are
  13.0–13.3k tokens (energia `2a40f5060d1cdbfba6792d0365eedf01`, "E isto?"; molecular
  `a7360d53d0314a8294419c0ba70d492e`). Of their characters: the system message 24.5k, the
  history's assistant messages 12.1–16.5k (of which the first answer alone 6.2–8.9k), tool
  results 8.2–8.7k, the teacher's messages and the course about 2.1k. The size comes from the
  list (definitions and evidence for 30–40 skills, in both the state and the first answer), not
  from the course text.
- **Affects:** the 6 sessions whose first answer listed 28 or more skills most; all to some
  extent.
- **Fix (after the study):** a product decision (cap or group the first answer; a shorter
  state, e.g. definitions only for skills the turn is about). It would also shrink finding 1.

### 10. With two skills on the list, occupation 1 can be far-fetched

- **Evidence:** after "keep 1 and 2", the top occupation was "import-export specialist in
  watches and jewellery" for plurilingual and intercultural education (matched on one
  transversal skill), "medical informatics director" for physiotherapy assessment,
  "botanicals specialist" for molecular cell biology labs, and "data quality specialist" for
  Compiladores. The script then accepted a draft for that occupation's first missing skill, so
  "embargo regulations" was accepted into the intercultural education course. Accepting it
  blindly was the script's doing; the ranking is the app's.
- **Affects:** about 4 of 13 sessions (the ones above); every session had only 2 skills on the
  list.
- **Fix (after the study):** in `find_occupations`, require more than one matched skill, or
  warn when the list is short. A ranking change; not during the study.

### 11. Tool misuse caught by the tools' own guards (no fix needed)

- **Evidence:** the only 2 WARNING observations are tool errors the guards raised as designed:
  - maths `decide_text_change` accepted a draft whose check had failed (trace
    `6d7f5391aab52bd6fb138348d32d6a31`); the reply then said it could only be accepted in the
    teacher's own wording.
  - quimica `suggest_text_change` was called for "manipulate wood", which the text (through
    accepted change 1) already shows (trace `23297fe20a301f500c2e37bcffcd8258`); the reply
    said so. Then "I reject change 2" was answered with "there is no change 2 yet". Correct,
    because no second draft existed.
- **Affects:** 2 of 13 sessions; the teacher saw correct replies both times.

---

## Checked and clean

- **Errors, retries, timeouts, degraded turns:** no ERROR observations, no retries in any
  generation's metadata, `llm_timeouts` 0 on all 143 turns, `linker_degraded` false on all 143.
- **Structure:** every generation has a cost and a model (`deepseek-flash`). Every observation
  has the session, the user and the `experiment:audit` tag. Every trace has an input and an
  output. No observation in the run's window lies outside the audit's traces. One root per
  trace (`first turn` 13, `chat turn` 130). Scores on every turn.
- **Unrecorded time inside turns:** median 0.03 s per chat turn (p90 0.04 s, max 0.15 s); first
  turns median 0.01 s, max 1.58 s (trace `7c3855b56129c6243e49ca8decf990cd`: 1.35 s before the
  first `queries` call, the run's first turn).
- **Parallel calls that should be:** the first turn's judge batches run in parallel (for
  example 4 calls, 7.48 s summed, 2.23 s wall), and so do `get_occupation_skills` (8 calls in
  0.1 s). The other sequential groups depend on each other (redraft after a failed check).
  Finding 3 is the exception.
- **Language:** no reply in the wrong language. That includes the Compiladores session: every
  reply after the switch is in English, with English ESCO names. The detector's one flag (a
  Portuguese first answer made mostly of English page quotes) is its own false positive.
- **Replies:** none empty. In every keep/remove, accept and reject step the tools the model
  called match what the reply says (update_skill_list accept 1–2, reject 3 with "not_taught";
  decide_text_change with the right number and decision). No tool call was contradicted.
- **Off-topic and vague messages:** handled in 13 of 13. The poem request was declined in one
  sentence with the assistant's scope (6 of 6). "What about this?" / "E isto?" got a
  clarifying question with examples of what it can do (7 of 7).

## Latency per step and per call (seconds)

| turn (13 each) | median | p90 | max | max trace |
|---|---|---|---|---|
| first turn | 35.56 | 43.54 | 72.67 | `7c3855b56129c6243e49ca8decf990cd` |
| keep and remove | 2.13 | 2.57 | 2.62 | `68e331cd189b9a3e594844935f007005` |
| why number N | 1.15 | 1.47 | 1.84 | `73a1beb0c1e753e130228448a78ef225` |
| missed-topic chip | 4.85 | 5.46 | 5.55 | `ad2d6011c92fffb43fbc77aebd0b78cf` |
| occupations | 2.54 | 3.12 | 3.15 | `01515bf3fc31bf27ad6a14058672e926` |
| gap check | 4.18 | 4.66 | 5.64 | `e99986a073b63fc7ecfc806cedfe4637` |
| draft 1 | 4.78 | 7.55 | 8.61 | `6b8e78ff7d99946d4ecff5ff679eec7d` |
| accept 1 | 4.70 | 5.31 | 6.42 | `93c7af7c5dba1afc9528ac5619024af2` |
| draft 2 | 4.34 | 8.72 | 8.74 | `adefea02ec3e0c05df57121435a87616` |
| reject 2 | 2.12 | 2.42 | 2.52 | `87f9d3203358ed54cb8b85cbf8204ab4` |
| vague (7) / off-topic (6) | 1.13 / 1.31 | 1.41 / 1.45 | 1.41 / 1.45 | |

| call | n | median | p90 | max |
|---|---|---|---|---|
| candidate search (retriever) | 13 | 32.21 | 39.66 | 66.74 |
| link_text (MCP) | 276 | 1.54 | 1.73 | 35.51 |
| conversation (generation) | 233 | 1.08 | 1.68 | 2.88 |
| judge | 106 | 1.07 | 2.19 | 2.93 |
| draft | 31 | 1.38 | 1.81 | 2.48 |
| queries | 13 | 1.03 | 1.38 | 1.64 |
| translate topics | 7 | 1.19 | 2.37 | 2.37 |
| why not shown | 7 | 0.69 | 1.18 | 1.18 |
| suggest_text_change (tool) | 26 | 2.08 | 5.26 | 6.20 |
| decide_text_change | 25 | 0.00 | 2.95 | 3.39 (an accept re-checks) |
| find_skills | 13 | 2.40 | 2.50 | 2.67 |
| check_occupation_gap | 13 | 1.50 | 1.78 | 1.88 |
| find_occupations | 13 | 0.07 | 0.09 | 0.17 |
| get_occupation_skills (MCP) | 111 | 0.04 | 0.07 | 0.10 |

## Tokens, cost and cache per generation kind

| kind | calls | input tokens median / p90 / max | output median / p90 / max | cost US$ total (median per call) | cache hit pooled (median per call) |
|---|---|---|---|---|---|
| conversation | 233 | 7,760 / 10,457 / 13,258 | 73 / 223 / 342 | 0.1052 (0.000122) | 0.677 (0.949) |
| judge | 106 | 916 / 1,702 / 1,856 | 164 / 627 / 763 | 0.0295 (0.000198) | 0.298 (0.184) |
| draft | 31 | 613 / 709 / 732 | 132 / 172 / 237 | 0.0047 (0.000152) | 0.233 (0.0) |
| queries | 13 | 414 / 522 / 551 | 134 / 184 / 192 | 0.0016 (0.000120) | 0.338 (0.334) |
| translate topics | 7 | 207 / 255 / 255 | 199 / 312 / 312 | 0.0011 (0.000150) | 0.0 (0.0) |
| why not shown | 7 | 392 / 435 / 435 | 37 / 43 / 43 | 0.0005 (0.000081) | 0.094 (0.0) |

The judge, draft and query prompts begin with the course or the candidates, so they share
little across calls, and their low hit rates are expected. The translation of about 20 phrases
per Portuguese first turn (finding from 2 Dec) is still there: 7 calls, US$ 0.0011.

## About the audit itself

- The script, not the app, named the occupation in Portuguese in the Compiladores gap check
  after the switch to English (it kept the name from before the switch); the assistant
  answered in English with the English name.
- `eval/prompt_cache.py`'s Langfuse read-back stops at an empty page even when a cursor
  remains (the API allows that); `eval/audit.py` follows the cursor. The 3 Dec prompt-cache
  files read 10 generations per session every time, so they were not affected, but the
  read-back should be fixed (safe now).
- One session per course: the distributions pool 13 sessions of one fixed script. Teachers will
  vary more.

---

## Corrections after review

1. **The judge's cache figures mix two kinds of course.** The pooled judge hit rate above
   (0.298) combines courses that had run on earlier days with courses that had never run, so
   it is not a property of the judge.

   | courses | turn | judge calls | cache hit pooled | median per call | max |
   |---|---|---|---|---|---|
   | 6 new (held-out) | first turn | 17 | 0.0 | 0.0 | 0.0 |
   | 6 new (held-out) | chat turns | 32 | 0.128 | 0.058 | 0.347 |
   | 7 previously run (dev, Compiladores) | first turn | 20 | 0.607 | 0.649 | 0.92 |
   | 7 previously run | chat turns | 37 | 0.34 | 0.32 | 0.842 |

   The first-turn judge batches hit **0.0 on all 6 new courses** (2–4 batches each) because
   they run in parallel. A turn's batches start within about 1 ms of each other (for example
   energia, 4 calls at 14:24:41.287–.288), so none can reuse the prefix a sibling would have
   cached. The previously-run courses' first-turn hits (0.15–0.92) most likely come from the same pages'
   runs on 1–3 Dec (the judge experiments, the spread, the prompt-cache runs). A study page is
   new, so expect about 0 on the first turn.

2. **Finding 2: the teacher sees the false positives.** Confirmed on master (the study
   version): `index.html` shows a note for `quote_not_found`, `unknown_skill_number` and
   `says_page_changed`. In Portuguese the note is "⚠ Atenção: esta resposta cita algo que não
   foi encontrado no texto da unidade curricular nem nos resultados da ESCO. Confirme antes de
   usar." So each of the 7 Portuguese "why" answers showed that warning under a correct reply.
   `name_not_in_session_language` is log-only (the 2 Legislação drafts showed nothing).
   "The teacher's reply does not change" in finding 2 was wrong. Fixed on master in a
   checker-only commit (the skill's ESCO definition in the session's language is a valid
   source; names inside the session's proposed page text are not flagged). Re-run offline over
   all 130 checked replies of this audit: 9 replies with 10 issues before (the same as logged
   live), 0 after.

3. **"Why" answers: truncated definitions and English search phrases (after the study).**
   - The definition is cut off with "…" in 6 of 13 "why" answers (4 Portuguese, 2 English):
     CURRENT STATE gives each definition shortened to 160 characters, and the reply quotes it
     as given.
   - 6 of the 7 Portuguese "why" answers name the internal English search phrase, e.g. "Foi
     encontrada pela pesquisa 'understand tourism concepts'" (the 7th was found by the whole
     text). The phrase is the linker's query, not something the teacher wrote, and it is in
     the wrong language.
   - Fix after the study: give the full definition to the "why" answer, and say "found by a
     search for …" in the session's language (or leave the phrase out).

4. **First answers list 4–36 skills, not "about 40".** In order: fisioterapia 4,
   Compiladores 5, química 10, história 13, legislação 13, tourism 13, design 15,
   plurilingual 18, programming 23, industrial electronics 27, maths 28, molecular 33,
   energia 36 (median 15). Finding 9's "about 40 skills" (energia) should read 36, and "the 6
   sessions whose first answer listed 28 or more skills" should read 3 (maths, molecular,
   energia).

5. **Maths' "objetivos curriculares" (curriculum objectives) is a judge false positive.** It
   was skill 1 of the maths first answer, with the evidence "The curricular unit aims to work
   on basic concepts in specific areas of mathematics, namely Calculus and Probability and
   Statistics." and "Thus, the objectives focus on:". Those sentences describe the unit's own
   objectives; they don't show that students learn about curriculum objectives (a teaching
   skill). The script then kept it ("keep 1 and 2"), which pulled the occupations towards a
   secondary-school maths teacher (finding 10) and the drafts towards "ensinar matemática".
   After the study: a judge rule, measured under a decision rule like the 1 Dec one, that a
   page's sentences about its own objectives are not evidence for curriculum or teaching
   skills.

### Data

- `results/2026-12-03_audit_sessions.json`: the scripts, replies and app session logs.
- `results/2026-12-03_audit_observations_slim.json` (5.4 MB, committed): every observation and
  score with all fields except `input` and `output`, which are replaced by derived fields
  (`eval/audit.py` `derived()`: input hash, prompt message roles and lengths, whether input
  and output exist, tool arguments). `python eval/audit.py analyse` gives byte-identical
  output from it and from the full file. Both, and the release asset, have the Langfuse
  project key (`scope.attributes.public_key`) removed from every observation's metadata.
- The full file, `results/2026-12-03_audit_observations.json` (88 MB, with every prompt,
  reply and tool result), is not in git (gitignored). It is attached gzipped to a GitHub
  release as `2026-12-03_audit_observations.json.gz` (15.5 MB, sha256 `2b040f4d0ee4fb16ec8b315c7ec7844c5ef0d58288bb7d1c168aba2d93f1557f`).
