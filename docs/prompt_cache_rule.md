# Decision rule: the conversation's message order (prompt caching)

Fixed on 3 Dec 2026, before the runs it judges (`docs/findings.md`, 3 Dec, prompt caching).

Adopt the new message order only if, across the 6 dev courses (one scripted session each,
before and after, with a unique random tag at the very start of the system prompt in both
arms so no session can reuse another's cache), mean conversation cost per session drops by
at least 15%, the grounding check finds no more issues, and replies still use the state's
names and one-line list summaries. Otherwise keep the old order and record a negative
result.

- New order: the fixed instructions (language included) as the system message, then the
  course message, the history, and CURRENT STATE as the last message (commit `9dbf5ae`).
- Old order: CURRENT STATE at the end of the system message, then the course and the
  history (`78cb0cd`).
- The role mapping for Langfuse (commit `8c6e61c`) is kept whatever the verdict.
