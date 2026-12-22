from app.services.medical_search import is_medical_paper
from app.services.knowledge_graph import assemble_knowledge_graph


def test_medical_screen_rejects_unrelated_records():
    assert is_medical_paper({"title": "Clinical outcomes in patients", "abstract": "A cohort study."})
    assert not is_medical_paper({"title": "Graph coloring algorithms", "abstract": "A new compiler technique."})


def test_graph_paper_preserves_original_source():
    paper = {"title": "Clinical study", "authors": "A. Author", "year": 2024,
             "url": "https://example.org/paper", "doi": "10.1234/test",
             "source": "PubMed", "journal": "Example Journal", "abstract": "Clinical outcomes."}
    graph = assemble_knowledge_graph("Clinical question", [paper], {})
    node = next(n for n in graph["nodes"] if n["type"] == "paper")
    assert node["source"] == "PubMed"
    assert node["url"] == paper["url"]
    assert node["doi"] == paper["doi"]
    assert node["journal"] == paper["journal"]
