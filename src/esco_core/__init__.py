"""Minimal inference path of esco-skill-linker, ported for the agent.

Source: esco-skill-linker at commit 3645d54f296c9dfc51f7a883071c8d98d22326ba
(src/linker.py, src/retrieval/{bm25,dense,fusion}.py). The deployed first stage:
BM25 + EmbeddingGemma, weighted score fusion, English. tests/test_parity.py
checks this reproduces the linker's output.

The course-line profiles (course_lines, course_lines_rerank) are ported from
exactly commit 35512d061d2e748450c2a0f3475ea258d82bfaa4 (branch course-lines,
"Final test set frozen"): src/linker.py and src/retrieval/rerank.py. Those are
the profiles the linker's pre-registered final test evaluates.
tests/test_parity_profiles.py checks them against that commit's fixture.
"""

from esco_core.linker import PROFILES, SkillHit, SkillLinker
from esco_core.occupations import OccupationIndex

LINKER_COMMIT = "3645d54f296c9dfc51f7a883071c8d98d22326ba"
PROFILES_COMMIT = "35512d061d2e748450c2a0f3475ea258d82bfaa4"

__all__ = ["SkillHit", "SkillLinker", "OccupationIndex", "PROFILES",
           "LINKER_COMMIT", "PROFILES_COMMIT"]
