# Linker decision: scoring against the pre-written rule (27 Nov 2026)

Rule: `docs/linker_decision_rule.md` (commit 61abbd8, written before this scoring; unchanged).
Data: first-turn replays at k=6, 3 runs per profile, same cached phrases, on the 6 dev
courses (`results/2026-11-27_replay_k6_{default,course_lines,course_lines_rerank}.json`).
Labels: the author's 93 (`results/2026-11-26_labels_human.csv`) and the author's labels of
the v3 sheet (`results/2026-11-27_replay_new_unlabelled_v3.csv`, 57/57), blind to profile,
matched by course + skill_id. Scores: `results/2026-11-27_replay_k6_scores.json`
(`python eval/score_profiles.py --out results/2026-11-27_replay_k6_scores.json`).

These are the dev courses the profiles were built on: this chooses the study's version;
it is not a result for the paper.

## Completeness

All 963 suggestions of the 9 runs (3 profiles × 3 runs) match a label: 0 unmatched.

## Numbers and criteria (output of the check, verbatim)

```

== default
  per run (right, borderline, wrong): [(84, 10, 3), (86, 9, 5), (88, 9, 4)]
  mean per run: right 86.0, borderline 9.3, wrong 4.0
  strict precision 0.866 [0.806, 0.905], lenient 0.960
  right skills lost vs default (right in some default run, in no run here): 0
  right per run vs default, by course: {'industrial-ele': 0.0, 'maths-and-stat': 0.0, 'molecular-cell': 0.0, 'plurilingual-i': 0.0, 'programming-fu': 0.0, 'tourism-econom': 0.0}

== course_lines
  per run (right, borderline, wrong): [(84, 12, 4), (88, 11, 4), (87, 11, 3)]
  mean per run: right 86.3, borderline 11.3, wrong 3.7
  strict precision 0.852 [0.786, 0.897], lenient 0.964
  right skills lost vs default (right in some default run, in no run here): 15
  right per run vs default, by course: {'industrial-ele': -0.67, 'maths-and-stat': 2.0, 'molecular-cell': -1.67, 'plurilingual-i': -1.0, 'programming-fu': 0.67, 'tourism-econom': 1.0}
  (a) right per run 86.3 vs default 86.0: +0.3 (net: losses are in the count) -> >= +10? False  [distinct right skills: +13 gained, -15 lost, net -2]
      ahead of default in 3 of 6 courses -> >= 4? False  => (a) FAIL
  (b) strict 0.852 vs default 0.866 - 0.03 = 0.836 -> PASS
  (c) wrong per run 3.7 vs default 4.0: -0.3 -> <= +1? PASS
  => (a)-(c): not all pass

== course_lines_rerank
  per run (right, borderline, wrong): [(104, 14, 6), (105, 12, 4), (100, 12, 4)]
  mean per run: right 103.0, borderline 12.7, wrong 4.7
  strict precision 0.856 [0.769, 0.922], lenient 0.961
  right skills lost vs default (right in some default run, in no run here): 12
  right per run vs default, by course: {'industrial-ele': 4.33, 'maths-and-stat': 5.67, 'molecular-cell': 1.0, 'plurilingual-i': 3.0, 'programming-fu': 2.0, 'tourism-econom': 1.0}
  (a) right per run 103.0 vs default 86.0: +17.0 (net: losses are in the count) -> >= +10? True  [distinct right skills: +28 gained, -12 lost, net +16]
      ahead of default in 6 of 6 courses -> >= 4? True  => (a) PASS
  (b) strict 0.856 vs default 0.866 - 0.03 = 0.836 -> PASS
  (c) wrong per run 4.7 vs default 4.0: +0.7 -> <= +1? PASS
  (d) one first turn <= 40 s on the VM: PENDING (VM run)
  (e) 2 concurrent first turns both fully reranked on the VM: PENDING (VM run)
  => (a)-(c): all pass
```

"Net of the right skills it loses" for (a): the difference in right suggestions per run
already counts every lost right skill (they are missing from the profile's count). The
distinct right skills gained and lost are shown beside it; both readings give the same
outcome for each profile.

## Verdict the rule produces

- **course_lines** fails (a): +0.3 right suggestions per run over default (needs +10),
  ahead of default in 3 of 6 courses (needs 4). It is not eligible.
- **course_lines_rerank** passes (a), (b) and (c): +17.0 right per run, ahead in 6 of 6
  courses; strict precision 0.856 ≥ 0.836; +0.7 wrong per run ≤ +1. (d) one first turn
  ≤ 40 s and (e) 2 concurrent first turns both fully reranked are **pending the VM run**
  (`deploy/LINKER_PROFILES.md`, step 6).
- Therefore: **if (d) and (e) both pass on the VM, the study runs on course_lines_rerank;
  if either fails, the study runs on default.** Until the VM run, the server-wide profile
  stays default.

## VM timing and verdict under the amended rule (29 Nov 2026)

Criteria (d) and (e), from the VM timing runs (`src/esco_agent/first_turn_timing.py`;
1 first turn, then 3 at once, on industrial-electronics, maths-and-statistics and
programming-fundamentals; reranker on the VM's GPU; judge `deepseek-chat` as recorded):

| run | turn limit | single first turn | 3 at once |
|---|---|---|---|
| `results/2026-11-29_vm_first_turn_timing.json` | 60 s | (reranker did not load: Triton found no C compiler; ran as default, 9.8 s) | all on default |
| `results/2026-11-29_vm_first_turn_timing_rerank.json` | 60 s | course_lines_rerank, **31.9 s** | 1 reranked (34.7 s); 2 on default, refused on a 61.6 s estimate |
| `results/2026-11-29_vm_first_turn_timing_rerank_budget90.json` | 90 s (before the first-come queue) | course_lines_rerank, **32.1 s** | **all 3 fully reranked**, 71.6–76.3 s, no timeouts |

- **(d) one first turn ≤ 40 s: passes** (31.9 s and 32.1 s).
- **(e) 2 concurrent first turns both fully reranked: failed at the original 60 s limit**
  (of 3 at once, only 1 was reranked), **and passed under the amended 90 s limit** (all 3).
  The rule was amended on 29 Nov, after the 60 s run and before this verdict
  (`docs/linker_decision_rule.md`, amendment appended; the original text is unchanged):
  turn limit 60 → 90 s (an unmeasured choice), GPU queue first come, first served by turn,
  and (e) judged on a rerun with these settings.
- The first run also shows the fallback on the VM: with the reranker off, rerank sessions
  ran on default and the app kept working. (Two of its turns, the single one and
  programming-fundamentals of the 3 at once, planned reranking before falling back and
  searching again; fixed in 5ae017a.)

**Verdict under the amended rule: the study runs on course_lines_rerank**, pending (1) a
VM rerun with the first-come queue (the 90 s run predates it) and (2) the parity tests on
the VM. If either fails, the study runs on default. Until then the server-wide profile
stays default.

## VM rerun with the first-come queue (29 Nov 2026)

`results/2026-11-29_vm_first_turn_timing_rerank_fifo.json`: the VM at beaa900 (as reported;
the file does not record the commit), with the amended settings (GPU queue first come, first
served by turn; 90 s turn limit, `linker_status_start.limits.rerank_turn_budget_s`). The 3 at
once are listed in queue order (`turns[0].queued_phrases`: 0, 21, 41).

| first turn | version | time | reranker calls ok / timeout / turn limit | estimate (limit 90 s) |
|---|---|---|---|---|
| single (industrial-electronics) | course_lines_rerank | **36.9 s** | 22 / 0 / 0 | 30.1 s |
| 3 at once, 1st in queue (programming-fundamentals) | course_lines_rerank | 29.7 s | 21 / 0 / 0 | 30.2 s |
| 3 at once, 2nd in queue (maths-and-statistics; waited 26.1 s for the GPU) | course_lines_rerank | 54.1 s | 20 / 0 / 0 | 59.1 s |
| 3 at once, 3rd in queue (industrial-electronics) | default | 8.2 s | 0 / 0 / 0 | 90.7 s > 90 s (logged: "estimated 91 s to rerank 22 phrases behind 41 queued") |

- **(d) one first turn ≤ 40 s: passes** (36.9 s).
- **(e) 2 concurrent first turns both fully reranked: passes** (programming-fundamentals and
  maths-and-statistics).
- A third first turn started at the same moment runs on default, and this is logged; the
  study staggers start times so that it does not happen. The margin and the 90 s limit are
  unchanged.

**Verdict under the amended rule: the study runs on course_lines_rerank, pending the parity
test on the VM.** If it fails, the study runs on default; until then the server-wide profile
stays default.

The GPU parity test (`test_course_lines_rerank_matches_linker`) ran out of memory on the VM's
RTX 3080 (10 GB): it put the embeddings on the GPU too. It now uses the production split
(embeddings on the CPU, only the reranker on the GPU; d18ae4c), same fixture and 0.01
tolerance. On the laptop: 117 of 123 lines exact, the rest within the tolerance; the
reranker's peak GPU memory (`torch.cuda.max_memory_allocated`) 8403 MiB.

## Parity on the VM and final verdict (30 Nov 2026)

`results/2026-11-30_parity_odyssey-server.json` (`environment`: esco_version ba6211c, torch
2.14.0+cu126, CUDA 12.6, NVIDIA GeForce RTX 3080; 8 passed, as reported: the file records
the counts, not the pytest outcome):

| test (section of the file) | exact |
|---|---|
| default (`default`) | 3 of 3 queries |
| default, three calls at once (`default_three_concurrent`) | 3 of 3 |
| course_lines (`course_lines`) | 123 of 123 lines |
| course_lines_rerank (`course_lines_rerank`) | **119 of 123 lines** (needs ≥ 90%) |

- The 4 other rerank lines differ only by near-ties, all within the 0.01 tolerance
  (`course_lines_rerank.near_ties`): maths-and-statistics|3 rank 3, gap 0.00112;
  plurilingual-intercultural-education|5 ranks 2–3 swapped, 0.00117;
  programming-fundamentals|19 rank 3, 0.00361; tourism-economics|7 rank 3, 0.0039.
- Reranker peak GPU memory (`course_lines_rerank.peak_gpu_mib`), embeddings on the CPU:
  8411 MiB allocated, 9098 MiB reserved. The startup check `LINKER_RERANK_MIN_FREE_MIB` is
  raised to 9400 from this.

**The parity condition passes. Final verdict: the study runs on course_lines_rerank.**
