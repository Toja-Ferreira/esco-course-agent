import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import closer_skill_diagnosis as d  # noqa: E402


def test_relations_count_skills_only_and_siblings_need_a_shared_parent():
    def row(a, b, kind="KnowledgeSkillCompetence"):
        return {"conceptType": "KnowledgeSkillCompetence", "conceptUri": a, "broaderType": kind, "broaderUri": b}
    t = d.Hierarchy([row("a", "b"), row("b", "c"), row("a2", "b"), row("x", "G", "SkillGroup"), row("y", "G", "SkillGroup")])
    assert t.relation("a", "c") == "closer is broader, 2 steps"
    assert t.relation("b", "a") == "closer is narrower, 1 step"
    assert t.relation("a", "a2") == "siblings, same parent skill"
    assert t.relation("x", "y") == "siblings, same skill group only"
    assert t.relation("a", "x") == "none of these"


def test_cited_sentences():
    assert [d.cited({1, 2}, b) for b in ({1, 2}, {3}, {1, 2, 3}, {1}, {2, 3})] == [
        "identical", "different", "inside the closer's", "containing the closer's", "partly overlapping"]
