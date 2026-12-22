from app.services.errors import IntegrationError
from app.services.provider import provider_status
from app.services.gemini import analyze_evidence
from app.services.knowledge_graph import analyze_knowledge_graph, assemble_knowledge_graph
from app.services.research import categorize_paper
from app.services.medical_search import score_medical_relevance
from app.services.scholarxiv import search_papers
import time
import uuid
import logging

logger = logging.getLogger(__name__)

from app.services.storage import save_investigation


def _analysis_name(config):
    return {"claude": "Anthropic Claude", "hybrid": "Google Gemini + Anthropic Claude"}.get(
        config.get("AI_PROVIDER", "gemini"), "Google Gemini"
    )


def _paper_reference(paper, analyzed=True):
    return {
        "title": paper.get("title", ""),
        "authors": paper.get("authors", ""),
        "year": str(paper.get("year") or ""),
        "url": paper.get("url", ""),
        "doi": paper.get("doi", ""),
        "source": paper.get("source", ""),
        "journal": paper.get("journal", ""),
        "abstract": paper.get("abstract", ""),
        "research_categories": paper.get("research_categories", []),
        "study_type": paper.get("study_type", ""),
        "relevance_level": paper.get("relevance_level", ""),
        "relevance_score": paper.get("relevance_score", 0),
        "medical_relevance_score": paper.get("medical_relevance_score"),
        "medical_relevance_level": paper.get("medical_relevance_level", ""),
        "medical_relevance_components": paper.get("medical_relevance_components", {}),
        "search_screening": paper.get("search_screening", {}),
        "used_in_analysis": analyzed,
    }


def _screening_summary(papers):
    counts = {"direct": 0, "partial": 0, "weak": 0}
    for paper in papers:
        level = paper.get("relevance_level", "weak")
        counts[level] = counts.get(level, 0) + 1
    return counts


def _add_report_context(graph, retrieval, limitations):
    """Expose query concepts and search limitations without presenting them as evidence."""
    import hashlib
    nodes = graph.setdefault("nodes", [])
    edges = graph.setdefault("edges", [])
    root = graph.get("root_id")
    def add(kind, label, description, **extra):
        label = str(label or "").strip()
        if not label:
            return
        if any(n.get("type") == kind and n.get("label", "").casefold() == label.casefold() for n in nodes):
            return
        ident = "context_" + hashlib.sha1((kind + label.casefold()).encode()).hexdigest()[:16]
        nodes.append(dict(id=ident, type=kind, label=label[:500], description=description, **extra))
        if root:
            edges.append(dict(id="context_edge_" + ident, source=root, target=ident,
                              relation="query_context" if kind == "concept" else "report_limitation",
                              evidence=description, sources=[], confidence="unclear"))
    pico = retrieval.get("pico") or {}
    if not any(n.get("type") == "concept" for n in nodes):
        for field in ("population", "exposure_intervention", "comparator", "outcome"):
            value = pico.get(field)
            if isinstance(value, str) and value.strip():
                add("concept", value, "Search query component (" + field.replace("_", " ") +
                    "); not an independently verified scientific finding.", concept_type="context", sources=[])
    if not any(n.get("type") == "limitation" for n in nodes):
        for item in limitations or []:
            if isinstance(item, str) and item.strip():
                add("limitation", item, "Investigation-level limitation, not a paper-specific finding.", sources=[])
    summary = graph.setdefault("summary", {})
    summary.update(nodes=len(nodes), connections=len(edges),
                   concepts=sum(n.get("type") == "concept" for n in nodes),
                   claims=sum(n.get("type") == "claim" for n in nodes),
                   limitations=sum(n.get("type") == "limitation" for n in nodes))
    return graph


def _empty_report(idea, retrieval, papers, message, investigation_id=None, config=None):
    limitations = [message]
    if retrieval.get("note"):
        limitations.append(str(retrieval["note"]))
    return {
        "verdict": "Insufficient evidence",
        "summary": message,
        "supporting_evidence": [],
        "opposing_evidence": [],
        "mixed_evidence": [],
        "limitations": limitations,
        "references": [],
        "discovered_papers": [_paper_reference(paper, analyzed=False) for paper in papers],
        "paper_assessments": [
            _paper_reference(paper, analyzed=False) for paper in papers
        ],
        "research_idea": idea,
        "papers_retrieved": len(papers),
        "papers_selected": 0,
        "papers_analyzed": 0,
        "screening": _screening_summary(papers),
        "retrieval": retrieval,
        "providers": {"literature": "ScholarXIV", "analysis": _analysis_name(config or {})},
        "knowledge_graph": _add_report_context(assemble_knowledge_graph(idea, papers, {}), retrieval, limitations),
        "investigation_id": investigation_id,
    }


def investigate(idea, config):
    investigation_started = time.perf_counter()
    investigation_id = str(uuid.uuid4())
    papers, retrieval = search_papers(idea, config, include_metadata=True)

    if not papers:
        retrieval["investigation_duration_seconds"] = round(
            time.perf_counter() - investigation_started, 3
        )
        report = _empty_report(
            idea,
            retrieval,
            papers,
            "ScholarXIV returned no matching papers. This means the search did not retrieve evidence; it does not mean the hypothesis is false.",
            investigation_id, config,
        )
        save_investigation(config.get("DATABASE_PATH", ""), investigation_id, idea, report)
        return report

    pico = retrieval.get("pico") or {}
    for paper in papers:
        categorize_paper(paper, idea)
        if pico:
            weights = {
                "population": config.get("MEDICAL_SEARCH_WEIGHT_POPULATION", 0.20),
                "exposure": config.get("MEDICAL_SEARCH_WEIGHT_EXPOSURE", 0.25),
                "outcome": config.get("MEDICAL_SEARCH_WEIGHT_OUTCOME", 0.25),
                "study_design": config.get("MEDICAL_SEARCH_WEIGHT_STUDY_DESIGN", 0.15),
                "recency": config.get("MEDICAL_SEARCH_WEIGHT_RECENCY", 0.10),
                "comparator": config.get("MEDICAL_SEARCH_WEIGHT_COMPARATOR", 0.05),
            }
            medical_score = score_medical_relevance(paper, pico, weights=weights)
            paper["medical_relevance_score"] = medical_score["score"]
            paper["medical_relevance_components"] = medical_score["components"]
            paper["medical_relevance_level"] = (
                "strong" if medical_score["score"] >= 70
                else "partial" if medical_score["score"] >= 35
                else "weak"
            )

    analyzable = [
        paper for paper in papers
        if isinstance(paper.get("abstract"), str) and paper["abstract"].strip()
    ]
    try:
        medical_threshold = float(config.get("MEDICAL_SEARCH_RELEVANCE_THRESHOLD", 35))
    except (TypeError, ValueError):
        medical_threshold = 35.0
    if pico:
        from app.services.search_screening import screen
        selected = [
            paper for paper in analyzable
            if (paper.get("search_screening") or screen(paper, idea, pico)).get("eligible", False)
        ]
    else:
        selected = [
            paper for paper in analyzable
            if paper.get("relevance_level") in {"direct", "partial"}
        ]
    if pico:
        selected.sort(
            key=lambda paper: (
                paper.get("search_screening", {}).get("score", 0),
                paper.get("medical_relevance_score", 0),
                paper.get("relevance_score", 0),
            ),
            reverse=True,
        )
    else:
        selected.sort(
            key=lambda paper: (
                paper.get("relevance_level") == "direct",
                paper.get("relevance_score", 0),
            ),
            reverse=True,
        )

    if not selected:
        retrieval["investigation_duration_seconds"] = round(
            time.perf_counter() - investigation_started, 3
        )
        report = _empty_report(
            idea,
            retrieval,
            papers,
            "Papers were retrieved, but none had enough topical overlap with the hypothesis and a usable abstract to justify evidence analysis. The hypothesis remains unassessed.",
            investigation_id, config,
        )
        save_investigation(config.get("DATABASE_PATH", ""), investigation_id, idea, report)
        return report

    try:
        max_analysis = max(
            16, min(int(config.get("GEMINI_MAX_ANALYSIS_PAPERS", 16)), 40)
        )
    except (TypeError, ValueError):
        max_analysis = 16
    selected = selected[:max_analysis]

    mode = config.get("AI_PROVIDER", "gemini")
    if mode not in {"gemini", "claude", "hybrid"}:
        raise IntegrationError("AI_PROVIDER_INVALID", "Choose gemini, claude, or hybrid.", 503)
    if not provider_status(config)["configured"]:
        raise IntegrationError("AI_PROVIDER_NOT_CONFIGURED", "Configure the API keys for the selected AI provider.", 503)
    evidence_config = dict(config)
    graph_config = dict(config)
    if mode == "hybrid":
        evidence_config["AI_PROVIDER"] = "gemini"
        graph_config["AI_PROVIDER"] = "claude"
    report = analyze_evidence(idea, selected, evidence_config)
    report["papers_retrieved"] = len(papers)
    report["papers_selected"] = len(selected)
    report["papers_analyzed"] = len(selected)
    report["research_idea"] = idea
    report["retrieval"] = retrieval
    report["screening"] = _screening_summary(papers)

    # Build the graph from the same screened papers; graph failure must not
    # invalidate an otherwise successful evidence investigation.
    try:
        report["knowledge_graph"] = analyze_knowledge_graph(idea, selected, graph_config)
        report["knowledge_graph"].setdefault("status", "ready")
    except IntegrationError as exc:
        logger_message = f"Knowledge graph unavailable ({exc.code}): {exc.message}"
        report["knowledge_graph"] = assemble_knowledge_graph(idea, selected, {})
        report["knowledge_graph"]["status"] = "unavailable"
        report.setdefault("limitations", []).append(logger_message)
    except Exception:
        logger.exception("Unexpected knowledge graph failure")
        report["knowledge_graph"] = assemble_knowledge_graph(idea, selected, {})
        report["knowledge_graph"]["status"] = "unavailable"
        report.setdefault("limitations", []).append(
            "The knowledge graph could not be generated. Evidence analysis remains available."
        )

    # Keep evidence visible even when the separate graph extraction fails or
    # returns no claims. Reuse only findings already linked to retrieved papers.
    graph = report["knowledge_graph"]
    if not any(n.get("type") == "claim" for n in graph.get("nodes", [])):
        claims = []
        for field, stance in (("supporting_evidence", "supporting"),
                              ("opposing_evidence", "opposing"),
                              ("mixed_evidence", "mixed")):
            for item in report.get(field, []):
                if isinstance(item, dict) and item.get("title") and item.get("reason"):
                    claims.append({"claim": item["reason"], "evidence": item["reason"],
                                   "stance": stance, "confidence": "low",
                                   "paper_titles": [item["title"]]})
        if claims:
            fallback = assemble_knowledge_graph(idea, selected, {"claims": claims})
            existing = {n["id"] for n in graph.get("nodes", [])}
            for node in fallback["nodes"]:
                if node["id"] not in existing:
                    graph["nodes"].append(node)
                    existing.add(node["id"])
            existing_edges = {(e["source"], e["target"], e["relation"]) for e in graph.get("edges", [])}
            for edge in fallback["edges"]:
                key = (edge["source"], edge["target"], edge["relation"])
                if key not in existing_edges:
                    edge = dict(edge, id="fallback_" + str(len(graph["edges"]) + 1))
                    graph["edges"].append(edge)
                    existing_edges.add(key)
            summary = graph.setdefault("summary", {})
            summary["nodes"] = len(graph["nodes"])
            summary["connections"] = len(graph["edges"])
            summary["claims"] = sum(n.get("type") == "claim" for n in graph["nodes"])
            graph["notice"] = graph.get("notice", "") + " Claims include evidence-analysis summaries; verify against the original abstracts."

    # Every paper sent to the AI provider is listed, even if Gemini only cites a subset
    # in its supporting/opposing/mixed evidence sections.
    assessment_map = {
        " ".join(str(item.get("title") or "").casefold().split()): item
        for item in report.get("paper_assessments", [])
        if isinstance(item, dict)
    }
    assessments = []
    for paper in selected:
        item = _paper_reference(paper, analyzed=True)
        ai_assessment = assessment_map.get(
            " ".join(paper.get("title", "").casefold().split()), {}
        )
        item["quality_notes"] = ai_assessment.get(
            "quality_notes",
            "Study quality cannot be fully assessed from the available metadata and abstract alone.",
        )
        item["study_design"] = ai_assessment.get(
            "study_design", "Not clearly reported in the available abstract."
        )
        assessments.append(item)
    report["paper_assessments"] = assessments
    report["references"] = [_paper_reference(paper) for paper in selected]
    selected_ids = {id(paper) for paper in selected}
    report["discovered_papers"] = [_paper_reference(paper, analyzed=id(paper) in selected_ids) for paper in papers]

    excluded = len(papers) - len(selected)
    if excluded:
        report.setdefault("limitations", []).append(
            f"{excluded} retrieved paper(s) were not included in AI analysis because they were weakly relevant, lacked an abstract, or exceeded the analysis limit."
        )
    if retrieval.get("note"):
        report.setdefault("limitations", []).append(str(retrieval["note"]))
    report["providers"] = {
        "literature": "ScholarXIV",
        "analysis": _analysis_name(config),
    }
    _add_report_context(report["knowledge_graph"], retrieval, report.get("limitations", []))
    retrieval["investigation_duration_seconds"] = round(
        time.perf_counter() - investigation_started, 3
    )
    report["investigation_id"] = investigation_id
    report.setdefault("provider_status", {
        "literature": "ScholarXIV",
        "analysis": _analysis_name(config),
    })
    save_investigation(
        config.get("DATABASE_PATH", ""),
        investigation_id,
        idea,
        report,
    )
    return report
