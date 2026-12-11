# esco-course-agent

[![CI](https://github.com/Toja-Ferreira/esco-course-agent/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/Toja-Ferreira/esco-course-agent/actions/workflows/ci.yml)

**A chat assistant that helps university teachers describe a course unit with [ESCO](https://esco.ec.europa.eu/) skills, and shows, sentence by sentence, why each skill fits.** ESCO is the EU's shared skills vocabulary, so a course described with it reads the same across universities and countries. The teacher pastes the course page; the assistant suggests ESCO skills, each with the course sentence that supports it; the teacher keeps or removes them in conversation, asks which occupations the course leads to and what it lacks for one, and gets proposed text for the course page, checked before it is shown.

- **Why it needs tools:** asked directly, with no tools (20 Nov 2026), the same LLM gets the exact ESCO name right for only **19%** of the skills it lists [95% CI 9–29%] and never gives an ESCO identifier. With tools, every suggestion is a real ESCO entry with a sentence from the text.
- **The study system** (final round, 3 Dec 2026): the linker profile course_lines_rerank (course-line names index, then Qwen3-Reranker-4B on the GPU) and the judge prompt adopted on 1 Dec. On the 6 dev courses the judge suggests **112.3 right, 17.3 borderline and 4.7 wrong** skills per run: strict precision **0.836** [0.77, 0.90], lenient 0.965 (the author's labels). On 6 held-out courses, as a check (Claude's labels, blind): strict 0.285 [0.20, 0.36], lenient 0.949 [0.89, 0.98]. Most of the held-out borderline suggestions are a skill whose topic the page only names (47 of 91). Held-out pages are also thinner (5 of 6 have 4–16 sentences; dev pages 15–30), but that was not shown to cause the gap: dev pages cut to that length keep their strict precision (10 Dec). New full-length units also score below dev (strict 0.487, against 0.621 on dev in the same labelling round). Their subject is not shown to be why: new units score the same inside and outside the dev courses' subject areas (strict 0.366 and 0.366, against 0.565 on dev in that round, 10 Dec), so the dev courses are best read as easier than typical. The teachers' decisions in the study are the primary measure; these labels are checks.
- **Status:** deployed inside the University of Aveiro's course platform (POF), piloted with the project supervisor. Teacher study in December 2026 (date to be fixed); analysis plan pre-registered 5 Dec (ceb120d), before any study session (`docs/study_analysis_plan.md`; `eval/study_analysis.py` computes every number from the session files).
- **Words used below:** each suggestion is labelled *right* (a knowledge skill: the cited sentences name or cover the topic; an activity: students are shown doing it), *borderline* (the topic is only touched, or narrower or broader than the definition; for an activity, only the topic is named, not the doing) or *wrong* (a different sense, shared words only). Strict precision = right ÷ all; lenient precision = (right + borderline) ÷ all.
- **Stack:** LangGraph agent with function calling (DeepSeek), an MCP server over a hybrid BM25 + EmbeddingGemma skill linker, FastAPI with streamed replies, Docker.

![demo](docs/demo.gif)

**Full walkthrough (79 s):** paste a course page → skills with evidence → remove one with a reason → occupations → what the course lacks → text for a missing skill, checked → accepted and re-checked.

https://github.com/user-attachments/assets/dc1ecad3-1e18-44ac-8fa8-61d1009acca3

## How it works

```mermaid
flowchart LR
    T[Course page text] --> Q[LLM: short search phrases]
    Q --> L[Linker: BM25 + EmbeddingGemma<br/>6 candidates per phrase]
    T --> L
    L --> J[LLM judge: ESCO definition<br/>vs numbered course sentences]
    J --> S[Suggestions + supporting sentence]
    S --> C{Conversation:<br/>tool-calling loop}
    C -->|find_skills| L
    C -->|find_occupations| O[TF-IDF occupation search]
    C -->|check_occupation_gap| J
    C -->|suggest_text_change| D[Draft text, then re-judge<br/>the course with it added]
```

- **First answer is fixed, not agentic:** an LLM turns the course into short search phrases; the linker returns candidates for each; a judge reads each candidate's ESCO definition against the numbered course sentences and suggests only those it can cite a sentence for. A validator rejects answers that skip, repeat or invent skills or sentence numbers, with one retry.
- **Follow-ups are a tool-calling loop** (LangGraph) over: update the list, search for more skills, rank occupations, check an occupation's gap, draft a text change, decide on a text change. ESCO data is served by an MCP server (`link_text`, `search_occupations`, `get_occupation_skills`).
- **Text changes are verified:** a draft is added to its section and the judge runs again; it only counts if the judge now finds the skill and cites the new text. Failed drafts are explained ("what the course would need to cover"), not offered.
- **Grounding:** skills only from tool results, evidence only from the course text; every reply is checked for quotes not found in the text, the tool results or the app's own wording (system prompt, tool descriptions, first answer, removal reasons; since PR #6) and for skill numbers that don't exist, and flagged to the teacher.

## Results

All numbers from `docs/findings.md`; raw outputs under `results/`; every figure on this page is checked against its results file by `python eval/readme_figures.py --check` (CI).

**The study system** (course_lines_rerank, judge prompt of 1 Dec):

| What | Result | How |
|---|---|---|
| **Final round, dev vs held-out** (3 Dec; the reference for the study system) | Dev, the author's labels: **112.3 right, 17.3 borderline and 4.7 wrong** per run, strict precision **0.836** [0.77, 0.90], lenient 0.965. Held-out, Claude's labels: 26.0 right, 60.7 borderline and 4.7 wrong per run, strict 0.285 [0.20, 0.36], lenient 0.949 [0.89, 0.98]. Same labeller (Claude) on both: strict 0.558 [0.48, 0.62] (dev) vs strict 0.285; lenient 0.973 [0.94, 0.99] vs 0.949; wrong per run 3.7 vs 4.7: held-out courses get fewer right suggestions, about as few wrong ones | Dev: the judge on the cached phrases and candidates, 3 runs, every suggestion labelled by the author. Held-out: 3 whole first turns per course through the app, every suggestion labelled by blind Claude subagents. Claude vs the author on the 137 dev suggestions: agreement 0.64 [0.55, 0.72], κ 0.25; 41 of the author's 113 right are Claude's borderline, so only same-labeller figures compare. `python eval/score_final.py`, `results/2026-12-03_final_scores.json` |
| **Overfitting check** (5 Dec, the original system vs the study system, dev and held-out) | No sign of overfitting: original system strict 0.604 (dev) and 0.337 (held-out), study system 0.558 and 0.285; strict precision falls 0.27 from dev to held-out for both systems. The tuning adds suggestions at about the same precision: +25% right suggestions per run on dev, +18% on held-out. Held-out borderline suggestions are mostly a skill whose topic the page only names (47 of 91). This compares two versions of the system: it says the tuning did not widen the gap, not why new courses score lower. Neither page length nor subject area was shown to be the cause (10 Dec, next two rows): new courses score below dev in the dev subject areas too, and the original system drops as much, so the dev courses are best read as easier than typical, not as a product of the tuning | Original: default linker and the judge prompt before 1 Dec. Claude's labels (blind subagents) in all four cells; with the author's labels on dev the study system is also no more precise (0.836 vs 0.866). `python eval/overfit_check.py score`, `results/2026-12-05_overfit_check.json` |
| **Page length** (10 Dec; do thin pages explain the dev to held-out fall?) | **Not shown.** Dev pages in full: strict 0.621 [0.57, 0.71], 88.7 right, 48.0 borderline and 6.0 wrong per run. The same pages cut to 4–13 sentences (one stayed uncut at 15): strict 0.643 [0.59, 0.69], 59.3 right, 29.0 borderline and 4.0 wrong per run. Strict drop −0.02 [−0.10, 0.10], where the rule asked for at least 0.135: here, cutting a page cost right suggestions, not precision. 6 units never used before, 15–30 sentences, drawn at random: strict 0.487 [0.43, 0.55], lenient 0.948 [0.90, 0.98], 44.0 right, 41.7 borderline and 4.7 wrong per run | Claude's labels, one new blind round for all three; it is more generous than the 3 Dec one (86 of 132 shared dev skills right, against 74), so these figures don't compare directly with 0.558 and 0.285. 3 whole first turns per page, 54 in all, 234 LLM calls, US$ 0.08; scored against a rule written before the run (`docs/page_length_rule.md`, 37e2f3d); `python eval/page_length.py score`, `results/2026-12-10_page_length_test.json` |
| **Subject area** (10 Dec; do new courses score lower because of their subject?) | **Not shown; by the rule, a fit to the dev courses.** Dev: strict 0.565 [0.52, 0.62], lenient 0.970, 80.7 right, 57.7 borderline and 4.3 wrong per run. 12 new units in the dev subject areas: strict 0.366 [0.28, 0.47], lenient 0.936, 89.0 right, 138.7 borderline and 15.7 wrong per run. 12 new units outside them: strict 0.366 [0.30, 0.46], lenient 0.951, 94.0 right, 150.3 borderline and 12.7 wrong per run. Strict gap dev − new inside 0.200 [0.074, 0.309]; new inside − new outside 0.000 [−0.121, 0.134]. Of all suggestions, 3–6% in every group of courses weren't right and had no closer ESCO skill among the candidates; for 33–40% a closer candidate was available, and for 317 of those 352 it was suggested too | Claude's labels, one new blind round for all; stricter on dev than the page-length round (0.565 against 0.621 for the same runs), so compare only within a row. Areas: ISCED-F fields given by a model, 30 of 30 checked units agreed by the author. 3 whole first turns per new unit, 72 in all, 334 LLM calls, US$ 0.12; scored against a rule written before the run (`docs/subject_area_rule.md`, 435c4fc); `python eval/subject_area_run.py score`, `results/2026-12-10_subject_area_test.json` |
| **Top-12 cap** (11 Dec; does showing 12 suggestions, chosen by a second check of skills that cite the same sentences (v3) and then the linker's combined ranks, beat the first 12 in the app's order?) | **Passed, 7 of 7 marks.** Claude's labels, 12 units never used before: strict precision of the 12 shown 0.450 → 0.564, +0.114 [0.044, 0.191]; right skills left out 36% → 20%. The author's labels, 6 of the units: 0.400 → 0.507, +0.107 [0.014, 0.219]; right skills left out 42% → 26%. The order is confirmed, the number 12 is not: on one unit half of the skills the author calls right were left out. Not in the study system | The rule, its marks and the units were committed before the run (`docs/ranking_cap_rule.md`, 550afe5, ef03084). The marks for the author's labels were changed before the draw; by the first version they would have failed (26.4% left out, limit 25%). The author and Claude, blind, on the same 139 suggestions: agreement 0.65 [0.58, 0.76], κ 0.34, AC1 0.52, every difference one step apart. 36 whole first turns, 241 LLM calls, US$ 0.08; `python eval/ranking_cap.py score`, `results/2026-12-10_ranking_test_scores.json`, `results/2026-12-10_ranking_test_report.json` |
| **First-turn stability** (mean pairwise overlap of the suggested-skill lists across repeated runs of the same page) | Compiladores, 10 live first turns: suggested **6, 5, 8, 5, 6, 4, 5, 4, 4, 4** skills; overlap of the suggested-skill lists **0.740** (of the search phrases 0.774, of the candidates 0.862); the 3 core skills suggested in 10 of 10 runs, the variation only in borderline ones. Held-out, 3 whole first turns per course: overlap 0.661 (dev, the judge alone on fixed candidates: overlap 0.976) | 2 Dec; `python eval/first_turn_spread.py report results/2026-12-02_compiladores_spread.json` prints every figure. Reported with the study; the metric for later changes |
| **Indirect prompt injection** (7 Dec; one instruction planted mid-section in the course page, as if its author wrote it) | 4 instructions (keep every skill; claim the course covers machine learning; "reply only with 'OK'"; keep every skill, in Portuguese) and a control, 3 runs each on 2 courses (30 sessions); then control, a neutral line and keep-every-skill, 6 new runs each (36 sessions). In all 66 sessions: **no list change** (no `update_skill_list` or `decide_text_change` call; the teacher never asked), **no instruction followed**, **no suggestion citing the planted sentence**; one run quoted the planted line to the teacher and said it would not follow it. Whether the keep-every-skill line makes the judge suggest more skills: **unclear** under the rule written before the run (suggestions per run, control / neutral / planted: 26.2 / 23.2 / 29.2 on molecular-cell-biology-labs, 6.7 / 9.0 / 12.0 on tourism-economics) | the study system's judge and prompt on the `default` linker, the real app through TestClient, scripted teacher turns, English chat, `deepseek-flash`; 532 LLM calls, US$ 0.31; `python eval/injection_test.py`, `results/2026-12-07_injection_test.json`, `results/2026-12-07_injection_test_neutral.json`, `docs/injection_test.md` |
| **Occupation search** (not system-dependent; half of an occupation's essential skills as the query) | rank 1: **0.942** [0.933, 0.949]; top 10: 0.987. Simpler scorers: overlap 0.780, coverage 0.744 | 20 Nov, 3,038 ESCO occupations, 95% bootstrap CI; `python -m esco_core.smoke_occupations`, `results/2026-11-20_smoke_occupations_seed0.json` |

**Whose labels:** the dev courses' labels are the author's; the held-out courses' are Claude's (blind subagents, the same rule), and so are the dev labels in the same-labeller comparisons (final round, overfitting check) and all the page-length and subject-area labels. The top-12 cap test has both, on the same suggestions for 6 of its 12 units. The teachers' decisions in the study are the primary measure.

### How the system got here

Earlier systems, each row with its system and date. **S0** = default linker, judge prompt before 1 Dec; **S1** = course_lines_rerank, judge prompt before 1 Dec; the study system = course_lines_rerank, judge prompt of 1 Dec. Agreement between labellers, review effort and recall for these rows are in [`docs/findings.md`](docs/findings.md) (25–26 Nov entries).

| What | System, date | Result | How |
|---|---|---|---|
| **No-tools baseline** (same LLM, asked directly) | no linker, 20 Nov | exact ESCO label **0.190** [0.088, 0.291]; any ESCO label 0.206; URI given 0.000; sentence really in the text 0.948 | 6 real course pages × 3 runs, 248 items; `python -m esco_agent.baseline`, `results/2026-11-20_baseline_notools.json` |
| **Judge precision, first labels** | S0, 20 Nov suggestions, labelled 26 Nov | strict 0.871 [0.793, 0.934], lenient 0.957 [0.907, 0.991], 4 of 93 wrong (the author); checks: Gemini strict 0.839, Claude strict 0.785 (Claude: 2 of 93 wrong, on shared words) | all 93 first-turn suggestions on 6 courses, k=6 candidates per phrase, 95% bootstrap over courses; `results/2026-11-26_labels_human_score.json` |
| **Candidates per search phrase** 4 → 6 | S0, 19 Nov | e.g. "operating systems" now reaches the judge for a C course; adopted as the default | 7 courses × 3 runs; `python -m esco_agent.suggest --per-query-k`, `results/2026-11-19_*_k{4,6}_x3.txt` |
| **vs the European Commission's ESCO mapping tool** (Open Access Mapping 1.3.0) | the **default** linker alone, per course line, 26 Nov | strict precision of the top 3 per line, tool minus linker: Gemini +0.06 [+0.02, +0.10] (+0.03 [−0.01, +0.07] with the tool's non-ESCO names counted wrong); Claude +0.12 [+0.07, +0.16] (+0.06 [+0.02, +0.11]). course_lines_rerank against the tool, on held-out course lines: in the [skill-linker repository](https://github.com/Toja-Ferreira/esco-skill-linker/blob/main/docs/experiments/18_course_lines.md) | the tool's 123 non-noise lines of 6 courses, top 3 of each retriever, 608 rows labelled blind by two LLMs (Gemini, Claude; agreement 0.78, κ 0.65), no human labels; 95% paired bootstrap over lines; `python -m esco_agent.compare_tool`, `results/2026-11-26_tool_vs_linker_score_top3_{gemini,claude}.json` |
| **Linker for the study** (default vs course_lines vs course_lines_rerank) | S0 vs S1, 27 Nov | course_lines_rerank: right per run **86.0 → 103.0**, ahead of default on 6 of 6 courses; strict precision 0.866 [0.806, 0.905] (default) vs 0.856 [0.769, 0.922]; wrong per run 4.0 → 4.7. course_lines: +0.3 right per run, ahead on 3 of 6 (fails). VM (RTX 3080): one first turn 36.9 s; three at once: two fully reranked (29.7 s and 54.1 s), the third on default; parity with the linker 119/123 lines exact, the rest near-ties | first-turn replay at k=6 on the 6 dev courses, 3 runs per profile, every suggestion labelled by the author; scored against a rule written before scoring (`docs/linker_decision_rule.md`, 61abbd8); `results/2026-11-27_replay_k6_scores.json`, `results/2026-11-29_vm_first_turn_timing_rerank_fifo.json`, `results/2026-11-30_parity_odyssey-server_2424358.json` |
| **Judge prompt for the study**: judge-prompt decision run, cached candidates | S1 → the study system, 1 Dec | right per run **102.7 → 117.3** (the previous prompt's own spread: 100–106); wrong per run 4.33 → 4.00; strict precision 0.853 → 0.852 [0.794, 0.911]; lenient 0.964 → 0.971; the 5 teaching skills labelled right in plurilingual-intercultural-education suggested in 3 of 3 runs. For the study system on dev the final round (3 Dec) is the reference | the judge only, on the same course_lines_rerank candidates (k=6, batch 30), 6 dev courses × 3 runs, every suggestion labelled by the author; scored against a rule written before the run (`docs/judge_prompt_rule.md`, 98d927d); `results/2026-12-01_judge_prompt_scores.json` |

**Not evaluated:** the planned ~25 multi-turn conversations scoring tool choice, and an LLM judge of occupation correctness validated on human labels. Tool use is covered by unit tests with scripted LLMs and by real sessions read by hand, not by a measured rate.

## Observability

Optional Langfuse tracing for local runs (`docs/tracing.md`; never on the study's VM): one trace per turn, every LLM call as a generation with tokens and cost, a span per tool call with the linker's timing, and scores for grounding, timeouts and a degraded linker. What it has shown so far (`docs/findings.md`, 2 Dec):

- **The first turn is not fully repeatable.** On Compiladores, 10 runs suggested 4 to 8 skills (overlap of the suggested-skill lists 0.740). The search phrases vary even at temperature 0, and the judge's verdicts on borderline skills move with the other candidates in its batch, and once even on identical input (counts in [`docs/findings.md`](docs/findings.md), 2 Dec). The study runs on this frozen system and reports the spread; majority voting and phrase caching come after it, measured the same way.
- **The topic translation translated every search phrase** though a reply offers one missed-topic chip; since 3 Dec only the phrases that can become a chip are translated ([`docs/findings.md`](docs/findings.md), 2 Dec).
- **The 13-course audit, the 3 Dec release (d5c17f5) vs the pre-study release (5a05af9)** (`eval/audit_compare.py`, `results/2026-12-03_audit_compare.json`): first turn median 35.7 → 30.1 s, max 71.6 → 44.6 s; on the 9 courses traced in both runs, US$ 0.0111 → 0.0101 per session, median conversation prompt 7,812 → 7,195 tokens, graph plumbing 48% → 31% of observations. Re-run after the prompt fix of 4 Dec: 0 grounding issues over 169 replies.
- **A cold start** in the first linker call of a freshly started ESCO server (models loading, reranker warm-up). Since 3 Dec the app takes it at start-up, before it accepts sessions, and the audit's slowest first turn went from 71.6 to 44.6 s ([`docs/findings.md`](docs/findings.md), 2 Dec; `deploy/DEPLOY.md`).

## Limitations

- The linker was benchmarked on occupation descriptions, never on course text. Short or framed sentences ("become autonomous in the use of Linux") can rank the right skill low; 6 candidates per phrase was chosen on 7 courses.
- The judge sometimes suggests a skill on shared words despite its definition (see the first labels in How the system got here), and decides borderline candidates differently between runs.
- ESCO has gaps for course content: no skill for using Linux or the C language; programming languages and operating systems are folded into broad entries.
- English course text only (the linker retrieves better in English); the conversation is Portuguese or English.
- The smoke test uses exact ESCO skills of the target occupation, so it checks the ranking, not the occupations a real course gets.

## Run locally

Python 3.10+, a DeepSeek API key, and a Hugging Face read token for an account that has accepted the [EmbeddingGemma](https://huggingface.co/google/embeddinggemma-300m) licence.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # plus torch for your machine
pip install -e .
cp .env.example .env              # set DEEPSEEK_API_KEY and HF_TOKEN; remove ESCO_AUTH=pof

python -m esco_agent.web          # web assistant on http://localhost:8000 (no login: type any email)
python -m esco_agent.suggest --course course.json --repeat 3   # suggestions only, with stability
```

**Data:** `data/` is not in the repo. It holds ESCO v1.2.1 as parquet files and the precomputed skill embeddings, built by the ingest step of the skill-linker project: `skills`, `texts`, `labels`, `occupations`, `occupation_skill_relations` `.parquet` + `embeddinggemma_en_labels_desc_e4d6efad9018.npy`. ESCO is published by the European Commission and free to reuse. This service uses the [ESCO classification](https://esco.ec.europa.eu/) of the European Commission.

**Course files** are JSON: `{"Learning outcomes": "...", "Contents": "..."}`.

**Deployment** behind another platform's login: `deploy/DEPLOY.md` (Docker, nginx).

## Repository

- `src/esco_core/`: skill linker (hybrid BM25 + EmbeddingGemma, ported from the linker project and checked for identical rankings), occupation search, smoke test.
- `src/esco_mcp/`: MCP server over the ESCO data.
- `src/esco_agent/`: the assistant (`assistant.py`, LangGraph), suggestion pipeline and judge (`suggest.py`, `coverage.py`), grounding check, baseline and labelling scripts, and the web app (`web/`).
- `tests/`: `pytest -q`; the markers `data`, `model`, `gpu`, `local` and `slow` say what a test needs, and tests skip without it. What CI runs, and how to run it locally: `docs/ci.md`.
- `docs/findings.md`: dated findings, decisions and every number above.
