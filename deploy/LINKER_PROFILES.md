# Linker profiles on the VM: deployment plan (step 9 applied on 30 Nov 2026)

Written on 27 Nov 2026 for branch `linker-profiles`; step 9 (30 Nov) is the production checklist for the study. Steps 1–8 were written before anything ran on the
VM or against the running container. Every fact about the VM below is a **check for
you to run**, not something this plan assumes. The server-wide profile stays `default`
until you change it; the steps below only make the other profiles *available*.

What the three profiles need:

| profile | needs | image |
|---|---|---|
| `default` | what runs today | today's (CPU) image |
| `course_lines` | the names index (312 MB) in `data/` | today's (CPU) image |
| `course_lines_rerank` | the names index, Qwen3-Reranker-4B (7.6 GB), a GPU with ≥ 9,400 MiB free | the CUDA image (`TORCH_VARIANT`) and GPU 0 |

If anything for a profile is missing at startup, the app logs it, turns that profile
off and falls back to `default`; `GET /esco/api/health` says what runs and why
(`rerank_fallback_profile`: `default`). It never stops the app.

**A study session runs only `default` or `course_lines_rerank`** (the decision rule,
`docs/linker_decision_rule.md`), so `course_lines_rerank` never falls back to
`course_lines`. Every fallback runs `default`:
- at startup: no GPU, too little free memory, missing weights, a CUDA error, a failed
  warm-up, or a missing names index (the rerank version's whole-text call needs it);
- a first turn that all-or-nothing estimates it can't rerank within the turn limit;
- a reranker call over its limit, a first turn's reranking time spent, or a scoring
  error: that call runs on `default`, the rest of the turn too, and a first turn runs
  all its searches again on `default`, so its candidates come from one version.

The one `course_lines` call in a rerank session is by design: a rerank first turn links
the whole course text on `course_lines` and reranks only its search phrases; that is how
the version was replayed and scored. The session log's `linker.turns` says which version
each first turn ran and why; `linker.active` counts that whole-text call as
`course_lines_rerank`.

## 0. The guard (before every step that restarts or rebuilds the container)

No teacher in a session:
```bash
find results/sessions -mmin -30 -type f | wc -l     # must print 0
```
If not 0, wait. Run it again right before the command that restarts the container.

## 1. Checks on the VM (yours to run; the plan depends on the answers)

```bash
nvidia-smi                                           # driver version and "CUDA Version" (top right)
nvidia-smi --query-gpu=index,uuid,name,memory.used,memory.total --format=csv
nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv
```
- **Driver vs CUDA build.** The image takes the CUDA runtime from the torch wheel
  (no CUDA base image), so only the host driver matters. Pick `TORCH_VARIANT` as the
  highest variant that both (a) exists for torch 2.14.0 on
  `https://download.pytorch.org/whl/` and (b) is not newer than the "CUDA Version"
  that `nvidia-smi` prints. As a rule of thumb (check against NVIDIA's compatibility
  table for the exact numbers): CUDA 12.x wheels need a Linux driver of at least
  525.60.13 (minor-version compatibility), CUDA 13.x wheels at least 580. The RTX
  3080 (Ampere, sm_86) has native kernels in every current wheel, so no PTX
  compilation is needed. If the driver is older than 525, do not deploy the rerank
  profile.
- **GPU 0 is free now**, at deploy time, not only today: GPU 0 is
  `GPU-3c7da74f-8ff9-7c5c-2a15-bbd01fc1262e`; its `memory.used` should be near 0 and
  no process should be listed on that UUID. The app refuses to load the reranker
  with less than 9,400 MiB free (`LINKER_RERANK_MIN_FREE_MIB`: the VM's peak reserved
  9,098 MiB plus margin, `results/2026-11-30_parity_odyssey-server.json`), but check anyway.
- **GPU 1 / Ollama stays untouched:** note GPU 1's UUID and its processes now; after
  each step below, the same processes must still be on GPU 1 and nothing of ours on
  it (the container only ever sees GPU 0, by UUID).
- **nvidia-container-toolkit:**
  ```bash
  nvidia-ctk --version
  docker info | grep -i runtimes                   # should list nvidia
  docker run --rm --gpus '"device=GPU-3c7da74f-8ff9-7c5c-2a15-bbd01fc1262e"' \
      python:3.12-slim ls /dev/nvidia0             # needs the toolkit; pulls nothing new if the image is cached
  ```
  If the toolkit is missing, installing it is a host change for whoever runs the
  server (and restarts Docker): stop here and ask.
- **Disk:** about 8 GB for the reranker in `hf-cache/`, 0.3 GB for the names index in
  `data/`, and a few GB more for the CUDA image (`df -h .`).

## 2. Files (copied from the laptop; nothing is downloaded)

All copies come from the laptop, where they passed the parity tests. Ask before
downloading anything on the VM; the app never downloads them itself (the reranker is
read with `local_files_only`, the names index from `data/`).

```bash
# names index (sha256 6c102b50fb3e049d52ca56e2c8c43306aa9e031fc70570502982540384c53039)
rsync -av data/embeddinggemma_en_names_ffda2e52f1f3.npy <user>@<vm-host>:<base-dir>/esco-course-agent/data/
# Qwen3-Reranker-4B, pinned revision 22e683669bc0f0bd69640a1354a6d0aebcfeede5 (~7.6 GB)
rsync -av ~/.cache/huggingface/hub/models--Qwen--Qwen3-Reranker-4B \
      <user>@<vm-host>:<base-dir>/esco-course-agent/hf-cache/hub/
```
On the VM:
```bash
sha256sum data/embeddinggemma_en_names_ffda2e52f1f3.npy     # must match the hash above
ls hf-cache/hub/models--Qwen--Qwen3-Reranker-4B/snapshots/  # must contain 22e68366...
```
The app checks the names index's sha256 itself and turns `course_lines` off on a
mismatch. `hf-cache/` is mounted at `/hf` (`HF_HOME`), so the snapshot is found there.
Both paths are in `.gitignore`.

**Rebuilding `data/` embeddings: not needed.** The agent's ESCO parquet files are
byte-identical to the linker's (checked: sha256 of `labels`, `skills`, `texts`), the
skill vectors are unchanged, and the names index is copied, never rebuilt in the agent.
Only if ESCO's release changes would both indexes need rebuilding on the linker side.

## 3. Without the GPU: make course_lines available (CPU image, no restart of the image build)

Only the names index and settings; the image is the same.

```bash
# .env
LINKER_PROFILE=default
LINKER_TESTER_ROLES=esco_test        # testers may open /esco/?linker=course_lines
```
Guard (step 0), then `docker compose up -d` (recreates the container with the new
settings; same image). Check:
```bash
curl -s 127.0.0.1:8090/api/health | python3 -m json.tool   # course_lines: runs_as course_lines
```
With `LINKER_TESTER_ROLES` set, the app also tries to load the reranker; on the CPU
image it finds no GPU, logs it, and `course_lines_rerank` runs as `default`. That
is expected until step 4.

## 4. With the GPU: the CUDA image and GPU 0 by UUID (only for course_lines_rerank)

### 4a. The build argument (already in the Dockerfile on this branch)

`TORCH_VARIANT` defaults to `cpu`: the usual
`GIT_COMMIT=$(git rev-parse --short HEAD) docker compose up -d --build` builds the same
image as today (the CPU torch layer is unchanged and the new step does nothing). The
GPU build:
```bash
sudo GIT_COMMIT=$(git rev-parse --short HEAD) docker compose build --build-arg TORCH_VARIANT=<cu12x from step 1>
```
Not tested: building would download packages. Check the build log ends with `pip check`
passing, then in the container: `python -c "import torch; print(torch.__version__, torch.cuda.is_available())"`.

### 4b. docker compose (a separate override file, so the default compose file stays as it is)

`docker-compose.gpu.yml`, in the repo: TORCH_VARIANT cu126, `LINKER_RERANK_DEVICE=cuda:0`, and
GPU 0 only, by UUID (`GPU-3c7da74f-8ff9-7c5c-2a15-bbd01fc1262e`), never by index.
Start with both files: `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build`
(guard first). The default stays `LINKER_PROFILE=default` in `.env`.

Checks after the start:
```bash
curl -s 127.0.0.1:8090/api/health | python3 -m json.tool   # course_lines_rerank: runs_as course_lines_rerank, rerank_mean_s set (warm-up)
nvidia-smi --query-compute-apps=gpu_uuid,pid,used_memory --format=csv   # ours on GPU 0 only; GPU 1 as before
docker exec esco-assistant python -m pytest -q tests/test_parity.py tests/test_parity_profiles.py   # needs tests/ in the image or mounted
```
The parity tests were run on the laptop (RTX 5070 Ti, torch 2.15 cu132). On the VM
(RTX 3080, torch 2.14.0 + the chosen CUDA variant) run them once inside the container
before any profile other than `default` is used: `default` and `course_lines` must
match exactly, `course_lines_rerank` within the 0.01 tie tolerance on ≥ 90% exact.

## 5. Settings for the new behaviour (defaults shown; all in .env.example)

`LINKER_PROFILE=default`, `LINKER_TESTER_ROLES=` (empty: nobody overrides),
`LINKER_RERANK_CALL_TIMEOUT_S=10`, `LINKER_RERANK_TURN_BUDGET_S=90`,
`LINKER_RERANK_ALL_OR_NOTHING=1`, `LINKER_RERANK_EST_MARGIN=1.25`,
`LINKER_RERANK_MIN_FREE_MIB=9400` (from `results/2026-11-30_parity_odyssey-server.json`), `LINKER_RERANK_WARMUP=1`, `LINKER_EMBED_DEVICE=cpu`.

## 6. Timing run on the VM, before the server-wide linker is chosen

Real first turns with DeepSeek, the judge and the real reranker: one, then three at
once, for each profile. It starts its own MCP server and loads its own copy of the
reranker, so run it while the app holds none (app on `LINKER_PROFILE=default` with
`LINKER_TESTER_ROLES` empty), and with the guard:

```bash
sudo docker compose -f docker-compose.yml -f docker-compose.gpu.yml run --rm --no-deps \
    -v "$PWD/courses:/app/courses:ro" esco-assistant \
    python -m esco_agent.first_turn_timing \
      courses/industrial-electronics.json courses/maths-and-statistics.json courses/programming-fundamentals.json \
      --out results/$(date +%F)_vm_first_turn_timing.json
```
(`courses/` is not in the repo; copy the dev course files first.) It costs about
12 first turns of DeepSeek tokens. Read per profile: time of the single turn, time
of each of the three at once, `ran` (the version each session ran: `course_lines_rerank`
or `default`, never `course_lines`), `degraded`, the reranker outcomes, and the
all-or-nothing decisions (`turns`). On the laptop the replay took 29–64 s of linker
time per rerank turn before the whole-text call moved to course_lines; the VM's 3080
will differ.

## 7. Rollback

- Profiles: set `LINKER_PROFILE=default` and `LINKER_TESTER_ROLES=` in `.env`, guard,
  `docker compose up -d` (only `docker compose restart` does not re-read `.env`).
- GPU: start without the override file (`docker compose up -d`): no GPU, CPU image
  layers, the reranker is not loaded (`/api/health` says why if a profile asks for it).
- Image: `GIT_COMMIT=... docker compose up -d --build` with the default `TORCH_VARIANT`.

## 8. Numbers to rerun if the server-wide profile changes before the study

Everything that comes from the agent's first-turn suggestions was made with the
`default` linker (and, for the 93 suggestions of 20 Nov, 6 candidates per phrase;
see the note below). If `LINKER_PROFILE` changes, these describe another system:

| README | findings entry | from |
|---|---|---|
| line 5 (top bullet: 87% fully right, 4 of 93 wrong; LLM raters 79–84%) | 26 Nov "judge precision from the author's labels"; 23 Nov "judge precision from full LLM labels (Gemini)"; 2026-11-20 "Evidence precision of the judge" | `results/2026-11-26_labels_human.csv` (+ `_score.json`), `results/2026-11-20_labels.csv`, `results/2026-11-20_labels_claude.csv`, `results/2026-11-23_agreement.json`, `results/2026-11-23_labels_score.json` |
| line 44 (judge precision 0.871 [0.793, 0.934], lenient 0.957, wrong 4/93) | same as above | same as above |
| line 43 (no-tools baseline 0.190): the baseline itself does not use the linker; its comparison with the tools (line 5) does | 2026-11-20 "No-tools baseline" | `results/2026-11-20_baseline_notools.{csv,json}` (unchanged); the with-tools side as above |
| line 45 (vs the EC mapping tool): the agent's side (79–84% / 87%, reviews per right skill 1.2–1.3, relative recall 0.73–0.90); the retriever-vs-retriever part describes the bare `default` linker and stays true of it, but is then not the deployed linker | 25–26 Nov "ESCO Open Access Mapping tool vs linker and agent" | `results/2026-11-26_tool_coverage_top3_{gemini,claude}.json`, `results/2026-11-26_tool_vs_linker*.{csv,json}`, the 93-row labels above |
| line 46 (candidates per search phrase 4 → 6) | 2026-11-19 "Why operating systems never reached the judge" | that entry's runs (7 courses × 3) |
| line 42 (occupation search 0.942): not affected (occupation index, not the skill linker) | 2026-11-20 "Occupation search smoke test" | — |

**Note on candidates per phrase:** README line 46 and the 19 Nov finding say 6 was
adopted (0a71976), and the 93 suggestions of 20 Nov were made with 6. Commit 53fb1c6
(23 Nov) had set `PER_QUERY_K` back to 4 without saying so; 9b3f87b (on master, under
this branch) restores 6 and pins it with a test, and findings (27 Nov) records that the
deployed agent ran with 4 from 53fb1c6 until then. Deploying this branch therefore also
changes the deployed agent from 4 to 6 candidates per phrase, whatever the linker profile.

## 9. Production checklist: the study on course_lines_rerank

**Deployed on 30 Nov 2026.** Production runs 2424358 on `course_lines_rerank`, with the
GPU override (`docker-compose.gpu.yml`). The checks, as reported from the VM:
- **Health:** the profile is active and `unavailable` is `{}`.
- **Limits:** 90 s turn, 10 s call, 9400 MiB minimum free.
- **Warm-up:** 1.10 s.
- **GPU 0:** 8,820 MiB in use.
- **Parity in the production image:** `results/2026-11-30_parity_odyssey-server_2424358.json`
  (15:09–15:13). default 3 of 3, and 3 of 3 with three calls at once; course_lines 123 of
  123; course_lines_rerank 119 of 123, with 4 near-ties (gaps 0.0011–0.0039). Peak memory
  8411 MiB allocated, 9098 MiB reserved.

> **Every restart or rebuild must use both compose files:**
> `sudo GIT_COMMIT=$(git rev-parse --short HEAD) docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build`
> (or `... -f docker-compose.yml -f docker-compose.gpu.yml up -d` without rebuilding).
> A plain `docker compose up -d` starts the container without the GPU. The reranker then
> fails to load, and course_lines_rerank falls back to default. The app keeps working, so
> nothing looks wrong except `/api/health` and the sessions marked `degraded`.

The decision (`results/2026-11-27_linker_decision_report.md`, 30 Nov) is made: the study
runs on `course_lines_rerank`. The checklist uses what the VM runs established:

- **GPU 0:** NVIDIA GeForce RTX 3080 (10 GB), `GPU-3c7da74f-8ff9-7c5c-2a15-bbd01fc1262e`.
- **Image:** `TORCH_VARIANT=cu126`, which gives torch 2.14.0+cu126 and CUDA 12.6
  (`results/2026-11-30_parity_odyssey-server.json`).
- **gcc and libc6-dev:** the GPU build installs them, because Triton needs a C compiler
  (19ef3a0). Without them the reranker does not load
  (`results/2026-11-29_vm_first_turn_timing.json`).
- **Files on the VM, relative to `/mnt/nvme2tb/2026/esco-course-agent`:**
  - the names index: `data/embeddinggemma_en_names_ffda2e52f1f3.npy`;
  - the reranker: `hf-cache/hub/models--Qwen--Qwen3-Reranker-4B`, snapshot `22e68366...`,
    mounted at `/hf`;
  - `results/`.
- **Free memory needed:** 9,400 MiB (`LINKER_RERANK_MIN_FREE_MIB`). The reranker's peak on
  the VM was 9,098 MiB reserved.
- **Timing:** one first turn takes about 37 s. Two at once are both reranked (54 s for the
  second). A third first turn started at the same moment runs on default
  (`..._rerank_fifo.json`).

Every `[ ]` is one step. Do them in order, on the VM, in `/mnt/nvme2tb/2026/esco-course-agent`.

**Before**
- [ ] `git pull` on the branch to deploy (master once the merge is pushed).
  `git log -1 --format=%h` is the commit; record it.
- [ ] Guard (step 0): `find results/sessions -mmin -30 -type f | wc -l` prints 0.
- [ ] `nvidia-smi --query-gpu=index,uuid,name,memory.used,memory.total --format=csv`:
  - GPU 0 is `GPU-3c7da74f-8ff9-7c5c-2a15-bbd01fc1262e`, RTX 3080, `memory.used` near 0.
  - Note GPU 1's UUID and its processes (Ollama).
- [ ] `nvidia-smi --query-compute-apps=gpu_uuid,pid,process_name,used_memory --format=csv`:
  no process on GPU 0.
- [ ] `sha256sum data/embeddinggemma_en_names_ffda2e52f1f3.npy` prints
  `6c102b50fb3e049d52ca56e2c8c43306aa9e031fc70570502982540384c53039`.
- [ ] `ls hf-cache/hub/models--Qwen--Qwen3-Reranker-4B/snapshots/` lists
  `22e683669bc0f0bd69640a1354a6d0aebcfeede5`.
- [ ] `ls -ld results hf-cache`: both are owned by `APP_UID`:`APP_GID` (default 1000:1000).
- [ ] `df -h .`: a few GB free for the CUDA image.

**Configuration**
- [ ] `docker-compose.gpu.yml` comes from the repo (`git status` shows it unmodified): it has
  `TORCH_VARIANT: cu126`, `LINKER_RERANK_DEVICE: "cuda:0"` and
  `device_ids: ["GPU-3c7da74f-8ff9-7c5c-2a15-bbd01fc1262e"]`. If an older copy from the VM
  runs is there as an untracked file, `git pull` refuses to overwrite it: move it away first.
- [ ] `.env`:
  ```
  LINKER_PROFILE=course_lines_rerank
  LINKER_TESTER_ROLES=
  ```
  Leave every other `LINKER_*` setting unset, so the code's defaults apply: call limit 10 s,
  turn limit 90 s, margin 1.25, minimum free memory 9400 MiB, warm-up on, embeddings on the
  CPU. If an old `LINKER_RERANK_MIN_FREE_MIB=8704` or `LINKER_RERANK_TURN_BUDGET_S=60`
  is in `.env`, delete it.

**Build and start** (run the guard again just before)
- [ ] ```bash
  sudo GIT_COMMIT=$(git rev-parse --short HEAD) docker compose \
      -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
  ```
  The build log ends with `pip check` passing.
- [ ] `docker exec esco-assistant printenv ESCO_VERSION` prints the commit recorded above.
- [ ] `docker exec esco-assistant python -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.get_device_name(0))"`
  prints `2.14.0+cu126 12.6 NVIDIA GeForce RTX 3080`.
- [ ] `docker exec esco-assistant gcc --version` prints a version.

**Checks after the start** (the models load and the reranker warms up first, about 45 s)
- [ ] `curl -s 127.0.0.1:8090/api/health | python3 -m json.tool` (add `-u user:password` if
  basic auth is set):
  - `linker.server_profile` and `linker.active_profile` are both `course_lines_rerank`;
  - `linker.fallback_reason` is null and `linker.unavailable` is `{}`;
  - `linker.tester_override` is false and `linker.rerank_fallback_profile` is `default`;
  - `linker.limits` is `rerank_turn_budget_s` 90, `rerank_call_timeout_s` 10,
    `rerank_min_free_mib` 9400;
  - `linker.rerank_mean_s` is set, about 1.1 s (the warm-up).
- [ ] `nvidia-smi --query-compute-apps=gpu_uuid,pid,used_memory --format=csv`: ours on GPU 0
  only, and GPU 1's processes as noted before.
- [ ] Parity in the built image, with the app stopped (the test loads its own copy of the
  reranker, and GPU 0 holds only one). Guard first, then:
  ```bash
  sudo docker compose -f docker-compose.yml -f docker-compose.gpu.yml stop
  sudo docker compose -f docker-compose.yml -f docker-compose.gpu.yml run --rm --no-deps \
      -e PARITY_WRITE=1 -e PARITY_HOST=odyssey-server -v "$PWD/tests:/app/tests:ro" esco-assistant \
      python -m pytest -q tests/test_parity.py tests/test_parity_profiles.py
  sudo docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d
  ```
  All 8 pass. `results/<date>_parity_odyssey-server.json` shows course_lines_rerank
  exact ≥ 111 of 123 (119 on 30 Nov). Copy that file back and commit it. Repeat the
  health check above after the restart.
- [ ] One real first turn on a dev course, logged in as yourself:
  - the "may take up to a minute and a half" step shows;
  - the session file's `linker.turns[0].turn_profile` is `course_lines_rerank`;
  - `linker.degraded` is false;
  - the first turn takes about 40 s or less.

**During the study**
- [ ] Stagger start times: at most two teachers start their first turn at the same moment.
  A third runs on default and its session is marked `degraded`.
- [ ] After each day: `grep -l '"degraded": true' results/sessions/*.json` lists the sessions
  to drop or report separately.
- [ ] Rollback if needed (step 7): set `LINKER_PROFILE=default` in `.env`, run the guard,
  then `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d`.

**After deploying**
- [ ] The README and findings numbers in step 8 were made with `default`. They describe the
  deployed system only once they are rerun on `course_lines_rerank`, or labelled as
  `default`.
