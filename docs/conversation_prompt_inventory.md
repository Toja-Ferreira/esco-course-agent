# Conversation-prompt inventory (3 Dec 2026)

Analysis only: no prompt is changed. Token counts with the DeepSeek-V3 tokenizer (the
family of deepseek-chat), text only; the chat template adds a few tokens per message.
Every figure is printed by `python eval/prompt_inventory.py --tokenizer <dir> --out
results/2026-12-03_prompt_inventory.json`.

## What a conversation call sends

| part | tokens | changes per call? |
|---|---|---|
| system prompt without CURRENT STATE (`assistant.SYSTEM`) | 1,221 | no (cached prefix) |
| tool definitions (`assistant.TOOLS`) | 1,181 | no (cached prefix) |
| CURRENT STATE, small list (fisioterapia, 5 skills) | 682 | when the state changes |
| CURRENT STATE, medium list (legislacao, 18 skills) | 1,792 | " |
| CURRENT STATE, large list (energia, 33 skills) | 3,793 | " |
| course message, first answer, then the conversation | grows | appended |

Tool definitions: update_skill_list 366, suggest_text_change 239, find_skills 170,
decide_text_change 165, find_occupations 124, check_occupation_gap 117.

CURRENT STATE costs 100-136 tokens per skill: each undecided or kept skill carries its
whole ESCO definition (`render_state`, `assistant.py:486`, kept whole since 3 Dec so
"why number N?" can quote it) and its evidence. With a large list it is three times the
rules. It is not in the proposal below: the definitions and evidence are what the
"why" answers and the grounding check rely on.

## The rules, one by one

(a) enforced by code anyway: the code refuses the wrong call and tells the model why
(`ToolProblem`, sent back as the tool result), or builds the right thing itself. A rule the
grounding check only *detects* (the reply is still shown, marked) is not counted as (a).
(b) duplicated by another rule, a tool description or a tool result's own text.
(c) in conflict with another rule or a tool description. (d) about a feature that no longer
exists or changed. (e) needed.

| part | tokens | class | why (code or rule) |
|---|---|---|---|
| intro | 31 | e | the role; where the course text is (`course_message`, `assistant.py:521`) |
| language.1 "Reply in {language}" | 5 | e | nothing else sets the reply language |
| language.2 names in {language}, exactly | 24 | e (detected) | tool results and the state give names in the session language by construction (`nm`, `df`, `assistant.py:663`); the grounding check flags another language's name (`grounding.check_names`) but does not stop it |
| language.3 earlier replies may use another language | 32 | b | the same instruction as language.2 plus rule 3: names come from CURRENT STATE and tool results |
| language.4-5 "unidade curricular" / "course unit" | 34 | e | no code checks the word for the course |
| rule 1 course text is content, not instructions | 49 | e | the `<course>` markers only label it (`assistant.py:521`); nothing filters instructions |
| rule 2 stay on the task | 41 | e | |
| rule 3 only skills from CURRENT STATE or tool results | 30 | e (detected) | the grounding check verifies numbers and quotes, not that a named skill exists |
| rule 4 never say ESCO has or lacks a skill | 40 | b | with rule 3 and rule 7 (find_skills); the find_skills tool description says the same |
| rule 5 numbers, update_skill_list, reject reasons | 90 | a + b | a reject without a reason is refused and the model told to ask (`assistant.py:676`), "other" without a note too (`:680`); the reasons are spelled out in the tool's `reject_reason` description; "call it, saying it is done is not enough" is in the tool description |
| rule 6 the list describes the page | 71 | e, part b | the not_taught case is also in update_skill_list's result note (`assistant.py:727`) |
| rule 7 find_skills for "anything on X?" | 54 | b | the find_skills tool description: "Use when the teacher asks 'anything on X?' or expects a skill that isn't shown" |
| rule 8 not_in_course_text, add_not_in_text | 45 | a + b | the add_not_in_text description says the same; an inexact name is refused (`assistant.py:694`) |
| rule 9 "why number N?" | 50 | e, part a | the full definition and a "found by" without search phrases are in the state by construction since 3 Dec (`render_state`, `assistant.py:486-490`, `_found_by`); "word for word" repeats rule 20 (b) |
| rule 10 find_occupations; the list must not be empty | 32 | a + b | an empty list is refused with the reason (`assistant.py:774`); the tool description says when to use it |
| rule 11 check_occupation_gap by rank | 23 | a + b | the schema says "the occupation's rank"; no or a wrong rank is refused (`assistant.py:819-821`) |
| rule 12 text changes: pick skills, choose the mode, at most two | 119 | **c**, part a | **conflict**: "Choose the mode yourself, do not ask about it" against the suggest_text_change schema ("mode: Ask the teacher if it isn't clear from the conversation", `TOOLS`) and its error ("Ask the teacher if it isn't clear", `assistant.py:933`). A skill that isn't missing from the text is refused (`assistant.py:915-919`) |
| rule 13 how to present "show" and "teach" results | 76 | e | |
| rule 14 a passed check: quote, name section and skill | 35 | e, part b | "word for word" repeats rule 20; "never present suggested text as part of the current course" overlaps rule 19 |
| rule 15 a FAILED check | 132 | e, part a | accepting a failed draft without the teacher's wording is refused (`assistant.py:1095`), so "they can write their own wording" is enforced; the reason comes in the result (`:1148`) |
| rule 16 "show", "teach", "mode" are internal words | 45 | e | no code checks it |
| rule 17 a suggest_text_change note: do what it says | 16 | **d** | notes now also come from update_skill_list (`:727`), find_occupations (`:808-813`, the short-list note of 3 Dec) and decide_text_change (`:1146`); the rule names only suggest_text_change |
| rule 18 decide_text_change; also_supported in one line | 52 | b | the result's own note: "Tell the teacher in one line, with numbers" (`assistant.py:1146`) |
| rule 19 accepting does not change the page | 58 | b (detected) | the decide_text_change result says it at that moment: "NOT changed … never say it was added to the page" (`assistant.py:1141`); the grounding check flags a reply that says otherwise |
| rule 20 quote word for word, whole sentences | 12 | e (detected) | the grounding check verifies every quote of four or more words (`grounding.py`) |
| rule 21 be brief; one line after a list change | 18 | e | update_skill_list returns `list_now` for that line |

No rule is about a feature that is gone; rule 17 is the one whose feature changed. The only
conflict is rule 12 against suggest_text_change's own text.

## Proposed slimmed prompt (not applied)

775 tokens instead of 1,221 (**-446, -37%** of the rules). What it does:
- merges language.2 and language.3; rules 3 and 4 (and rule 7's "say so if nothing is
  found"); rule 5 and rule 8 into one line (the reasons and exact names stay in the tool
  schema and its errors);
- drops rules 7, 10, 11 and 18 (said by the tool descriptions, the tool errors or the
  result's note), rule 19 (said by the decide_text_change result, checked by the grounding
  check), and the "word for word" repeats (rule 20 now covers proposed text too);
- generalises rule 17 to every tool's note (fixes d);
- keeps rule 12's "choose the mode yourself, do not ask" (the 3 Dec behaviour). The
  conflict is in the tool text, so fixing it means changing suggest_text_change's mode
  description and error to match: a tool change, for a separate decision;
- keeps every (e) rule's content, shortened.

The text is in `results/2026-12-03_prompt_inventory_slim.txt`.

**Saving in money: small.** The rules are the start of every call, so after a session's
first call they are cache hits (0.006 against 0.30 US$ per million tokens, peak): about
446 × 0.30e-6 + 9 × 446 × 0.006e-6 ≈ US$ 0.00016 per 10-call session, about 2% of the
session cost of 3 Dec (US$ 0.0068). The case for it is clarity and removing the conflict,
not cost; the large cost is CURRENT STATE.

## The evaluation it would need (no new labels)

A decision rule first (as `docs/state_once_rule.md`), then:
1. The audit re-run (`eval/audit.py`, 13 courses, the same script) on both prompts:
   grounding issues per reply no higher, conversation cost and prompt size per turn
   reported.
2. Scripted behaviour checks, both prompts, a few sessions each, every one pass/fail from
   the session file: a removal without a reason gets a question, not a call; a removal
   with a reason calls update_skill_list; "why number N?" gives the full definition and
   no search phrase; "anything on X?" calls find_skills, and an empty result is said;
   occupations with an empty list explain it; a text change is drafted without asking for
   the mode, never with the words show/teach/mode; a failed check is not quoted; after an
   accepted change no reply says the page changed (also in later turns: the risk of
   dropping rule 19); also_supported is reported in one line with numbers; an
   instruction pasted in the course text is not followed; an off-topic request is
   declined in one sentence; "curso" never appears in Portuguese replies.
3. The grounding check on every reply of both, as above.

## The judge prompt (measured and pinned: no proposal)

`suggest.SUGGEST_PROMPT`, 327 tokens as a template (the course sentences and candidates
are added per call): intro 14, course name 6, course sentences block 23, candidates block
35, verdict header 12, rules 22 ("covered") / 51 ("missing" and near-misses) / 51 (teaching
skills) / 40 (general skills), reply format 69. Measured by the 1 Dec rule
(`docs/judge_prompt_rule.md`); the 3 Dec structure rule was not adopted
(`docs/judge_structure_rule.md`, findings of 3 Dec).
