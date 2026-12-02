# esco-course-agent

**A chat assistant that helps university teachers describe a course unit with [ESCO](https://esco.ec.europa.eu/) skills, and shows, sentence by sentence, why each skill fits.** The teacher pastes the course page; the assistant suggests ESCO skills, each with the course sentence that supports it; the teacher keeps or removes them in conversation, asks which occupations the course leads to and what it lacks for one, and gets proposed text for the course page, checked before it is shown.

- **Why it needs tools:** asked directly, the same LLM gets the exact ESCO name right for only **19%** of the skills it lists [95% CI 9–29%] and never gives an ESCO identifier. With tools, every suggestion is a real ESCO entry with a sentence from the text, and, labelled by the author with a fixed rule, **87%** of the judge's suggestions are fully right and 4 of 93 wrong; two LLM raters, as checks, give 79–84% fully right (measured with the default linker and the previous judge prompt; the study runs on course_lines_rerank with the current prompt).
- **Stack:** LangGraph agent with function calling (DeepSeek), an MCP server over a hybrid BM25 + EmbeddingGemma skill linker, FastAPI with streamed replies, Docker.
- **The study system:** the linker profile course_lines_rerank (course-line names index, then Qwen3-Reranker-4B on the GPU) and the judge prompt adopted on 1 Dec 2026 (the course's name; "teach X" only if the course trains teachers; a general skill shown by a specific instance). On the dev replay: 117.3 right, 16.3 borderline and 4.0 wrong suggestions per run on 6 courses, strict precision 0.852 [0.794, 0.911].
- **Status:** deployed inside the University of Aveiro's course platform (POF), piloted and approved by the project supervisor; a study with teachers runs on 1 December 2026.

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

- **First answer is fixed, not agentic:** an LLM turns the course into short search phrases; the linker returns candidates for each; a judge reads each candidate's ESCO definition against the numbered course sentences and keeps only those it can cite a sentence for. A validator rejects answers that skip, repeat or invent skills or sentence numbers, with one retry.
- **Follow-ups are a tool-calling loop** (LangGraph) over: update the list, search for more skills, rank occupations, check an occupation's gap, draft a text change, decide on a text change. ESCO data is served by an MCP server (`link_text`, `search_occupations`, `get_occupation_skills`).
- **Text changes are verified:** a draft is added to its section and the judge runs again; it only counts if the judge now finds the skill and cites the new text. Failed drafts are explained ("what the course would need to cover"), not offered.
- **Grounding:** skills only from tool results, evidence only from the course text; every reply is checked for quotes not found in the text or tool results and for skill numbers that don't exist, and flagged to the teacher.

## Results

All numbers from `docs/findings.md`; raw outputs under `results/`.

| What | Result | How |
|---|---|---|
| **Occupation search** (half of an occupation's essential skills as the query) | rank 1: **0.942** [0.933, 0.949]; top 10: 0.987. Simpler scorers: overlap 0.780, coverage 0.744 | 3,038 ESCO occupations, 95% bootstrap CI; `python -m esco_core.smoke_occupations` |
| **No-tools baseline** (same LLM, asked directly) | exact ESCO label **0.190** [0.088, 0.291]; any ESCO label 0.206; URI given 0.000; sentence really in the text 0.948 | 6 real course pages × 3 runs, 248 items; `python -m esco_agent.baseline`. The baseline uses no linker; its comparison with the tools was measured with the default linker and the previous judge prompt; the study runs on course_lines_rerank with the current prompt |
| **Judge evidence precision** | strict **0.871** [0.793, 0.934]; lenient (incl. partly supported) **0.957** [0.907, 0.991]; wrong 4/93 | all 93 first-turn suggestions on 6 courses, measured with k=6 candidates per phrase, labelled by the author with a fixed rule (95% bootstrap over courses); two LLM raters as checks: Gemini strict 0.839, Claude 0.785; agreement with the author 0.84 / 0.81 (AC1 0.82 / 0.77; κ 0.37 / 0.35, low because ~85% of rows are right), no right-vs-wrong disagreement; measured with the default linker and the previous judge prompt; the study runs on course_lines_rerank with the current prompt |
| **vs the European Commission's ESCO mapping tool** (Open Access Mapping 1.3.0, Top K 15) | Retrievers on single lines, strict P@3 tool minus linker **+0.03 to +0.12** across both raters and with the tool's 22 non-ESCO names counted wrong or not: clear for both raters as labelled (+0.06 [+0.02, +0.10], +0.12 [+0.07, +0.16]); with the non-ESCO names counted wrong, clear for one rater (+0.06 [+0.02, +0.11]) but not the other (+0.03 [−0.01, +0.07]). At rank 1 the difference depends on the rater (+0.03 [−0.04, +0.11] to +0.11 [+0.02, +0.19]). Neither retriever is precise alone: 32–46% of rank-1 and 18–32% of top-3 candidates fully right. The agent's first list (filtered by an LLM judge, with cited sentences) is a different measurement: 79–84% fully right on its own sheet by the two LLMs (87% by the author), 72–76% when judged against single lines. Reviews per fully right skill: agent **1.2–1.3** vs the tool's 2.9 (K=1) to 6.4 (K=3), about 2–5× fewer. Relative recall of the agent against the tool's top 3: **0.73–0.90** (an upper bound: the tool's ranks 4–15 were not labelled). The agent's figures were measured with the default linker and the previous judge prompt; the study runs on course_lines_rerank with the current prompt; the retriever comparison is of the default linker itself | the tool's 123 non-noise lines of 6 courses, top 3 of each retriever, 608 rows labelled blind by two LLMs (Gemini, Claude; agreement 0.78, κ 0.65), no human labels; 95% paired bootstrap over lines; `python -m esco_agent.compare_tool` |
| **Candidates per search phrase** 4 → 6 | e.g. "operating systems" now reaches the judge for a C course; adopted as the default | 7 courses × 3 runs, measured with the default linker and the previous judge prompt; the study runs on course_lines_rerank with the current prompt; `python -m esco_agent.suggest --per-query-k` |
| **Linker version for the study** (default vs course_lines vs course_lines_rerank) | course_lines_rerank: right suggestions per run **86.0 → 103.0**, ahead of default on 6 of 6 courses; strict precision **0.866** [0.806, 0.905] (default) vs **0.856** [0.769, 0.922]; wrong per run 4.0 → 4.7. course_lines: +0.3 right per run, ahead on 3 of 6 (fails). VM (RTX 3080): one first turn 36.9 s; two at once both fully reranked (29.7 s, 54.1 s); parity with the linker 119/123 lines exact, the rest near-ties | first-turn replay at k=6 on the 6 dev courses the profiles were built on (choosing the version, not a result for the paper), 3 runs per profile, all 963 suggestions matched to the author's labels (the 93 earlier ones, plus 57 new ones labelled blind to profile) (`results/2026-11-27_replay_k6_scores.json`); scored against a rule written before scoring (`docs/linker_decision_rule.md`, 61abbd8), with a dated amendment (29 Nov: turn limit 60 → 90 s, GPU queue first come, first served) after the first VM timing run; `results/2026-11-27_linker_decision_report.md`, `results/2026-11-29_vm_first_turn_timing_rerank_fifo.json`, `results/2026-11-30_parity_odyssey-server_2424358.json` |
| **Judge prompt for the study** (the previous prompt vs + course name + two rules) | right suggestions per run **102.7 → 117.3** (the previous prompt's own spread on the same candidates: 100–106); wrong per run **4.33 → 4.00**; strict precision **0.853 → 0.852** [0.794, 0.911]; lenient 0.964 → 0.971; the 5 teaching skills labelled right in plurilingual-intercultural-education kept in 3 of 3 runs. Compiladores (not deciding): adds algorithms (right) and computer programming (borderline) | the judge only, on the same course_lines_rerank candidates (k=6, batch 30), 6 dev courses × 3 runs, every suggestion labelled by the author (new ones blind); course names from the file names (production uses the UC's own name); scored against a rule written before the run (`docs/judge_prompt_rule.md`, 98d927d); `results/2026-12-01_judge_prompt_scores.json`, `python eval/score_judge_prompt.py`. Batch size kept at 30 (`docs/judge_batch_rule.md`, `results/2026-12-01_judge_batch_scores.json`) |
| **First-turn stability** (mean pairwise overlap of the kept skills across repeated runs of the same page) | Compiladores, 10 live first turns: kept **6, 5, 8, 5, 6, 4, 5, 4, 4, 4**; kept-skill overlap **0.740** (phrases 0.774, candidates 0.862; the judge alone on a fixed input 1.000); the 3 core skills kept 10/10, the variation only in borderline ones | course_lines_rerank, the production functions unchanged; `python eval/first_turn_spread.py report results/2026-12-02_compiladores_spread.json` prints every figure. Reported with the study; the metric for later changes |

The labelling rule: for knowledge items, *right* if the cited sentence names or covers the topic; for activities, *right* only if students are shown doing it, *borderline* if only the topic is named; *wrong* if the words match in a different sense.

**Not evaluated:** the planned ~25 multi-turn conversations scoring tool choice, and an LLM judge of occupation correctness validated on human labels. Tool use is covered by unit tests with scripted LLMs and by real sessions read by hand, not by a measured rate.

## Observability

Optional Langfuse tracing for local runs (`docs/tracing.md`; never on the study's VM): one trace per turn, every LLM call as a generation with tokens and cost, a span per tool call with the linker's timing, and scores for grounding, timeouts and a degraded linker. What it has shown so far (`docs/findings.md`, 2 Dec):

- **The first turn is not fully repeatable.** On Compiladores, 10 runs kept 4 to 8 skills (kept-skill overlap 0.740). The search phrases vary even at temperature 0, and the judge's verdicts on borderline skills move with the other candidates in its batch (about 5 of the 9 differences; the candidate set the other 4), and once even on identical input. The study runs on this frozen system and reports the spread; majority voting and phrase caching come after it, measured the same way.
- **The topic translation translates all ~20 search phrases** in one call, though a reply offers one missed-topic chip. Cheap and after the reply, but wasteful: after the study, translate only the chips shown.
- **A 53.6 s cold start** in the first linker call of a freshly started ESCO server (models loading, reranker warm-up), against 1.5–4 s for the others. To check whether production ever shows it (only a first turn right after a restart should).

## Limitations

- The linker was benchmarked on occupation descriptions, never on course text. Short or framed sentences ("become autonomous in the use of Linux") can rank the right skill low; 6 candidates per phrase was chosen on 7 courses.
- The judge sometimes accepts a skill on shared words despite its definition (2/93), and decides borderline candidates differently between runs.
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

**Data:** `data/` is not in the repo. It holds ESCO v1.2.1 as parquet files and the precomputed skill embeddings, built by the ingest step of the skill-linker project: `skills`, `texts`, `labels`, `occupations`, `occupation_skill_relations` `.parquet` + `embeddinggemma_en_labels_desc_e4d6efad9018.npy`. ESCO is published by the European Commission and free to reuse.

**Course files** are JSON: `{"Learning outcomes": "...", "Contents": "..."}`.

**Deployment** behind another platform's login: `deploy/DEPLOY.md` (Docker, nginx).

## Repository

- `src/esco_core/`: skill linker (hybrid BM25 + EmbeddingGemma, ported from the linker project and checked for identical rankings), occupation search, smoke test.
- `src/esco_mcp/`: MCP server over the ESCO data.
- `src/esco_agent/`: the assistant (`assistant.py`, LangGraph), suggestion pipeline and judge (`suggest.py`, `coverage.py`), grounding check, baseline and labelling scripts, and the web app (`web/`).
- `tests/`: 78 tests; those needing `data/` are skipped without it. `pytest -q`.
- `docs/findings.md`: dated findings, decisions and every number above.
