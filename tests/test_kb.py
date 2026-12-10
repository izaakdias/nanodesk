from nanodesk.tools.kb import KnowledgeBase
from nanodesk.wiring import ROOT


def test_search_finds_relevant_passage():
    kb = KnowledgeBase.from_paths([ROOT / "configs/kb/telco"])
    hits = kb.search("quanto custa o plano de 50 GB?")
    assert hits and "89,90" in hits[0]["text"]


def test_accents_and_plurals():
    kb = KnowledgeBase.from_paths([ROOT / "configs/kb/bistro"])
    assert kb.search("horarios de sabado")
