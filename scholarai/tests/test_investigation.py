from unittest.mock import Mock, patch

import pytest
import requests

from app import create_app
from app.services.errors import IntegrationError
from app.services.investigation import investigate
from app.services.research import categorize_paper
from app.services.scholarxiv import build_search_queries, search_papers


class TestConfig:
    TESTING = True
    SECRET_KEY = "test"
    SCHOLARXIV_API_KEY = "test-scholar-key"
    SCHOLARXIV_BASE_URL = "https://scholarxiv.com"
    SCHOLARXIV_TIMEOUT = 1
    SCHOLARXIV_MAX_RESULTS = 5
    SCHOLARXIV_QUERY_RESULTS = 5
    SCHOLARXIV_MAX_PAGES = 2
    GEMINI_API_KEY = "test-gemini-key"
    GEMINI_MODEL = "gemini-test-model"
    GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
    GEMINI_TIMEOUT = 1
    GEMINI_MAX_ANALYSIS_PAPERS = 20


def _scholarxiv_response(papers=None, note="", sources=None, has_more=False):
    response = Mock()
    response.status_code = 200
    response.ok = True
    response.headers = {}
    response.json.return_value = {
        "data": papers or [],
        "sources": sources or ["arxiv", "pubmed", "europepmc"],
        "bySource": {
            "arxiv": {"count": len(papers or []), "hasMore": has_more},
            "pubmed": {"count": 0, "hasMore": False},
            "europepmc": {"count": 0, "hasMore": False},
        },
        "note": note,
        "pagination": {
            "page": 0, "limit": 5, "hasMore": has_more,
            "nextPage": 1 if has_more else None,
        },
    }
    return response


def test_build_search_queries_expands_complex_hypothesis():
    queries = build_search_queries(
        "Chronic PM2.5 exposure combined with type 2 diabetes and hypertension "
        "increases cardiovascular disease through oxidative stress."
    )
    assert len(queries) >= 3
    assert any("pm2.5" in query and "cardiovascular" in query for query in queries)
    assert any("diabetes" in query for query in queries)
    assert any("fine particulate matter" in query.lower() for query in queries)


def test_scholarxiv_uses_federated_search_and_normalizes_documented_fields():
    response = _scholarxiv_response(papers=[{
        "id": "https://arxiv.org/abs/2401.01234",
        "extractedID": "2401.01234v1",
        "title": "A medical research paper",
        "summary": "The paper abstract.",
        "authors": ["A. Author", "B. Researcher"],
        "published": "2024-01-10T00:00:00Z",
        "pdfLink": "https://arxiv.org/pdf/2401.01234",
        "doi": "10.0000/example",
        "source": "arxiv",
    }])

    with patch("app.services.scholarxiv.requests.get", return_value=response) as get:
        papers, metadata = search_papers(
            "A long research hypothesis", TestConfig.__dict__, include_metadata=True
        )

    assert len(papers) == 1
    assert papers[0]["title"] == "A medical research paper"
    assert papers[0]["abstract"] == "The paper abstract."
    assert papers[0]["authors"] == "A. Author, B. Researcher"
    assert papers[0]["year"] == "2024"
    assert papers[0]["pdf_url"] == "https://arxiv.org/pdf/2401.01234"
    assert metadata["sources"] == ["arxiv", "pubmed", "europepmc"]

    assert get.call_count >= 1
    matching_call = next(
        call for call in get.call_args_list
        if call.kwargs["params"]["q"] == "A long research hypothesis"
    )
    args, kwargs = matching_call
    assert args[0] == "https://scholarxiv.com/api/v1/papers/search"
    assert kwargs["params"]["page"] == 0
    assert kwargs["params"]["limit"] == 5
    assert kwargs["headers"]["Authorization"] == "Bearer test-scholar-key"


def test_scholarxiv_deduplicates_by_doi():
    response = _scholarxiv_response(papers=[
        {"title": "Medical paper one", "summary": "Abstract", "doi": "10.1234/ABC"},
        {"title": "Different medical title for same DOI", "summary": "Abstract", "doi": "10.1234/abc"},
    ])
    with patch("app.services.scholarxiv.requests.get", return_value=response):
        papers = search_papers("research query", TestConfig.__dict__)
    assert len(papers) == 1


def test_scholarxiv_exposes_plan_note_when_external_sources_are_unavailable():
    response = _scholarxiv_response(
        papers=[], note="External indexes require a Go plan or above.",
        sources=["arxiv"],
    )
    with patch("app.services.scholarxiv.requests.get", return_value=response):
        papers, metadata = search_papers(
            "medical hypothesis", TestConfig.__dict__, include_metadata=True
        )
    assert papers == []
    assert "Go plan" in metadata["note"]


def test_scholarxiv_dns_error_is_classified():
    with patch(
        "app.services.scholarxiv.requests.get",
        side_effect=requests.exceptions.ConnectionError(
            "NameResolutionError: getaddrinfo failed"
        ),
    ):
        with pytest.raises(IntegrationError) as error:
            search_papers("research hypothesis", TestConfig.__dict__)
    assert error.value.code == "SCHOLARXIV_DNS_ERROR"


def test_categorize_paper_detects_direct_evidence_and_study_type():
    paper = {
        "title": "PM2.5 exposure and cardiovascular disease in a cohort study",
        "abstract": "Fine particulate matter exposure was associated with cardiovascular events.",
    }
    result = categorize_paper(
        paper, "Does PM2.5 exposure increase cardiovascular disease risk?"
    )
    assert result["relevance_level"] == "direct"
    assert "Direct exposure-outcome research" in result["research_categories"]
    assert result["study_type"] == "Observational or epidemiological study"


def test_categorize_paper_marks_prediction_without_pollution_as_weak():
    paper = {
        "title": "Cardiovascular Disease Risk Prediction via Social Media",
        "abstract": "We train a machine learning model to predict cardiovascular risk.",
    }
    result = categorize_paper(
        paper, "Does PM2.5 exposure increase cardiovascular disease risk?"
    )
    assert result["relevance_level"] == "weak"


def test_investigate_skips_gemini_when_no_papers_are_retrieved():
    metadata = {
        "query": "Does X affect Y?", "queries": ["Does X affect Y?"],
        "sources": ["arxiv"], "by_source": {}, "note": "",
        "pagination": {}, "raw_results": 0, "unique_results": 0,
    }
    with patch(
        "app.services.investigation.search_papers",
        return_value=([], metadata),
    ), patch("app.services.investigation.analyze_evidence") as analyze:
        report = investigate("Does X affect Y?", TestConfig.__dict__)
    analyze.assert_not_called()
    assert report["verdict"] == "Insufficient evidence"
    assert report["papers_retrieved"] == 0


def test_investigate_filters_weak_papers_before_gemini():
    papers = [{
        "title": "Cardiovascular Disease Risk Prediction via Social Media",
        "abstract": "A machine learning model predicts cardiovascular risk.",
        "authors": "A. Author", "year": 2024, "url": "https://example.org",
        "doi": "", "source": "arxiv",
    }]
    metadata = {
        "query": "Does PM2.5 exposure increase cardiovascular disease risk?",
        "queries": [], "sources": ["arxiv"], "by_source": {}, "note": "",
        "pagination": {}, "raw_results": 1, "unique_results": 1,
    }
    with patch(
        "app.services.investigation.search_papers",
        return_value=(papers, metadata),
    ), patch("app.services.investigation.analyze_evidence") as analyze:
        report = investigate(
            "Does PM2.5 exposure increase cardiovascular disease risk?",
            TestConfig.__dict__,
        )
    analyze.assert_not_called()
    assert report["papers_retrieved"] == 1
    assert report["papers_selected"] == 0
    assert report["screening"]["weak"] == 1


def test_investigate_includes_all_analyzed_papers_as_references():
    papers = [
        {
            "title": f"PM2.5 and cardiovascular cohort study {index}",
            "abstract": "PM2.5 exposure was associated with cardiovascular disease in a cohort.",
            "authors": "A. Author", "year": 2024,
            "url": f"https://example.org/{index}", "doi": "",
            "source": "pubmed",
        }
        for index in range(7)
    ]
    metadata = {
        "query": "Does PM2.5 exposure increase cardiovascular disease risk?",
        "queries": [], "sources": ["pubmed"], "by_source": {}, "note": "",
        "pagination": {}, "raw_results": 7, "unique_results": 7,
    }
    gemini_report = {
        "verdict": "Partially supported", "summary": "Some evidence.",
        "supporting_evidence": [], "opposing_evidence": [],
        "mixed_evidence": [], "limitations": [], "references": [],
        "paper_assessments": [],
    }
    with patch(
        "app.services.investigation.search_papers",
        return_value=(papers, metadata),
    ), patch(
        "app.services.investigation.analyze_evidence",
        return_value=gemini_report,
    ) as analyze, patch(
        "app.services.investigation.analyze_knowledge_graph",
        return_value={"nodes": [], "edges": [], "summary": {}},
    ):
        result = investigate(
            "Does PM2.5 exposure increase cardiovascular disease risk?",
            TestConfig.__dict__,
        )
    assert analyze.call_count == 1
    assert result["papers_analyzed"] == 7
    assert len(result["references"]) == 7
    assert len(result["paper_assessments"]) == 7
    assert "knowledge_graph" in result


def test_investigate_route_rejects_empty_idea():
    app = create_app(TestConfig)
    response = app.test_client().post("/api/investigate", json={"research_idea": " "})
    assert response.status_code == 400
    assert "error" in response.get_json()


def test_investigate_route_returns_report():
    app = create_app(TestConfig)
    report = {
        "verdict": "Supported", "summary": "Some support.",
        "supporting_evidence": [], "opposing_evidence": [],
        "mixed_evidence": [], "limitations": [], "references": [],
    }
    with patch("app.routes.investigate", return_value=report):
        response = app.test_client().post(
            "/api/investigate", json={"research_idea": "Among adults with type 2 diabetes, does regular physical activity improve glycemic control?"}
        )
    assert response.status_code == 200
    assert response.get_json()["verdict"] == "Supported"


def test_search_query_expansion_is_not_limited_to_medical_terms():
    from app.services.hypothesis import expand_search_queries, extract_keywords

    hypothesis = (
        "Machine learning algorithms improve crop disease detection "
        "using satellite imagery and soil moisture measurements."
    )
    keywords = extract_keywords(hypothesis)
    queries = expand_search_queries(hypothesis)

    assert keywords
    assert len(queries) >= 2
    assert any("crop" in query.lower() for query in queries)
    assert all(len(query) <= 500 for query in queries)


def test_research_domain_detection_supports_multiple_fields():
    from app.services.hypothesis import detect_research_domains

    domains = detect_research_domains(
        "Machine learning for crop disease detection under climate change"
    )

    assert "Technology and computer science" in domains
    assert "Agriculture and food systems" in domains
    assert "Environmental science" in domains


def test_paper_categorization_includes_detected_research_domain():
    paper = {
        "title": "Machine learning for crop disease detection",
        "abstract": "A computational algorithm classifies plant disease in crop images.",
    }
    result = categorize_paper(
        paper,
        "Machine learning algorithms improve crop disease detection.",
    )

    assert "research_domains" in result
    assert "Agriculture and food systems" in result["research_domains"]
    assert "Technology and computer science" in result["research_domains"]



def test_medical_pico_decomposition_extracts_sleep_hypothesis():
    from app.services.medical_search import decompose_pico, is_medical_hypothesis

    hypothesis = (
        "University students who sleep at least 7 hours perform better on "
        "memory tests than students who sleep fewer than 7 hours."
    )
    pico = decompose_pico(hypothesis)
    assert is_medical_hypothesis(hypothesis)
    assert pico["population"] == "university students"
    assert "7 hours" in pico["exposure_intervention"].lower()
    assert "memory tests" in pico["outcome"].lower()
    assert "students who sleep fewer than 7 hours" in pico["comparator"].lower()


def test_medical_query_generation_keeps_original_and_adds_focused_queries():
    from app.services.medical_search import decompose_pico, generate_medical_queries

    hypothesis = (
        "University students who sleep at least 7 hours perform better on "
        "memory tests than students who sleep fewer than 7 hours."
    )
    queries = generate_medical_queries(hypothesis, decompose_pico(hypothesis))
    assert queries[0] == hypothesis
    assert len(queries) > 1
    assert len(queries) <= 8


def test_medical_relevance_score_is_separate_and_transparent():
    from app.services.medical_search import decompose_pico, score_medical_relevance

    hypothesis = "Does sleep duration affect memory performance in university students?"
    pico = decompose_pico(hypothesis)
    paper = {
        "title": "Sleep duration and memory performance in university students: a cohort study",
        "abstract": "University students with longer sleep duration had better memory performance.",
        "year": "2024",
        "study_type": "cohort study",
    }
    result = score_medical_relevance(paper, pico)
    assert 0 <= result["score"] <= 100
    assert set(result["components"]) == {
        "population", "exposure", "outcome", "comparator", "study_design", "recency"
    }


def test_medical_filters_are_disabled_by_default():
    from app.services.medical_search import apply_medical_filters

    papers = [{"title": "Paper A", "abstract": "Abstract", "year": "2001"}]
    assert apply_medical_filters(papers, {}) == papers


def test_medical_filters_apply_explicit_study_design():
    from app.services.medical_search import apply_medical_filters

    papers = [
        {"title": "Randomized controlled trial of treatment", "abstract": "Clinical study"},
        {"title": "Cross-sectional survey", "abstract": "Population study"},
    ]
    result = apply_medical_filters(papers, {"MEDICAL_SEARCH_STUDY_DESIGNS": "randomized"})
    assert len(result) == 1
    assert "Randomized" in result[0]["title"]



@pytest.mark.parametrize("hypothesis", [
    "Does long-term smoking increase lung cancer risk in adults?",
    "Does physical activity reduce blood pressure in adults?",
    "Does sleep duration affect memory performance in university students?",
    "Is obesity associated with type 2 diabetes in adolescents?",
    "Does vaccination reduce influenza infection in older adults?",
    "Does breastfeeding reduce respiratory infections in infants?",
    "Is air pollution exposure associated with cardiovascular mortality?",
    "Does exercise improve depressive symptoms in adults?",
    "Does high sodium intake increase hypertension risk?",
    "Is prenatal nutrition associated with birth weight?",
])
def test_medical_query_generation_handles_diverse_hypotheses(hypothesis):
    from app.services.medical_search import decompose_pico, generate_medical_queries, is_medical_hypothesis

    assert is_medical_hypothesis(hypothesis)
    pico = decompose_pico(hypothesis)
    queries = generate_medical_queries(hypothesis, pico)
    assert queries
    assert queries[0] == hypothesis
    assert len(queries) <= 8


def test_investigation_pico_preserves_numbers_units_and_original_hypothesis():
    from app.services.medical_search import decompose_pico

    hypothesis = (
        "Four-week exposure to 5 mg of treatment reduces hippocampal "
        "BDNF expression and impairs memory consolidation in 100 adults."
    )
    pico = decompose_pico(hypothesis)
    assert pico["original_hypothesis"] == hypothesis
    assert "5 mg" in pico["measurements"]
    assert "100 adults" in pico["measurements"] or "4-week" in " ".join(pico["measurements"])


def test_provider_status_and_retrieve_routes_do_not_expose_keys():
    app = create_app(TestConfig)
    with app.test_client() as client:
        provider_response = client.get("/api/providers")
        health_response = client.get("/api/health")
    provider = provider_response.get_json()
    assert provider["status"]["provider"] == "gemini"
    assert "test-gemini-key" not in provider_response.text
    assert health_response.status_code == 200


def test_sqlite_storage_round_trip(tmp_path):
    from app.services.storage import load_investigation, save_investigation

    database = str(tmp_path / "scholarai.db")
    report = {"verdict": "Mixed evidence", "research_idea": "A test hypothesis"}
    assert save_investigation(database, "test-id", "A test hypothesis", report)
    assert load_investigation(database, "test-id") == report
