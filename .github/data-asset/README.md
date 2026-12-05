# ESCO data for esco-course-agent's CI

The files the data tests of [esco-course-agent](https://github.com/Toja-Ferreira/esco-course-agent)
read from `ESCO_DATA_DIR`, packed for its CI (`.github/workflows/ci.yml`, job data-tests).
`SHA256SUMS` lists each file's sha256; the archive's own sha256 is in the release notes and the workflow.

| file | what |
|---|---|
| `skills.parquet`, `texts.parquet`, `labels.parquet`, `occupations.parquet`, `occupation_skill_relations.parquet` | ESCO v1.2.1 tables (English and Portuguese) |
| `embeddinggemma_en_labels_desc_e4d6efad9018.npy` | one vector per skill (13,939), from its English label and description |
| `embeddinggemma_en_names_ffda2e52f1f3.npy` | the names index: one vector per English skill name (101,488 preferred, alternative and hidden labels) |

**Source.** ESCO v1.2.1 (released 10 Dec 2025), classification, CSV, `en` and `pt`, downloaded from
https://esco.ec.europa.eu/en/use-esco/download on 28 Aug 2026. The tables were built by the ingest
step of [esco-skill-linker](https://github.com/Toja-Ferreira/esco-skill-linker), and the vectors
with google/embeddinggemma-300m at revision 57c266a740f537b4dc058e1b0cda161fd15afa75.

**ESCO.** This service uses the [ESCO classification](https://esco.ec.europa.eu/) of the European
Commission. This is a modified version of ESCO: selected tables converted to Parquet, and embedding
vectors computed from its labels and descriptions. ESCO may be reused under the Commission Decision
of 12 December 2011 on the reuse of Commission documents (2011/833/EU)
(https://esco.ec.europa.eu/en/about-esco/faq).

**Embeddings.** The vectors are output of EmbeddingGemma. Gemma is provided under and subject to the
Gemma Terms of Use found at https://ai.google.dev/gemma/terms.

**Not included.** The model weights: EmbeddingGemma's are gated on Hugging Face and redistributing
them carries the Gemma terms' conditions, so CI downloads them with its own token; Qwen3-Reranker-4B
is needed only by a GPU test that CI does not run. The dev course pages (`courses/`) and session files
are not ESCO data and the data tests do not need them.
