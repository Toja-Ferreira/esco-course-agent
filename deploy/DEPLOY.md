# Deploying on the university VM

The assistant runs in Docker next to POF, listens only on `127.0.0.1:8090`, and
nginx serves it at `/esco/` on POF's address. POF's tab
(`/pof/esco-assistant`) shows it in a frame; logins are POF's.

Placeholders: `<vm-host>` (the VM's address), `<user>` (your login on it), `<base-dir>`
(the folder holding POF and this repo). Paths below assume POF at `<base-dir>/Pof` and
this repo next to it.
Nothing here touches the other projects on the server.

## 0. POF first

1. Merge PR #8 on GitHub.
2. On the VM, update and redeploy POF **the way POF is normally deployed**
   (ask Claude Code in the POF repo if unsure: "how do I deploy main on the VM?"):
   ```bash
   cd <base-dir>/Pof && git pull
   ```
3. Apply the migration (adds the `esco_test` role; touches no data):
   ```bash
   docker exec <pof-backend-container> python manage.py migrate
   docker exec <pof-backend-container> python manage.py showmigrations api | tail -3   # 0018 has [X]
   ```

## 1. Get the code and the data

```bash
cd <base-dir>
git clone https://github.com/Toja-Ferreira/esco-course-agent.git
cd esco-course-agent
mkdir -p data results hf-cache
```

From **your laptop**, copy the ESCO data (5 parquet files + the `.npy` skill vectors):
```bash
scp ~/esco-course-agent/data/* <user>@<vm-host>:<base-dir>/esco-course-agent/data/
```

## 2. Settings

```bash
cp .env.example .env
nano .env
```
Fill in `DEEPSEEK_API_KEY` and `HF_TOKEN`, and add your user's ids:
```bash
echo "APP_UID=$(id -u)" >> .env; echo "APP_GID=$(id -g)" >> .env
chmod 600 .env
```
`HOST`, `PORT`, `ESCO_AUTH`, `POF_API_URL` and `ESCO_DATA_DIR` are set by
`docker-compose.yml` and need no change. Leave the `UA_OAUTH_*` lines empty.

## 3. Start

GIT_COMMIT=$(git rev-parse --short HEAD) docker compose up -d --build   # first build: several minutes (torch)
docker compose up -d --build      # first build: several minutes (torch)
docker compose logs -f            # Ctrl+C to stop following
```

Checks:
```bash
curl -s 127.0.0.1:8090/api/me; echo                    # {"mode": "pof", ...}
# POF's backend reachable from the container (expect "HTTP Error 401"):
docker exec esco-assistant python -c "import os, urllib.request as u; u.urlopen(os.environ['POF_API_URL'] + '/api/auth/user/')"
# download the embedding model now, not on the first teacher's message:
docker exec esco-assistant python -c "from esco_core.dense import MODEL_ID, MODEL_REVISION; from sentence_transformers import SentenceTransformer; SentenceTransformer(MODEL_ID, revision=MODEL_REVISION); print('model ok')"
```
The app joins POF's Docker network to reach POF's backend container directly (a host
firewall may block containers from reaching host ports). Set both in `.env`:
`POF_NETWORK` (`docker inspect <pof-backend-container>` shows it) and `POF_API_URL`
(`http://<pof-backend-container>:<port>`).

## 4. nginx

```bash
sudo cp /etc/nginx/sites-enabled/pof ~/pof.nginx.bak
sudo nano /etc/nginx/sites-enabled/pof
```
Inside the `server { ... }` block, next to the other `location` blocks, add:
```nginx
    location = /esco { return 301 /esco/; }
    location ^~ /esco/ {
        proxy_pass http://127.0.0.1:8090/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_buffering off;          # replies are streamed
        proxy_read_timeout 300s;
    }
```
```bash
sudo nginx -t && sudo systemctl reload nginx
curl -sI http://<vm-host>/esco/ | grep -iE "^HTTP|x-frame"   # 200 or 302, SAMEORIGIN
```
(`nginx -t` failing changes nothing; fix the typo, or restore the backup.)

## 5. End-to-end test

1. Log in to POF with your UA account (administrator) → sidebar → Assistente ESCO.
   Do one short session to the closing questions.
2. Give the `esco_test` role to a second account (POF's user admin page) and
   log in with it: only the assistant tab, other POF pages bounce back.
3. If the UA login itself fails after the POF update: `git revert 455dfdb`
   in POF (the OAuth state check) and redeploy POF.
4. Sessions appear in `results/sessions/` with `"role"` set; delete your test
   sessions before the study starts.

## 6. Backups (sessions and the salt)

```bash
mkdir -p <base-dir>/esco-backups
crontab -e
```
Add:
```
15 3 * * * tar czf <base-dir>/esco-backups/sessions-$(date +\%F).tgz -C <base-dir>/esco-course-agent/results sessions .salt
```
Keep the salt with the sessions: without it, a teacher's sessions can no longer
be linked to each other.

## 7. Pre-study release on the VM (master after the pre-study merge, 5 Dec 2026)

Run in order, in `<base-dir>/esco-course-agent`. `C` keeps both compose files in every
command; with basic auth set, add `-u user:password` to each `curl`.

```bash
cd <base-dir>/esco-course-agent
C="docker compose -f docker-compose.yml -f docker-compose.gpu.yml"
```

**1. Session guard.** No teacher in a session; run it again right before each restart:
```bash
find results/sessions -mmin -30 -type f | wc -l     # must print 0; if not, wait
```

**2. Pull, build and start** (both compose files):
```bash
git checkout master && git pull --ff-only
git log --oneline -1                                # the pushed master commit
sudo GIT_COMMIT=$(git rev-parse --short HEAD) $C up -d --build
docker exec esco-assistant printenv ESCO_VERSION    # prints that commit
```

**3. Wait for the warm-up, then check health.** The port does not answer for about 45 s:
```bash
sleep 60
curl -s 127.0.0.1:8090/api/health | python3 -m json.tool
```
Check that:
- `warm_up` is `ok`;
- `linker.server_profile` and `linker.active_profile` are `course_lines_rerank`;
- `linker.fallback_reason` is null and `linker.unavailable` is `{}`;
- `linker.rerank_mean_s` is set.

If not, wait 30 s more and check again before looking further.

**4. Stop the app, run parity and the timing in one-off containers, start again.** The
tests and the timing each load their own reranker, and GPU 0 holds only one. Guard first:
```bash
find results/sessions -mmin -30 -type f | wc -l     # must print 0
sudo $C stop
sudo $C run --rm --no-deps \
    -e PARITY_WRITE=1 -e PARITY_HOST=odyssey-server -v "$PWD/tests:/app/tests:ro" esco-assistant \
    python -m pytest -q tests/test_parity.py tests/test_parity_profiles.py
sudo $C run --rm --no-deps -v "$PWD/courses:/app/courses:ro" esco-assistant \
    python -m esco_agent.first_turn_timing \
      courses/industrial-electronics.json courses/maths-and-statistics.json courses/programming-fundamentals.json \
      --profiles course_lines_rerank \
      --out results/$(date +%F)_vm_first_turn_timing.json
sudo GIT_COMMIT=$(git rev-parse --short HEAD) $C up -d
sleep 60
curl -s 127.0.0.1:8090/api/health | python3 -m json.tool   # the same checks as in 3
```
- Parity: all 8 pass, and `results/<date>_parity_odyssey-server.json` shows
  course_lines_rerank exact ≥ 111 of 123 (119 on 30 Nov).
- Timing: one first turn, then 3 at once, on course_lines_rerank. Read each session's
  time, `ran` and `degraded`. It costs about 4 first turns of DeepSeek tokens.
- `courses/` is not in the repo; copy the dev course files first, if they aren't on the VM.
- Copy both result files to the laptop and commit them there.

**5. One Portuguese session in POF.** Log in with your UA account → Assistente ESCO →
Português. Paste a course page, go through the first answer and one more turn, and
check that:
- the first turn ends in about 40 s or less;
- the reply is in European Portuguese, and the sentences it quotes are the page's;
- the session file has `linker.turns[0].turn_profile` set to `course_lines_rerank` and
  `linker.degraded` false:
  ```bash
  ls -t results/sessions/*.json | head -1 | xargs python3 -c "import json,sys; s=json.load(open(sys.argv[1])); print(s['linker']['turns'][0]['turn_profile'], s['linker']['degraded'])"
  ```

Delete that test session before the study starts.

## Later

> **The linker runs on the GPU (since 30 Nov 2026; `deploy/LINKER_PROFILES.md`, step 9).**
> Every restart, update or rebuild must use both compose files:
> `sudo GIT_COMMIT=$(git rev-parse --short HEAD) docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build`
> A plain `docker compose up -d` (or `up -d --build`) starts the container without the
> GPU. The reranker then fails to load, and the study's linker (course_lines_rerank) falls
> back to default without stopping the app. Check `/api/health` after every restart.

> **With tracing on** (`LANGFUSE_TRACING=1`, the study; `docs/study_runbook.md`), every command also needs
> `-f docker-compose.tracing.yml`: without it the app loses its way to Langfuse (sessions still work).

> **Start-up takes about 45 s (since 3 Dec 2026).** Before it accepts sessions, the app
> starts the ESCO server and runs one warm-up search, so the first teacher does not wait
> ~40 s for it. Until then the port does not answer (nginx gives 502): wait about a
> minute after `up -d` before checking. `/api/health` then shows the warm-up's outcome
> under `warm_up` (`ok`, and the seconds it took).
> Apply the same two `-f` options to the update, stop and restart commands below.

- Update: `git pull && GIT_COMMIT=$(git rev-parse --short HEAD) docker compose up -d --build`.
  If docker runs through sudo, put the variable after it, since sudo drops the
  environment: `sudo GIT_COMMIT=$(git rev-parse --short HEAD) docker compose up -d --build`.
  Check: `docker exec esco-assistant printenv ESCO_VERSION` prints the commit.
  The commit is saved in every session file (`app_version`), next to a hash of the code,
  so each result can be tied to the version that produced it. Without `GIT_COMMIT` the
  commit reads `unknown`, but the code hash still tells versions apart.
- Stop: `docker compose down` (sessions stay in `results/`).
- Remove completely: `docker compose down`, delete the nginx block, `sudo systemctl reload nginx`.
- The daily model-turn cap is `ESCO_DAILY_LIMIT` in `.env` (default 400).
