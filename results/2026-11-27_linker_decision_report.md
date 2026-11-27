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
