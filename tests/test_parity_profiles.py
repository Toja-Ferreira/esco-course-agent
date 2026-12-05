"""The course-line profiles must reproduce esco-skill-linker's own fixture.

Reference: tests/fixtures/course_lines_top3.json from esco-skill-linker @
35512d061d2e748450c2a0f3475ea258d82bfaa4 (copied to tests/reference/): the top 3
of each profile on the 123 dev course lines. The linker's tests check it the
same way (tests/test_linker.py, class Profiles):
  - course_lines: exact on every line;
  - course_lines_rerank (embeddings on the CPU, the reranker on the GPU, as deployed):
    exact on at least 90% of lines; elsewhere only swaps
    between candidates whose reranker scores are within 0.01 (fp16 scores move
    with which pairs share a batch).

With PARITY_WRITE=1 each test writes its result to results/<date>_parity_<host>.json (parity_record).

Needs the real data (ESCO_DATA_DIR, with the names index for course_lines) and
the models; skipped otherwise. The reranker test is marked gpu and skips
without CUDA, so the default suite runs anywhere.
"""

import json
from pathlib import Path

import pytest
from parity_record import record

from esco_core.linker import EMBEDDINGS_FILE, NAMES_FILE, SkillLinker, data_dir

pytestmark = [pytest.mark.data, pytest.mark.model]
from esco_core.retrieval import clean

REFERENCE = Path(__file__).parent / "reference" / "linker_35512d0_course_lines_top3.json"
TIE = 0.01


@pytest.fixture(scope="module")
def fixture():
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def linker():
    if not (data_dir() / EMBEDDINGS_FILE).exists():
        pytest.skip(f"no data in {data_dir()}")
    return SkillLinker(device="cpu")


def top3(linker, text, profile):
    return [h.uri for h in linker.link(text, k=3, profile=profile)]


def test_course_lines_matches_linker(linker, fixture):
    if not (data_dir() / NAMES_FILE).exists():
        pytest.skip(f"no names index {NAMES_FILE} in {data_dir()}")
    linker.load_names()
    diff = [k for k, text in fixture["lines"].items()
            if top3(linker, text, "course_lines") != fixture["course_lines"][k]]
    record("course_lines", exact=len(fixture["lines"]) - len(diff), of=len(fixture["lines"]),
           differing=diff)
    assert diff == [], f"{len(diff)} of {len(fixture['lines'])} lines differ: {diff[:5]}"


def test_default_unchanged_by_loaded_extras(linker):
    """Loading a profile's resources must not change the default ranking."""
    from test_parity import QUERIES, REFERENCE as DEFAULT_REF
    if not (data_dir() / NAMES_FILE).exists():
        pytest.skip("no names index")
    linker.load_names()
    expected = json.loads(DEFAULT_REF.read_text())
    for key, q in QUERIES.items():
        got = [u for u, _ in linker.first_stage(clean(q))[:len(expected[key])]]
        assert got == [u for u, _ in expected[key]], key


@pytest.mark.gpu
@pytest.mark.slow
def test_course_lines_rerank_matches_linker(fixture):
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("Qwen3-Reranker-4B needs a GPU")
    if not (data_dir() / EMBEDDINGS_FILE).exists():
        pytest.skip(f"no data in {data_dir()}")
    # the production split (server.py, LINKER_EMBED_DEVICE=cpu): embeddings on the CPU,
    # only the reranker on the GPU. All on the GPU runs out of memory on a 10 GB card.
    L = SkillLinker(device="cpu")
    torch.cuda.reset_peak_memory_stats()
    try:
        L.load_reranker(device="cuda")
    except OSError as exc:   # weights not in the local cache
        pytest.skip(f"reranker weights not available locally: {exc}")
    exact, near_ties, too_far = 0, {}, []
    for k, text in fixture["lines"].items():
        got, want = top3(L, text, "course_lines_rerank"), fixture["course_lines_rerank"][k]
        if got == want:
            exact += 1
            continue
        q = clean(text)
        score = dict(zip(got + want, L.cross.score_pairs([(q, L.cross_text[u]) for u in got + want])))
        gaps = [(r, a, b, abs(score[a] - score[b])) for r, (a, b) in enumerate(zip(got, want), 1) if a != b]
        near_ties[k] = [{"rank": r, "got": a, "want": b, "gap": round(g, 5)} for r, a, b, g in gaps]
        too_far += [f"{k} rank {r}: {a} vs {b} (gap {g:.4f})" for r, a, b, g in gaps if g >= TIE]
    mib = 2**20
    record("course_lines_rerank", exact=exact, of=len(fixture["lines"]), tie_tolerance=TIE,
           near_ties=near_ties,
           peak_gpu_mib={"max_memory_allocated": round(torch.cuda.max_memory_allocated() / mib),
                         "max_memory_reserved": round(torch.cuda.max_memory_reserved() / mib)},
           split="embeddings on the CPU, the reranker on the GPU")
    print(f"\ncourse_lines_rerank: {exact} of {len(fixture['lines'])} lines exact; reranker peak "
          f"GPU memory {torch.cuda.max_memory_allocated() / mib:.0f} MiB allocated, "
          f"{torch.cuda.max_memory_reserved() / mib:.0f} MiB reserved")
    assert not too_far, too_far
    assert exact >= 0.9 * len(fixture["lines"]), f"only {exact} of {len(fixture['lines'])} exact"


def test_default_is_identical_under_three_concurrent_calls(linker, monkeypatch):
    """The deployed path (async link_text -> CPU worker -> first_stage) with three
    calls at once must give the 3645d54f reference rankings."""
    import asyncio

    from test_parity import QUERIES, REFERENCE as DEFAULT_REF

    from esco_mcp import server
    from esco_mcp.linker_runtime import LinkerRuntime

    monkeypatch.delenv("LINKER_PROFILE", raising=False)
    monkeypatch.delenv("LINKER_TESTER_ROLES", raising=False)
    monkeypatch.setattr(server, "_state", {"linker": linker, "runtime": LinkerRuntime(linker).load()})
    server._ready.set()
    expected = json.loads(DEFAULT_REF.read_text())

    async def go():
        keys = sorted(QUERIES)
        outs = await asyncio.gather(*(server.link_text(QUERIES[k], k=len(expected[k])) for k in keys))
        return dict(zip(keys, outs))

    outs = asyncio.run(go())
    same = [k for k, out in outs.items()
            if [s["id"] for s in out["skills"]] == [u.rsplit("/", 1)[1] for u, _ in expected[k]]]
    record("default_three_concurrent", exact=len(same), of=len(outs))
    for key, out in outs.items():
        assert out["linker"]["profile"] == "default"
        got = [("http://data.europa.eu/esco/skill/" + s["id"], s["score"]) for s in out["skills"]]
        assert [u for u, _ in got] == [u for u, _ in expected[key]], key
        assert all(abs(s - e) <= 1e-3 for (_, s), (_, e) in zip(got, expected[key]))  # rounded to 3 places
