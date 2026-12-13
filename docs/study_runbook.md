# Study runbook: 14 to 20 December 2026

Every block says where it runs: **VM** or **laptop**. Emails stay in POF's `.env` on the VM; never put them in this
repository, in a commit or in a file on the laptop.

**To fill in**
- The folder POF is in on the VM: `<pof-dir>` (`POF=` below; `<...>` as in `deploy/DEPLOY.md`), not written here.
- The release commit: **536554a** (`RELEASE=` below; master after PR #15); the same one is in the plan's amendment, rule 2.
  7ebf8a3 (master after PR #13) was the first release, superseded on 12–13 Dec by display fixes before any data.
- The pilot participants' emails are typed once, in step 1.9. They are not written here.

**VM**, first thing in every new terminal (`<...>` as in `deploy/DEPLOY.md`). The VM's shell is zsh, so the blocks are
written for zsh:
```bash
setopt interactive_comments             # so that "# ..." after a command is a comment (zsh's default: an argument)
BASE=<base-dir>
POF=<pof-dir>                           # the folder POF is in
BACKEND=pof-backend
RELEASE=536554a                         # the release commit, 7 characters
# docker compose with the three files: without the second the app loses the GPU, without the third the way to
# Langfuse. GIT_COMMIT is set inside sudo (which drops the environment): a build without it saves "unknown" as the
# commit, and the analysis then leaves the session out (rule 2). Run c from this folder.
c() { sudo GIT_COMMIT=$(git rev-parse --short HEAD) docker compose -f docker-compose.yml -f docker-compose.gpu.yml -f docker-compose.tracing.yml "$@"; }
cd $BASE/esco-course-agent

roles() { sudo docker exec -i -e ACTION="$1" "$BACKEND" python manage.py shell -v 0 -c "$(cat $BASE/esco-course-agent/deploy/pof_roles.py)"; }
codes() { sudo docker exec "$BACKEND" printenv ESCO_INVITED_EMAILS | tr ',' '\n' \
          | docker exec -i esco-assistant python -c "$(cat $BASE/esco-course-agent/eval/invite_codes.py)"; }
traces() { docker exec -i esco-assistant python -c "$(cat $BASE/esco-course-agent/deploy/check_traces.py)"; }
role_count() { sudo docker exec pof-backend python manage.py shell -c "from django.db.models import Count; from api.models import User; [print(r, n) for r, n in User.objects.values_list('role').annotate(n=Count('id')).order_by('role')]"; }
```
- `role_count` counts all of POF's users per role, and changes nothing.
- `roles count`, `roles switch` and `roles restore` read and change the roles of the **invited** only (`deploy/pof_roles.py`).
- `traces` asks Langfuse for the traces of every session file (`deploy/check_traces.py`); it reads only.
- `codes` turns the invited emails into participant codes, in `results/invited_codes.txt`.
- All of them can be run again safely, and none prints an email.

**The 11 teachers.** On 7 Dec, all 11 POF users with the role `teacher` became `esco_test` (before: administrator 8,
staff 1, teacher 11; after: administrator 8, esco_test 11, staff 1). Their ids and roles are on the VM, in
`~/pof-roles-backup-2026-12-07.txt`. **Don't delete or change that file:** step 5.3 gives the roles back from it.

**Why roles need a switch.** POF opens the assistant only to the roles `esco_test` and `administrator`. The invite gives
`esco_test` only on a person's **first** login. Any other invited person who already has an account (`staff`,
`pending`, or a `teacher` added after 7 Dec) doesn't see the assistant until `roles switch`. During the study they then see only the assistant in POF.

## 1. Before launch

**1.1 VM. Nobody in a session:**
```bash
find results/sessions -mmin -30 -type f | wc -l       # must print 0; if not, wait
```

**1.2 VM. Move the test and pilot sessions away** (never the `.salt`: without it, codes no longer match):
```bash
mkdir -p $BASE/esco-backups/before-study
tar czf $BASE/esco-backups/before-study-$(date +%F).tgz -C results sessions .salt
find results/sessions -type f -exec mv -t $BASE/esco-backups/before-study {} +
```

**1.3 VM. Settings.** `nano .env`, and check these lines:
```
REVIEW_DESIGN=1
LINKER_PROFILE=course_lines_rerank
STUDY_CONTACT=...                       # as in the invitation
ESCO_DAILY_LIMIT=400                    # messages to the assistant per day, all teachers together
```

**Tracing** (`docs/tracing.md`). First find Langfuse's web container and its network:
```bash
docker ps --format '{{.Names}}  {{.Image}}  {{.Ports}}' | grep -i langfuse      # the web one: image langfuse/langfuse, not -worker
WEB=<that container's name>
docker inspect $WEB --format '{{range $name, $net := .NetworkSettings.Networks}}{{$name}}{{println}}{{end}}'     # its network
```
In the browser, in Langfuse: a new project for the study (for example `esco-study`), with only the research team as
members, and new API keys in it. Then in `.env`:
```
LANGFUSE_TRACING=1
LANGFUSE_NETWORK=...                    # the network printed above (usually langfuse_default)
LANGFUSE_HOST=http://<web container's name>:3000      # 3000 is the port inside the container; never localhost
LANGFUSE_PUBLIC_KEY=...
LANGFUSE_SECRET_KEY=...
```

**1.4 VM. Deploy the release:**
```bash
git fetch origin && git checkout --detach $RELEASE
c up -d --build
docker exec esco-assistant printenv ESCO_VERSION       # prints the release commit
docker exec esco-assistant printenv REVIEW_DESIGN STUDY_CONTACT
docker exec esco-assistant printenv LANGFUSE_TRACING LANGFUSE_HOST    # 1, and the address
```

**1.5 VM. Health** (the port doesn't answer for about 45 s):
```bash
sleep 60; curl -s 127.0.0.1:8090/api/health | python3 -m json.tool
```
`warm_up` is ok; `linker.server_profile` and `linker.active_profile` are `course_lines_rerank`;
`linker.fallback_reason` is null; `linker.unavailable` is `{}`; `linker.rerank_mean_s` has a value; `tracing` is `on`.

Then Langfuse itself:
```bash
traces            # "Langfuse answers; project: ...", with the study's project
```
"Doesn't answer": check `LANGFUSE_NETWORK` and `LANGFUSE_HOST` against 1.3, and the keys. Sessions work without it, so this
never has to delay the study; set it right and restart with nobody in a session.

**1.6 VM. DeepSeek balance** (a session costs a few cents; keep at least US$ 5):
```bash
docker exec esco-assistant python -c "import os, urllib.request as u; print(u.urlopen(u.Request('https://api.deepseek.com/user/balance', headers={'Authorization': 'Bearer ' + os.environ['DEEPSEEK_API_KEY']}), timeout=20).read().decode())"
```

**1.7 VM. POF, with the invited emails.** POF's `main` must include the invite change (`cd312ec`, merged as `fee67b3`):
```bash
cd $POF && git checkout main && git pull --ff-only
git merge-base --is-ancestor cd312ec HEAD && echo "invite change: yes"
nano .env                # one line, commas between: ESCO_INVITED_EMAILS=first@...,second@...
sudo docker compose up -d --build --no-deps backend     # not "restart": that does not read .env again
docker exec "$BACKEND" printenv ESCO_INVITED_EMAILS | tr ',' '\n' | grep -c @      # how many are invited
cd $BASE/esco-course-agent
```

**1.8 VM. Roles and codes.** Wait until POF opens in the browser, then:
```bash
ls -l ~/pof-roles-backup-2026-12-07.txt                           # there, for the 11 teachers
cp -n ~/pof-roles-backup-2026-12-07.txt $BASE/esco-backups/       # a second copy
role_count                                                        # administrator 8, esco_test 12, staff 1 (below)
roles switch >> $BASE/esco-backups/pof_roles_later.txt            # other invited accounts; ">>", never ">"
cat $BASE/esco-backups/pof_roles_later.txt                        # "id role" of those to restore too; often empty
roles count                                                       # invited: only esco_test (and administrator)
codes                                                             # "N added"
```

`esco_test 12`: the 11 teachers of 7 Dec, and one account that isn't in that backup, most likely the 11 Dec pilot
teacher's. Check who it is in POF → Gestão de utilizadores (the `Teste ESCO` account not in the backup).

**1.9 VM. The pilot participants** (António and the teacher of the 11 Dec pilot), so that the analysis leaves them out.
The pilot teacher's address: the one POF shows for that 12th account. Type the emails, one per line, then Ctrl+D:
```bash
docker exec -i esco-assistant python -c "$(cat eval/invite_codes.py)" --pilot
```

**1.10 Browser, then VM. One whole session inside POF,** with your account (the only one: an administrator; there is
no separate test account) and a made-up or your own course unit, to the thank-you screen. Then close the tab, and
move the test away:
```bash
python3 -c "import json,glob; [print(d['app_version']['commit'], d['design'], d['login'], d['role'], d['linker']['degraded'], bool(d['finished']), d['participant']) for d in map(json.load, map(open, glob.glob('results/sessions/*.json')))]"
                                  # release commit, review, pof, administrator, False, True, and your code (800536...)
traces                                                # a minute after the last message: "0 missing"
find results/sessions -type f -exec mv -t $BASE/esco-backups/before-study {} +
ls results/sessions | wc -l                           # 0
```

**1.11 Laptop. The plan.** Fill in the release commit in `docs/study_analysis_plan.md`, remove its "Draft" line and
commit, **before the first invitation is sent**. Don't deploy again after this: the analysis counts one release.

**1.12** Send the invitation (`docs/study_texts.md`, section 2).

## 2. Each new batch of emails

Before the invitation goes out. **VM:**
```bash
find results/sessions -mmin -30 -type f | wc -l       # 0 if possible: the restart cuts POF for a few seconds
nano $POF/.env                                        # add the new emails to ESCO_INVITED_EMAILS; keep the old ones
(cd $POF && sudo docker compose up -d --no-deps backend)
```
When POF opens in the browser again:
```bash
roles switch >> $BASE/esco-backups/pof_roles_later.txt
roles count
codes                                                 # prints how many are new
```

## 3. Every day, 14 to 20 December

**VM. Sessions** (no names, no text):
```bash
python3 - <<'PY'
import glob, json
rows = [json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob("results/sessions/*.json"))]
review = lambda d: d.get("review") or {}
print("sessions", len(rows), "| teachers", len({d["participant"] for d in rows}),
      "| review completed", sum(bool(review(d).get("finished")) for d in rows),
      "| finished", sum(bool(d["finished"]) for d in rows), "| releases", {d["app_version"]["commit"] for d in rows})
for d in sorted(rows, key=lambda d: d["started"]):
    first = [e["event"] for e in d["first_turn"]]
    v3 = next((e["review"]["v3"] for e in (d["agent"] or {}).get("events", []) if e.get("review")), "ok")
    bad = [name for name, is_so in (("DEGRADED", d["linker"]["degraded"]), ("FIRST ANSWER FAILED", "gave up" in first),
                                    ("nothing suggested", "nothing suggested" in first), ("v3 " + v3, v3 != "ok"),
                                    ("not finished", not d["finished"])) if is_so]
    if bad:
        print(d["started"][:16], d["session"][:8], ", ".join(bad))
PY
```
- **DEGRADED** or **FIRST ANSWER FAILED**: run the health check (1.5) and look at
  `docker logs --since 24h esco-assistant 2>&1 | tail -50`. If health is bad, wait for 0 sessions (1.1) and restart the
  same release: `c up -d --force-recreate`, then 1.5 again.
- **Two releases** in the first line: something was deployed. Write down when, and why.

**VM. Traces:** `traces` prints how many are expected and how many are missing.
- **Some missing:** Langfuse was down or restarting at that time. They can't be recovered, and no measure needs them:
  note the date.
- **"Doesn't answer":** `docker ps | grep -i langfuse`. Start Langfuse again if it stopped; the app needs no restart.
- In Langfuse, filter by **Session** (the file's `session`) or **User** (its `participant`) to read one session.

**VM. Balance:** the command in 1.6. **Backup:** `ls -l $BASE/esco-backups/` has today's `sessions-...tgz`.

## 4. Someone can't get in

**"A aguardar atribuição de perfil" / "Awaiting Role Assignment".** The email they signed in with is not in the list:
a different address (an alias, a shorter form) or a typing mistake.
1. **Browser.** POF as administrator → Gestão de utilizadores → find the person → role **Teste ESCO**. Their page
   updates by itself.
2. Is it someone who was invited? Then the address shown there **must also go on the list**, or the analysis leaves the
   session out: section 2, with that address. Note that it happened (the plan, A6, reports how many).
3. If they were not invited, leave them waiting.

**They see all of POF, or the statistics page, but no assistant.** They have an older account: run section 2's second
block (`roles switch >> ...`), and ask them to reload the page.

**They closed the page.** Nothing is lost: they open the assistant again in the same browser, or start again.
Only the first session with a completed review counts.

## 5. After the deadline (from 21 December)

**5.1 VM. Freeze.** Nobody in a session, then stop the assistant, so that nothing more is written:
```bash
find results/sessions -mmin -30 -type f | wc -l       # must print 0; if not, wait
c stop
```

**5.2 VM. Copy:**
```bash
ls results/sessions/*.json | wc -l
tar czf $BASE/esco-backups/study-final.tgz -C results sessions .salt invited_codes.txt pilot_codes.txt
(cd results && sha256sum sessions/*.json) > $BASE/esco-backups/study-final.sha256
tar czf $BASE/esco-backups/study-for-laptop.tgz -C results sessions invited_codes.txt pilot_codes.txt    # no salt
```
The salt stays on the VM. **Laptop** (`data/` is not in git):
```bash
cd ~/esco-course-agent && mkdir -p data/study
scp "<user>@<vm-host>:<base-dir>/esco-backups/study-for-laptop.tgz" "<user>@<vm-host>:<base-dir>/esco-backups/study-final.sha256" data/study/
cd data/study && tar xzf study-for-laptop.tgz && sha256sum -c --quiet study-final.sha256 && ls sessions/*.json | wc -l
```
No error, and the same number as on the VM.

**5.3 VM. Give the roles back, then empty the invite list** (in this order):
```bash
# the 11 teachers of 7 Dec: only those who were teacher and are still esco_test
cat ~/pof-roles-backup-2026-12-07.txt | sudo docker exec -i pof-backend python manage.py shell -c "import sys; from api.models import User; pairs=[l.split() for l in sys.stdin if len(l.split())==2 and l.split()[0].isdigit()]; print('restored:', sum(User.objects.filter(id=int(i), role='esco_test').update(role=r) for i, r in pairs if r=='teacher'))"
                                                                    # "restored: 11"
[ -s $BASE/esco-backups/pof_roles_later.txt ] && roles restore < $BASE/esco-backups/pof_roles_later.txt     # any others
role_count                                                          # teacher 11 again; esco_test: the pilot teacher's and new accounts
nano $POF/.env                                                      # ESCO_INVITED_EMAILS=
(cd $POF && sudo docker compose up -d --no-deps backend)
docker exec "$BACKEND" printenv ESCO_INVITED_EMAILS | grep -c @     # 0
```
The accounts that weren't in a backup stay as `esco_test`, with nothing but the assistant, until an administrator changes
or deletes them: the 11 Dec pilot teacher's, and those created by the study.

**5.4 Laptop. The analysis:**
```bash
cd ~/esco-course-agent
.venv/bin/python eval/study_analysis.py data/study/sessions --since 2026-12-14 --until 2026-12-20 --release <release commit> \
    --invited data/study/invited_codes.txt --pilot data/study/pilot_codes.txt --team <your code, 800536..., from 1.10> \
    --codes data/study/sheets --out data/study/result.json
```
Fill in the sheets in `data/study/sheets` and run it again. `--team` leaves out your own sessions (you are the only team
member); the analysis also leaves out every typed login.

**5.5 Deleting the data.**

**By 20 Jan 2027 (one month after the study ends): the traces in Langfuse.** In the browser, in Langfuse, the study's
project → Traces → environment `study` (the selector at the top), select all → Delete. Langfuse deletes in the
background; the next day, check on the VM that none is left:
```bash
docker exec esco-assistant python -c "
import logging; logging.getLogger('langfuse').setLevel(logging.CRITICAL)
from datetime import datetime
from esco_agent import tracing
api, n, c = tracing.client().api, 0, None
while True:
    r = api.observations.get_many(environment='study', is_root_observation=True, fields='core', limit=100, cursor=c, from_start_time=datetime(2026, 12, 1))
    n, c = n + len(r.data), r.meta.cursor
    if not c: break
print('study traces:', n)"                                          # study traces: 0
```
This needs the `LANGFUSE_...` lines still in `.env`: take them out only after it says 0. Delete any backup of Langfuse
made since the pilot.

**When the results are published: the session files,** everywhere they are:
- **VM:** `results/sessions`, `results/invited_codes.txt`, `results/pilot_codes.txt`, and in `esco-backups` the
  `sessions-*`, `study-*` and `before-study*` files. Stop the nightly backup (`crontab -e`).
- **Laptop:** `data/study`.

Until the traces are deleted, `LANGFUSE_TRACING=0` in the VM's `.env` (then `c up -d`) stops later use being traced;
the other four `LANGFUSE_...` lines go after the check above says 0.
