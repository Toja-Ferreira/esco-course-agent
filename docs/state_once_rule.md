# Decision rule: CURRENT STATE rendered once per turn

Fixed on 3 Dec 2026, before the runs it judges (3 Dec audit, finding 1).

Adopt "state once per turn" only if, across the 6 dev courses (one scripted session each,
before and after, with a unique random tag at the very start of the system prompt in both
arms so no session can reuse another's cache, as in `docs/prompt_cache_rule.md`), mean
conversation cost per session drops by at least 15%, and the grounding check finds no more
issues. Otherwise keep rendering the state on every call and record a negative result.

- Before: CURRENT STATE (at the end of the system message) is rendered from the graph's
  state on every conversation call, so after a tool changes the list, the turn's next call
  has a new system message and its cache stops after the rules.
- After: it is rendered once, when the turn starts (the last message is the teacher's),
  and the turn's later calls reuse that text, so each call extends the one before. What a
  tool changed reaches the model through the tool's result (`list_now` and the like), and
  the next turn renders the state afresh.
- Cost is measured as on 3 Dec: `eval/prompt_cache.py courses --tag`, arms interleaved per
  course, the off-peak price for every call; grounding issues are the app's live check
  (with the 3 Dec fix that accepts the definition in the session's language).
