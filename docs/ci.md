# CI

Two workflows in `.github/workflows/`. Neither builds or pushes anything that is deployed: the VM
is updated by hand (`deploy/DEPLOY.md`).

## What runs when

**`ci.yml`**, on every pull request and every push to master:

| job | what | needs |
|---|---|---|
| `tests` | pytest, without the `data`, `model`, `gpu` and `local` tests; `test_page.py` runs in `ui` | the install below |
| `data-tests` | the `data` and `model` tests (not `gpu`, not `local`) | the data asset and EmbeddingGemma; see below |
| `tracing` | `tests/test_tracing.py`, with the optional `.[tracing]` extra installed | |
| `ui` | `tests/test_page.py` in Chromium (Playwright 1.65.2) | |
| `gitleaks` | secrets anywhere in the git history | |
| `readme-check` | `eval/readme_figures.py --check`: the README quotes each figure as computed | |
| `image-deps` | builds the image (CPU variant, not pushed), fails if its tracing packages are not exactly the pinned `tracing` extra, and runs `tests/test_tracing.py` inside it | Docker |

The install is the Dockerfile's: CPU torch 2.14.0, then `requirements.txt` pinned with
`.github/ci-constraints.txt` (the production container's versions), then the package.

`data-tests` downloads the release asset `ci-data-2026-12-05` (the ESCO tables, the skill
vectors and the names index; `.github/data-asset/README.md`) with the workflow's own token,
checks its sha256, and caches it under that hash. EmbeddingGemma is cached under its pinned
revision; downloading it needs the `HF_TOKEN` secret. Without the secret (a fork's pull request)
the model tests are left out, with a notice, and the data-only tests still run.

**`eval.yml`**, the judge regression check (`docs/eval_ci_rule.md`): on demand (Actions tab,
"Run workflow"), every Monday at 06:17 UTC, and on pull requests to master that change the judge
(`suggest.py`, `coverage.py`, `llm_calls.py`, `assistant.py`) or the check's inputs. It calls
DeepSeek with the `DEEPSEEK_API_KEY` secret, about US$ 0.004 a run; without the secret it skips
with a notice. If the account runs out of balance it fails with "DeepSeek balance exhausted: top
up or replace the key; not a regression."

Master requires `tests`, `gitleaks`, `readme-check` and `image-deps` to pass before a pull request
can be merged. The others report but don't block.

## Run it locally

```bash
pytest -m "not data and not model and not gpu and not local" --ignore=tests/test_page.py   # tests
pytest -m "(data or model) and not gpu and not local"        # data-tests: needs data/ and the model
pip install -e ".[tracing]" && pytest tests/test_tracing.py  # tracing
pip install playwright==1.65.2 && playwright install chromium && pytest tests/test_page.py   # ui
gitleaks git --redact -v .                                   # gitleaks
python eval/readme_figures.py --check                        # readme-check
docker build -t esco-assistant:ci . && docker run --rm -v "$PWD:/repo:ro" -w /repo -e PYTHONDONTWRITEBYTECODE=1 \
  esco-assistant:ci python -m pytest -q -p no:cacheprovider tests/test_tracing.py   # image-deps (its pins: see ci.yml)
python eval/judge_ci.py                                      # eval.yml: DEEPSEEK_API_KEY from .env
pytest                                                       # everything, the GPU test included
```

## Update the data asset

When `data/` changes (a new ESCO version, new vectors):

1. Build the archive from `data/`, outside the repo, with a new date in the name:
   `(cd /tmp && ~/esco-course-agent/.github/data-asset/build.sh ~/esco-course-agent/data esco-ci-data-<date>)`.
   It prints the sha256; the same files always give the same archive. Update
   `.github/data-asset/README.md` first if the source or the files changed.
2. Publish it as a new release, leaving the old one in place:
   ```bash
   gh release create ci-data-<date> /tmp/esco-ci-data-<date>.tar.gz /tmp/esco-ci-data-<date>.tar.gz.sha256 \
     --target master --latest=false --title "CI data: <what changed> (<date>)" \
     --notes "sha256 of esco-ci-data-<date>.tar.gz: <sha256>

   $(cat .github/data-asset/README.md)"
   ```
3. In `ci.yml`, job `data-tests`, set `DATA_TAG`, `DATA_FILE` and `DATA_SHA256` to the new values,
   and open a pull request. The new hash means a new cache, so the first run downloads the asset.

## Other upkeep

- **After a new production image:** rebuild `.github/ci-constraints.txt` from
  `docker exec esco-assistant pip freeze --exclude esco-course-agent` on the VM, without the
  GPU-only lines, as its header says.
- **A new EmbeddingGemma revision** (`MODEL_REVISION` in `src/esco_core/dense.py`) gets a new model
  cache by itself.
- **The judge check fails** after a change to the judge: score it properly (`docs/eval_ci_rule.md`).
  If DeepSeek changed the model, measure the spread again and amend the rule with the date.
- **Actions** are pinned to commit SHAs (the version is in the comment); update them by hand or
  with Dependabot.
