"""SkillLinker: the linker's first stage (hybrid BM25 + dense), English only,
with the linker's course-line profiles as options.

Copied from esco-skill-linker @ 3645d54f, src/linker.py (SkillLinker.__init__,
first_stage, link). Changes from the linker:
  - English only; the fusion weight is hardcoded (see FUSION_WEIGHT);
  - no LLM reranker;
  - link() returns SkillHit objects with label, type and score, because the
    agent's tools need them (the linker returned bare URIs);
  - data files are read from one directory (ESCO_DATA_DIR, default ./data).

Profiles: copied from esco-skill-linker @ 35512d061d2e748450c2a0f3475ea258d82bfaa4
(PROFILES, the name run in first_stage, the cross-encoder step in link). The
linker builds one SkillLinker per profile; the agent serves all of them from one
instance (one BM25 index and one EmbeddingGemma), so a profile is chosen per
call and its extra resources (names index, reranker) are loaded once, only if
asked for (load_names, load_reranker). The arithmetic is the linker's:
  - "default" is the 3645d54f linker exactly (tests/test_parity.py);
  - the name run scores each skill by its best single label, embedded alone
    (the linker's names index, read from a file, never rebuilt here);
  - the reranker reorders the fused top cross_depth (rerank_at_depth).
For a reranked call, SkillHit.score is the reranker's score (in [0, 1], best
first); below the reranked block it would be the fused score, but link_text
never asks for more than cross_depth skills.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from rank_bm25 import BM25Okapi

from esco_core.dense import EMBEDDINGS_FILE, DenseIndex
from esco_core.rerank import RERANKERS, CausalYesNoReranker, rerank_at_depth
from esco_core.retrieval import (build_documents, clean, get_stemmer,
                                 get_stopwords, tokenize, top_n,
                                 weighted_score_fusion)

LANG = "en"
RUN_DEPTH = 200  # fusion input depth, as in the linker's experiment 13

# BM25's weight in the hybrid, selected on dev in the linker's experiment 13
# (results/fusion_dev.csv: 0.4 -> nDCG@10 0.379683 vs 0.3 -> 0.379445).
# The linker read this from the CSV at runtime; hardcoded here so a rerun of
# that experiment can't change it. Portuguese would be 0.3.
FUSION_WEIGHT = 0.4

# The linker's PROFILES @ 35512d0, plus "default": the deployed configuration.
PROFILES: dict[str, dict] = {
    "default": {},
    # BM25 0.2, a run scoring each skill by its best-matching single label 0.4,
    # the document run 0.4 (CPU).
    "course_lines": {"bm25_weight": 0.2, "name_weight": 0.4},
    # Qwen3-Reranker-4B over the fused top 50 (GPU).
    "course_lines_rerank": {"bm25_weight": 0.1, "cross_rerank": "qwen3-4b",
                            "cross_depth": 50},
}

# The linker's cache file for the names index: cache_path("embeddinggemma",
# "en", "names", n) with n = 101,488 English labels (preferred, alt, hidden)
# of the 13,939 skills. load_names checks the file's sha256: of the linker
# machine's cache file (built 26 Nov 00:15, before the profiles' fixture and the
# frozen commit; the linker repo records no hash of its own).
NAMES_FILE = "embeddinggemma_en_names_ffda2e52f1f3.npy"
NAMES_SHA256 = "6c102b50fb3e049d52ca56e2c8c43306aa9e031fc70570502982540384c53039"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def needs(profile: str) -> set[str]:
    """Extra resources a profile needs: "names" and/or "reranker"."""
    opts = PROFILES[profile]
    return ({"names"} if opts.get("name_weight") else set()) | (
        {"reranker"} if opts.get("cross_rerank") else set())


def data_dir() -> Path:
    return Path(os.environ.get("ESCO_DATA_DIR", "data")).resolve()


@dataclass(frozen=True)
class SkillHit:
    uri: str
    label: str
    skill_type: str   # ESCO: "skill/competence" or "knowledge"
    score: float      # fused score, in [0, 1]
    description: str = ""   # ESCO's own definition of the skill
    reuse_level: str = ""   # ESCO: transversal, cross-sector, sector- or occupation-specific


class SkillLinker:
    def __init__(self, data: Path | None = None, device: str | None = None):
        data = Path(data) if data is not None else data_dir()

        texts = pd.read_parquet(data / "texts.parquet")
        labels = pd.read_parquet(data / "labels.parquet")
        skills = pd.read_parquet(data / "skills.parquet")

        # Sorted URI order is the row order of the cached skill embeddings.
        self.uris = np.asarray(sorted(skills["conceptUri"]))
        t = texts[(texts["language"] == LANG) & (texts["conceptKind"] == "skill")]
        preferred = dict(zip(t["conceptUri"], t["preferredLabel"]))
        description = dict(zip(t["conceptUri"], t["description"]))
        a = labels[(labels["language"] == LANG) & (labels["labelType"] == "alt")]
        alt: dict[str, list[str]] = {}
        for uri, label in zip(a["conceptUri"], a["label"]):
            alt.setdefault(uri, []).append(label)

        self.label = preferred
        self.description = description
        self.skill_type = dict(zip(skills["conceptUri"], skills["skillType"]))
        self.reuse_level = (dict(zip(skills["conceptUri"], skills["reuseLevel"].fillna("")))
                            if "reuseLevel" in skills else {})

        docs = build_documents(list(self.uris), preferred, alt, description)
        self.stemmer = get_stemmer(LANG)
        self.stopwords = get_stopwords(LANG)
        self.bm25 = BM25Okapi([tokenize(d, self.stemmer, self.stopwords)
                               for d in docs])
        self.dense = DenseIndex(data / EMBEDDINGS_FILE, len(self.uris),
                                device=device)
        self.weight = FUSION_WEIGHT

        self.dense.encode_queries(["warm up"])  # load the model now, not on query 1
        self._data = data
        self.names = None    # load_names()
        self.cross = None    # load_reranker()

    # --- extra resources of the profiles ---------------------------------------

    def load_names(self, path: Path | None = None) -> None:
        """The names index: one EmbeddingGemma vector per English label of each
        skill, in the linker's row order (conceptUri, labelType, label)."""
        labels = pd.read_parquet(self._data / "labels.parquet")
        n = labels[(labels["language"] == LANG)
                   & labels["conceptUri"].isin(set(self.uris))]
        n = n.sort_values(["conceptUri", "labelType", "label"])
        path = Path(path) if path is not None else self._data / NAMES_FILE
        digest = sha256_of(path)
        if digest != NAMES_SHA256:
            raise ValueError(f"{path}: sha256 {digest[:12]}..., expected the linker's "
                             f"{NAMES_SHA256[:12]}...")
        emb = np.load(path)
        if emb.shape[0] != len(n):   # the file is right; the labels must be too
            raise ValueError(f"{len(n)} English labels in {self._data / 'labels.parquet'}, "
                             f"the names index has {emb.shape[0]} rows")
        pos = {u: i for i, u in enumerate(self.uris)}
        self.name_owner = np.array([pos[u] for u in n["conceptUri"]])
        self.names = emb

    def load_reranker(self, device: str = "cuda", path: str | None = None,
                      key: str = "qwen3-4b") -> None:
        cross = CausalYesNoReranker(RERANKERS[key], device=device, path=path).load()
        # The linker's reranker text (experiment 14): label and full description.
        self.cross_text = {u: f"{self.label[u]}. {self.description[u]}"
                           if self.description.get(u) else self.label[u]
                           for u in self.uris}
        self.cross = cross

    def ready(self, profile: str) -> bool:
        """Whether this profile's extra resources are loaded."""
        return all({"names": self.names is not None,
                    "reranker": self.cross is not None}[r] for r in needs(profile))

    # --- ranking ---------------------------------------------------------------

    def first_stage(self, text: str, bm25_weight: float | None = None,
                    name_weight: float = 0.0) -> list[tuple[str, float]]:
        """Every fused skill (~330), best first. Expects clean()ed text.
        With the defaults, the 3645d54f linker exactly."""
        weight = self.weight if bm25_weight is None else bm25_weight
        tokens = tokenize(text, self.stemmer, self.stopwords)
        # A query made only of stopwords has no lexical signal; leaving the
        # BM25 run empty lets the dense run decide alone.
        lexical = ({"q": top_n(self.bm25.get_scores(tokens), self.uris,
                               RUN_DEPTH)} if tokens else {})
        qvec = self.dense.encode_queries([text])[0]
        dense = {"q": top_n(self.dense.scores_for(qvec), self.uris, RUN_DEPTH)}
        if not name_weight:
            return weighted_score_fusion([lexical, dense],
                                         [weight, 1.0 - weight])["q"]
        if weight + name_weight > 1.0 + 1e-9:
            raise ValueError("bm25_weight + name_weight must not exceed 1")
        if self.names is None:
            raise RuntimeError("the names index is not loaded (load_names)")
        best = np.full(len(self.uris), -np.inf)
        np.maximum.at(best, self.name_owner, qvec @ self.names.T)
        names = {"q": top_n(best, self.uris, RUN_DEPTH)}
        return weighted_score_fusion(
            [lexical, dense, names],
            [weight, 1.0 - weight - name_weight, name_weight])["q"]

    def ranked(self, text: str, profile: str = "default") -> list[tuple[str, float]]:
        """The profile's first stage on clean()ed text: (uri, fused score), best first."""
        opts = PROFILES[profile]
        return self.first_stage(text, opts.get("bm25_weight"), opts.get("name_weight", 0.0))

    def rerank(self, text: str, ranked: list[tuple[str, float]],
               depth: int) -> list[tuple[str, float]]:
        """The reranker over the top `depth` of a first stage: (uri, score), reranked
        block first (reranker scores), then the rest in first-stage order."""
        if self.cross is None:
            raise RuntimeError("the reranker is not loaded (load_reranker)")
        uris = [u for u, _ in ranked]
        cands = uris[:depth]
        scores = dict(zip(cands, self.cross.score_pairs([(text, self.cross_text[c])
                                                         for c in cands])))
        fused = dict(ranked)
        return [(u, scores.get(u, fused[u])) for u in rerank_at_depth(uris, scores, depth)]

    def hits(self, ranked: list[tuple[str, float]], k: int) -> list[SkillHit]:
        return [SkillHit(u, self.label.get(u, u), self.skill_type.get(u, ""), s,
                         self.description.get(u) or "", self.reuse_level.get(u, ""))
                for u, s in ranked[:k]]

    def link(self, text: str, k: int = 10, profile: str = "default") -> list[SkillHit]:
        if profile not in PROFILES:
            raise ValueError(f"unknown profile {profile!r}; expected one of {list(PROFILES)}")
        text = clean(text)
        ranked = self.ranked(text, profile)
        opts = PROFILES[profile]
        if opts.get("cross_rerank"):
            ranked = self.rerank(text, ranked, opts["cross_depth"])
        return self.hits(ranked, k)
