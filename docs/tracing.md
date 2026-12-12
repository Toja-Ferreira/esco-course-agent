# Tracing with Langfuse

The assistant can send traces to a Langfuse server for debugging and cost checks. It is
**off by default**. The pilot and the study on the VM run with it on (see the last sections).

Code: `src/esco_agent/tracing.py` (the switch and every Langfuse call), called from
`web/app.py` (turns, scores, sending), `assistant.py` (tool and search spans) and
`llm_calls.py` (generations). Tests: `tests/test_tracing.py` (real SDK, in-memory
exporter, nothing sent).

## Turning it on

1. Install the extra into the project's environment (Python ≥ 3.11):
   `pip install ".[tracing]"`. It pins `langfuse==5.3.0` and the OpenTelemetry packages it
   needs (`pyproject.toml`, `[project.optional-dependencies] tracing`).
2. Set in `.env`: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` (the
   server, e.g. `http://localhost:3000` through an SSH tunnel to the self-hosted Langfuse,
   v4.91.0; SDK 5.x needs a server ≥ v4.59.0).
3. Run with `LANGFUSE_TRACING=1`. Only the exact value `1` turns it on, and only when all
   three settings above are present; otherwise `langfuse` is never imported.

## What is traced

**One trace per turn** ("first turn", including a retry after "Try again"; "chat turn"
for each later message). Intake messages that do not run the assistant are not traced.
On every trace: `session_id` = the app's session id, `user_id` = the hashed participant id
(never the email), tags `app:<commit>`, `linker:<profile>`, `lang:<pt|en>`, and the same
plus the turn number as metadata. The trace's input is the teacher's message (the first
turn: the whole course text), its output the reply the teacher saw.

Inside a trace:
- **The graph run** (LangGraph's nodes: `first_turn`, `agent`, `tools`, …), through
  Langfuse's LangChain callback handler.
- **Every LLM call** (`llm_calls.call`: search phrases, judge, drafts and their checks,
  topic translation, gap check, the conversation reply) as a *generation*, under the graph
  node or tool that made it: the model as served, input messages (in Langfuse's roles: system,
  user, assistant, tool), output (with tool
  calls), tokens split into uncached input, cached input and output, cost, time, retries.
  A failed call is an ERROR generation.
- **Every tool call** as a *tool* span under the `tools` node: a short summary of its
  arguments, its result's size (an error is a WARNING), and what the linker did for it.
- **The first turn's candidate search** as a *retriever* span (the GPU queue wait
  included), with the rerank plan.
- **The topic translation** (made while the reply is sent) as a span added to that turn's
  trace.

**Linker timing** comes from the agent's own call log (`linker_use`), which records what
the MCP server reports with every `link_text` result: the profile that ran, the rerank
outcome, rerank and GPU seconds, and any fallback. Nothing is instrumented inside the MCP
server process. The log is per turn (a context variable set in each turn's own task), so
concurrent sessions never mix (tested).

**Scores** on each turn's trace: `grounded` (BOOLEAN, each checked chat reply; the issue
kinds as the comment, including the log-only ones such as names in another language),
`llm_timeouts` (NUMERIC, with each timed-out call and its outcome), `linker_degraded`
(BOOLEAN, the session log's definition applied to the turn's calls, with the fallback
reason).

**Sending.** The SDK queues spans and sends them in batches from a background thread.
After each turn's last event has gone out, a flush starts in a worker thread, without
waiting; on exit the app's lifespan shuts the SDK down (and the SDK's own atexit hook is a
backstop).

### What traces contain

Traces hold the course text, the teacher's messages, the replies, and the full prompts and
answers of every LLM call (including the conversation's history). Scores' metadata can
quote parts of a reply. Treat a Langfuse project with these traces like the session logs.

## Cost

Cost is **computed in code** and sent with each generation (`cost_details`), not by a model
price definition in Langfuse: DeepSeek's prices depend on the time of day, which a Langfuse
definition (one price per token type) cannot express, and keeping the prices in git ties
them to the code that used them. A cost sent with a generation takes priority over any
definition in Langfuse.

Prices: deepseek-flash, US$ per million tokens at peak: cached input 0.006, uncached input
0.30, output 1.20; off-peak is half. Peak is 01:00–04:00 and 06:00–10:00 UTC, Monday to
Friday, except Chinese public holidays (source:
https://api-docs.deepseek.com/quick_start/pricing, read 2 Dec 2026). The holidays are not
known to the code, so they are counted as peak: an overestimate on those days. The app
asks DeepSeek for `deepseek-chat` (`DEEPSEEK_MODEL`, default), a name the pricing page no
longer lists; each generation records the model DeepSeek reports it served, so the prices
can be checked against it. In the 2 Dec live check, every generation (17 and 18 in two
sessions) was served as `deepseek-flash`: the model the prices are for.

## Reading a trace in the Langfuse UI

- **Sessions** (left menu): one row per app session (its id is `session_id`); open it to see
  its turns in order, each a trace. **Traces**: filter by tags (`linker:…`, `lang:…`,
  `app:<commit>`), user (the hashed participant) or score.
- **The tree** of a turn: the root ("first turn" / "chat turn") → `LangGraph` → the node
  (`first_turn`, `agent`, `tools`) → generations, tool spans and the `candidate search`.
  The handler also records each MCP tool call (`link_text`, `search_occupations`,
  `get_occupation_skills`, `linker_status`) as a TOOL observation under the node: each
  `link_text` with its own time. (They sit under the node, beside `candidate search`, not
  inside it.) The topic translation is a separate span in the first turn's trace.
- **The slowest span**: the timeline view of the trace. Ignore the containers (the root,
  `LangGraph`, the nodes) and look at the leaves: in a first turn it is
  `candidate search`, and within it the `link_text` calls; in a chat turn the
  `conversation` generation or a tool (`find_skills`, `check_occupation_gap`) with its
  `judge` generation inside.
- **Cost per turn**: the trace's total cost (top of the trace view), the sum of its
  generations' costs; each generation shows its tokens (input, cached input, output) and
  cost, and its metadata says whether the call was billed at peak or off-peak. Sessions
  list their total.
- **Scores**: in the trace's Scores tab, with comments (the issue kinds for `grounded`,
  the fallback for `linker_degraded`). (Through the API, comments come back only when
  `fields=core,details` is asked for.)

## Live check (2 Dec 2026)

A Compiladores session (`~/compiladores_session.json`'s page, Portuguese) through the real
app on the laptop: course_lines_rerank (the reranker on the laptop's GPU), DeepSeek, the
MCP server, tracing on; read back through Langfuse's API.

| turn | time | cost (US$, off-peak) | slowest leaf |
|---|---|---|---|
| first turn | 92.4 s | 0.00131 | `candidate search` 86.5 s; in it one `link_text` 53.6 s (the ESCO server's first call waits for its models and the reranker warm-up: a cold start; the others 1.5–4 s) |
| keep the suggestions | 1.6 s | 0.00073 | `conversation` 0.8 s |
| occupations | 2.6 s | 0.00063 | `conversation` 1.5 s |
| gap check | 4.0 s | 0.00092 | `conversation` 1.7 s; `check_occupation_gap` 1.4 s |
| missed-topic chip | 7.4 s | 0.00035 | `find_skills` 4.8 s (its `judge` 3.5 s) |
| search | 5.3 s | 0.00110 | `find_skills` 2.5 s |

Session total US$ 0.0050; 109 observations, 18 of them generations, every one served as
`deepseek-flash`;
Langfuse's stored cost equals the cost sent (no Langfuse price definition applied);
scores on every turn (`grounded` on the 5 chat turns, all true; `linker_degraded` false and
`llm_timeouts` 0 on all 6). The check found one gap, fixed before this run: the topic
translation's span lacked the session's attributes, so filtering by session missed it.

## Dependencies on private SDK internals

- `tracing._graph_node()` finds the graph node a generation or tool span belongs to through
  LangChain's `var_child_runnable_config` and the Langfuse handler's private run map
  (`CallbackHandler._runs`). Inside a node's code the handler's span is not OpenTelemetry's
  current span, so there is no public way to nest under it. It works with the pinned
  `langfuse==5.3.0`; `tests/test_tracing.py` checks the nesting and fails if a new version
  changes it. Before upgrading `langfuse`, run those tests.
- `tracing.callbacks()` subclasses the handler to skip model calls (`on_chat_model_start`,
  `on_llm_*`), so each call is recorded once, by `llm_calls.call()`, with its cost.

## If Langfuse fails

A session never depends on it (`tests/test_tracing.py`, part 7):
- Every tracing call the app makes is guarded: an error is logged as a warning and the turn goes on untraced.
- Traces wait in memory and are sent by background threads. With Langfuse down, a send gives up after about 33 s and
  **those traces are lost**; the session file is complete either way. Leaving the app waits at most 5 s for Langfuse.
- The SDK (0.5 to 1.5 s to load) is loaded when the app starts, not during a teacher's turn.
- `/api/health` has `tracing`: `off`, `on`, or `failed to start`. `on` doesn't prove that Langfuse answers:
  `deploy/check_traces.py` does, and compares every session file with its traces.

Two real sessions on the laptop, 11 Dec 2026, the same messages: with Langfuse answering (a local stand-in for it), first
turn 33 s and replies 2 to 7 s; with its address unreachable, 37 s and 2 to 7 s. One session each, so the difference says
nothing; a traced session sent about 1.4 MB.

## On the VM: the pilot and the study

The image has the `tracing` extra, at its pins, and loads it only when tracing is on. Off by default there too. On, it takes:

1. **The route.** Langfuse runs on the same host in its own compose project, and the VM's firewall blocks containers from
   reaching host ports, so `localhost:3000` can't work from the app. `docker-compose.tracing.yml` puts the app on
   Langfuse's Docker network, where it reaches the web container by name.
2. **In the VM's `.env`:** `LANGFUSE_TRACING=1`, `LANGFUSE_NETWORK`, `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`,
   `LANGFUSE_SECRET_KEY`. `docs/study_runbook.md`, step 1.3, has the commands that find the network and the name.

**Matching a session and its traces.** In Langfuse, `session_id` is the file's `session` and `user_id` its `participant`
(the code, never the email). The file lists its trace ids under `traces`, one per turn of the assistant.

**What Langfuse then holds:** the course unit's text and name, the whole conversation, the prompts and replies of every
model call, the skill list with the teacher's review answers, times and costs. It is study data: it is kept in a project of its
own, open only to the research team, and deleted one month after the study ends, by 20 Jan 2027 (runbook, 5.5). Don't set up
Langfuse's LLM evaluators on that project: they would send the text to another model.

## Never traced

- **The email.** No part of a session has it; only the code is sent. An email that a teacher types in a message is part
  of the text, as in the session file.
- **The expected skills and the questionnaire:** they never reach the assistant.
- **What is pasted before the assistant runs:** a page refused as Portuguese, for example.
- **Anything, unless `LANGFUSE_TRACING=1` and the three settings are there.** Without them nothing is imported or sent;
  CI checks it inside the image.
