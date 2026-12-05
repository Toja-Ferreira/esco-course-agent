# Release assets: the two 13-course audits' full Langfuse observations

These two files are too large for the repository, so they are published as release assets. Each
holds every observation of one run of `eval/audit.py`, read back from the self-hosted Langfuse
with `python eval/audit.py fetch`: every LLM call's full prompt and reply, tool spans, the
linker's timing, and the run's scores. The repository keeps only the slim extracts that the
analyses read.

| file | size | sha256 | run |
|---|---|---|---|
| `2026-12-03_audit_observations.json.gz` | 15,458,776 B (88.0 MB unpacked) | `2b040f4d0ee4fb16ec8b315c7ec7844c5ef0d58288bb7d1c168aba2d93f1557f` | the 3 Dec audit, app before the pre-study fixes |
| `2026-12-03_audit2_observations.json.gz` | 7,225,369 B (39.8 MB unpacked) | `0256b2293c5093ba166f47edb3d5b90b7cbc2697dc496052f824e7160f795dbd` | the re-run on pre-study (d5c17f5) |

Check after downloading: `sha256sum -c` with the values above, or `gunzip -k` and compare
with the slim extracts.

## Contents

Each file is one JSON object, `{window, sessions, observations, trace_ids, scores}`.

- `2026-12-03_audit_observations.json.gz`: 13 sessions, 143 traces, 2,087 observations and
  416 scores, from 14:08 to 14:30 UTC on 3 Dec 2026.
  - Run file: `results/2026-12-03_audit_sessions.json`.
  - Slim extract: `results/2026-12-03_audit_observations_slim.json`.
- `2026-12-03_audit2_observations.json.gz`: 99 traces, 1,110 observations and 288 scores,
  from 19:50 to 22:25 UTC on 3 Dec 2026.
  - 9 of the run's 13 sessions are traced. Sessions 10–13 (fisioterapia, recursos
    florestais, construtivas, edifícios) sent no traces. The 9 traced sessions are complete
    (162 conversation calls, as in the first run).
  - Run file: `results/2026-12-03_audit2_sessions.json`.
  - Slim extract: `results/2026-12-03_audit2_observations_slim.json`.

## What they back

- `results/2026-12-03_audit_report.md`: the 3 Dec observability audit. Its findings led to the
  pre-study fixes (start-up warm-up, chip-only translation, no recheck of an unchanged
  redraft, less graph plumbing).
- `docs/findings.md`:
  - **3 Dec — Final scoring round**, its "Audit re-run on pre-study" part: the first file is
    the "before" side.
  - **4 Dec — Dev vs held-out under one labeller; the prompt conflict fixed**, the "Audit
    re-run, the Langfuse figures" table: cost per session, prompt size per conversation call,
    and the plumbing share, on the 9 courses traced in both runs. Both files.
- `results/2026-12-03_audit_compare.json` (`eval/audit_compare.py`) and the README's
  Observability bullet. Both files, through their slim extracts.

## Removed before publishing

- **The Langfuse project's public key.** The Langfuse SDK stamps it on every span as
  `scope.attributes.public_key`. `eval/audit.py` (`scrub`, `SECRET_KEYS`) drops that field
  when fetching, before anything is saved.
- Checked on both files: no `pk-lf-` or `sk-lf-` string, no `public_key` field and no email
  address.
- The sessions are test runs with scripted messages on course pages, not teachers' sessions.
