import logging
import math
import socket
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from app.services.hypothesis import (
    detect_research_domains,
    expand_search_queries,
    extract_concept_groups,
    extract_keywords,
)

from app.services.errors import IntegrationError
from app.services.medical_search import apply_medical_filters, is_medical_paper, decompose_pico, generate_medical_queries, is_medical_hypothesis
from app.services.research_sources import search_all_sources


logger = logging.getLogger(__name__)

_SEARCH_CACHE = {}
_SEARCH_CACHE_TTL_SECONDS = 300


SEARCH_CONCEPTS = {
    "exposure": (
        "pm2.5", "pm 2.5", "fine particulate matter", "particulate matter",
        "air pollution",
    ),
    "outcome": (
        "cardiovascular disease", "cardiovascular", "heart disease",
        "coronary heart", "stroke", "mortality",
    ),
    "risk_factor": (
        "type 2 diabetes", "diabetes", "hypertension", "high blood pressure",
    ),
    "mechanism": (
        "systemic inflammation", "inflammation", "oxidative stress",
        "endothelial dysfunction",
    ),
}


def _network_error(exc, service):
    detail = str(exc).lower()
    if isinstance(exc, requests.exceptions.Timeout):
        return IntegrationError(
            f"{service.upper()}_TIMEOUT",
            f"{service} did not respond in time. Please try again.",
            504,
        )
    if isinstance(exc, requests.exceptions.ConnectionError):
        dns_terms = (
            "name or service not known", "getaddrinfo failed",
            "nameresolutionerror", "temporary failure in name resolution",
        )
        if any(term in detail for term in dns_terms) or isinstance(
            exc.__cause__, socket.gaierror
        ):
            return IntegrationError(
                f"{service.upper()}_DNS_ERROR",
                f"Could not resolve the {service} server address. Check the server's DNS/network access.",
                502,
            )
        return IntegrationError(
            f"{service.upper()}_CONNECTION_ERROR",
            f"Could not connect to {service}. Check network access and try again.",
            502,
        )
    return IntegrationError(
        f"{service.upper()}_REQUEST_ERROR",
        f"Could not complete the request to {service}.",
        502,
    )


def _normalize_authors(value):
    if isinstance(value, list):
        names = []
        for author in value[:20]:
            if isinstance(author, dict):
                name = author.get("name") or author.get("fullName")
                if name:
                    names.append(str(name))
            elif author:
                names.append(str(author))
        return ", ".join(names)
    if isinstance(value, str):
        return value.strip()
    return ""


def _normalize_paper(paper):
    if not isinstance(paper, dict):
        return None

    title = paper.get("title") or paper.get("name")
    if not isinstance(title, str) or not title.strip():
        logger.warning("Skipping ScholarXIV result without a title")
        return None

    published = paper.get("published") or paper.get("publicationDate") or ""
    year = paper.get("year") or ""
    if not year and isinstance(published, str) and len(published) >= 4:
        year = published[:4]

    sources = paper.get("sources") or paper.get("source") or []
    if isinstance(sources, str):
        sources = [sources]
    if not isinstance(sources, list):
        sources = []

    return {
        "paper_id": paper.get("extractedID") or paper.get("externalID") or paper.get("id") or "",
        "title": title.strip(),
        "abstract": paper.get("summary") or paper.get("abstract") or paper.get("description") or "",
        "authors": _normalize_authors(paper.get("authors")),
        "year": year,
        "published": published,
        "url": paper.get("url") or paper.get("absLink") or paper.get("id") or "",
        "pdf_url": paper.get("pdfLink") or paper.get("pdfUrl") or "",
        "doi": paper.get("doi") or "",
        "source": paper.get("source") or (sources[0] if sources else "ScholarXIV"),
        "sources": sources,
        "journal": paper.get("journal") or paper.get("journalTitle") or "",
        "category": paper.get("category") or paper.get("primaryCategory") or "",
        "study_type": paper.get("workType") or paper.get("publicationType") or "",
        "citation_count": paper.get("citationCount"),
    }


def _deduplicate_papers(papers):
    """Deduplicate across sources using DOI or title; enrich missing metadata."""
    import re
    unique, index = [], {}
    for paper in papers:
        doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", str(paper.get("doi") or "").strip().lower())
        title = " ".join(str(paper.get("title") or "").casefold().split())
        pid = str(paper.get("paper_id") or "").strip().lower()
        keys = ([("doi", doi)] if doi else []) + ([("title", title)] if title else [])
        if pid:
            keys.append(("id:" + str(paper.get("source") or "").lower(), pid))
        existing = next((index[k] for k in keys if k in index), None)
        if existing is None:
            existing = len(unique)
            unique.append(dict(paper))
        else:
            target = unique[existing]
            for field, value in paper.items():
                if value and not target.get(field):
                    target[field] = value
            if len(str(paper.get("abstract") or "")) > len(str(target.get("abstract") or "")):
                target["abstract"] = paper["abstract"]
        for key in keys:
            index[key] = existing
    return unique


def build_search_queries(idea, config=None):
    """Build focused medical PICO queries or retain general research expansion."""
    domains = detect_research_domains(idea)
    if is_medical_hypothesis(idea):
        pico = decompose_pico(idea)
        try:
            max_queries = max(1, min(int((config or {}).get("MEDICAL_SEARCH_MAX_QUERIES", 8)), 12))
        except (TypeError, ValueError):
            max_queries = 8
        focused = generate_medical_queries(idea, pico, max_queries=max_queries)
        # Retain the established general expansion (including curated scientific
        # synonyms) so the medical upgrade does not reduce existing search coverage.
        combined = focused + expand_search_queries(idea, max_queries=6)
        unique = []
        seen = set()
        for query in combined:
            key = " ".join(query.casefold().split())
            if key and key not in seen:
                seen.add(key)
                unique.append(query)
            if len(unique) >= max_queries:
                break
        return unique
    return expand_search_queries(idea, max_queries=6)


def _request_search_page(url, headers, query, page, limit, timeout):
    params = {"q": query, "page": page, "limit": limit}
    for attempt in range(3):
        try:
            response = requests.get(
                url, headers=headers, params=params, timeout=timeout
            )
        except requests.exceptions.RequestException as exc:
            if attempt < 2:
                time.sleep(0.25 * (2 ** attempt))
                continue
            logger.exception("ScholarXIV network request failed")
            raise _network_error(exc, "ScholarXIV") from exc

        if response.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            retry_after = response.headers.get("Retry-After")
            try:
                delay = float(retry_after) if retry_after else 0.25 * (2 ** attempt)
            except (TypeError, ValueError):
                delay = 0.25 * (2 ** attempt)
            time.sleep(delay)
            continue
        break

    if not response.ok:
        logger.error(
            "ScholarXIV API error: HTTP %s | response: %s",
            response.status_code, response.text[:1000],
        )
    if response.status_code in (401, 403):
        raise IntegrationError(
            "SCHOLARXIV_AUTH_ERROR",
            "ScholarXIV rejected the API key. Check that SCHOLARXIV_API_KEY is valid and active.",
            502,
        )
    if response.status_code == 429:
        raise IntegrationError(
            "SCHOLARXIV_RATE_LIMIT",
            "ScholarXIV rate limit reached. Wait briefly before trying again.",
            429,
        )
    if response.status_code >= 500:
        raise IntegrationError(
            "SCHOLARXIV_UNAVAILABLE",
            "ScholarXIV is temporarily unavailable. Please try again later.",
            502,
        )
    if not response.ok:
        raise IntegrationError(
            "SCHOLARXIV_REQUEST_FAILED",
            f"ScholarXIV returned HTTP {response.status_code}. Check the API endpoint and request parameters.",
            502,
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise IntegrationError(
            "SCHOLARXIV_INVALID_RESPONSE",
            "ScholarXIV returned a response that was not valid JSON.",
            502,
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise IntegrationError(
            "SCHOLARXIV_INVALID_RESPONSE",
            "ScholarXIV returned an unexpected response structure.",
            502,
        )
    return payload


def search_papers(idea, config, include_metadata=False):
    """Search several focused ScholarXIV queries and follow available pages."""
    api_key = config.get("SCHOLARXIV_API_KEY")
    if not api_key:
        raise IntegrationError(
            "SCHOLARXIV_NOT_CONFIGURED",
            "ScholarXIV is not configured. Add SCHOLARXIV_API_KEY to your server environment.",
            503,
        )

    started_at = time.perf_counter()
    pico = decompose_pico(idea) if is_medical_hypothesis(idea) else {}
    queries = build_search_queries(idea, config)
    if not queries:
        raise IntegrationError(
            "SCHOLARXIV_EMPTY_QUERY",
            "Enter a research question or hypothesis before searching.",
            400,
        )

    base_url = config.get("SCHOLARXIV_BASE_URL", "https://scholarxiv.com").rstrip("/")
    url = f"{base_url}/api/v1/papers/search"
    try:
        max_results = max(70, min(int(config.get("SCHOLARXIV_MAX_RESULTS", 250)), 500))
        max_pages = max(1, min(int(config.get("SCHOLARXIV_MAX_PAGES", 2)), 5))
        timeout = float(config.get("SCHOLARXIV_TIMEOUT", 25))
    except (TypeError, ValueError):
        max_results, max_pages, timeout = 250, 2, 25.0

    per_query_limit = min(
        50,
        max(5, int(config.get(
            "SCHOLARXIV_QUERY_RESULTS",
            math.ceil(max_results / len(queries)),
        ))),
    )
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
    }

    raw_items = []
    query_pages = []
    notes = []
    sources_seen = []
    by_source = {}

    # Run independent first-page searches concurrently with a conservative bound.
    try:
        max_workers = max(1, min(int(config.get("SCHOLARXIV_SEARCH_MAX_WORKERS", 2)), 4))
    except (TypeError, ValueError):
        max_workers = 2
    first_pages = []
    query_errors = []
    with ThreadPoolExecutor(max_workers=min(max_workers, len(queries))) as executor:
        futures = [
            (query, executor.submit(_request_search_page, url, headers, query, 0, per_query_limit, timeout))
            for query in queries
        ]
        for query, future in futures:
            try:
                first_pages.append((query, future.result()))
            except IntegrationError as exc:
                query_errors.append({"query": query, "code": exc.code, "message": exc.message})
                logger.warning("ScholarXIV query failed (%s): %s", exc.code, query)

    if not first_pages:
        raise IntegrationError(
            query_errors[0]["code"] if query_errors else "SCHOLARXIV_SEARCH_FAILED",
            query_errors[0]["message"] if query_errors else "All ScholarXIV searches failed.",
            429 if query_errors and query_errors[0]["code"] == "SCHOLARXIV_RATE_LIMIT" else 502,
        )
    if query_errors:
        notes.append(f"{len(query_errors)} of {len(queries)} search queries failed; results may be incomplete.")
    page_queue = [(query, payload, 0) for query, payload in first_pages]

    for page_number in range(max_pages):
        current = page_queue if page_number == 0 else []
        if page_number > 0:
            for query, previous_payload in first_pages:
                previous_pagination = previous_payload.get("pagination") or {}
                if previous_pagination.get("hasMore") or previous_pagination.get("has_more"):
                    try:
                        payload = _request_search_page(
                            url, headers, query, page_number, per_query_limit, timeout
                        )
                        current.append((query, payload, page_number))
                    except IntegrationError as exc:
                        query_errors.append({
                            "query": query, "page": page_number,
                            "code": exc.code, "message": exc.message,
                        })
                        logger.warning(
                            "ScholarXIV pagination failed (%s, page %s): %s",
                            exc.code, page_number, query,
                        )
        if not current:
            break

        for query, payload, page in current:
            raw_items.extend(payload.get("data", []))
            pagination = payload.get("pagination") or {}
            query_pages.append({
                "query": query,
                "page": page,
                "returned": len(payload.get("data", [])),
                "has_more": bool(
                    pagination.get("hasMore") or pagination.get("has_more")
                ),
            })
            note = payload.get("note")
            if note and str(note) not in notes:
                notes.append(str(note))

            source_values = payload.get("sources") or []
            if isinstance(source_values, str):
                source_values = [source_values]
            for source in source_values:
                if source not in sources_seen:
                    sources_seen.append(source)

            source_counts = payload.get("bySource") or {}
            if isinstance(source_counts, dict):
                for source, details in source_counts.items():
                    by_source[source] = details

        if len(_deduplicate_papers([
            item for item in (_normalize_paper(raw) for raw in raw_items)
            if item is not None
        ])) >= max_results:
            break
        first_pages = [
            (query, payload) for query, payload, page in current
            if page == 0
        ] or first_pages

    if query_errors:
        error_note = f"{len(query_errors)} ScholarXIV query/page request(s) failed; results may be incomplete."
        if error_note not in notes:
            notes.append(error_note)

    normalized = [
        paper for paper in (_normalize_paper(item) for item in raw_items)
        if paper is not None
    ]
    deduplicated = _deduplicate_papers(normalized)
    direct_source_errors = []
    if config.get("DIRECT_SCIENTIFIC_SOURCES"):
        # Bound source calls; each adapter has its own query syntax.
        for direct_query in queries[:3]:
            try:
                direct_papers, errors = search_all_sources(
                    direct_query.replace(" AND ", " "), config,
                    limit=max(10, min(per_query_limit, 30))
                )
                direct_source_errors.extend(errors)
                deduplicated = _deduplicate_papers(deduplicated + direct_papers)
                for paper in direct_papers:
                    if paper.get("source") not in sources_seen:
                        sources_seen.append(paper["source"])
            except Exception as exc:
                logger.warning("Direct scientific source search failed: %s", type(exc).__name__)
                direct_source_errors.append({"source": "Direct sources", "error": type(exc).__name__})
    before_filters = len(deduplicated)
    if pico:
        deduplicated = apply_medical_filters(deduplicated, config)
    # Rank the entire candidate pool before applying the result cap.
    # Medical-only mode excludes unrelated non-medical records.
    medical_excluded = 0
    if deduplicated:
        medical_candidates = [p for p in deduplicated if is_medical_paper(p)]
        medical_excluded = len(deduplicated) - len(medical_candidates)
        from app.services.medical_search import score_medical_relevance
        from app.services.search_screening import screen
        if pico:
            for paper in medical_candidates:
                paper["search_screening"] = screen(paper, idea, pico)
        deduplicated = sorted(medical_candidates, key=lambda p: (
            bool(p.get("search_screening", {}).get("eligible")),
            p.get("search_screening", {}).get("score", 0),
            score_medical_relevance(p, pico)["score"] if pico else 0,
            bool(p.get("abstract"))
        ), reverse=True)
    papers = deduplicated[:max_results]

    logger.info(
        "ScholarXIV search complete: queries=%s raw=%s unique=%s",
        len(queries), len(raw_items), len(papers),
    )
    metadata = {
        "query": queries[0],
        "queries": queries,
        "pico": pico,
        "query_errors": query_errors,
        "direct_source_errors": direct_source_errors,
        "filters": {
            "date_years": config.get("MEDICAL_SEARCH_DATE_YEARS", 0) if pico else 0,
            "study_designs": config.get("MEDICAL_SEARCH_STUDY_DESIGNS", "") if pico else "",
            "publication_types": config.get("MEDICAL_SEARCH_PUBLICATION_TYPES", "") if pico else "",
            "population": config.get("MEDICAL_SEARCH_POPULATION", "") if pico else "",
            "medical_field": config.get("MEDICAL_SEARCH_FIELD", "") if pico else "",
            "locally_filtered": bool(pico and before_filters != len(deduplicated)),
        },
        "search_duration_seconds": round(time.perf_counter() - started_at, 3),
        "extracted_keywords": extract_keywords(idea, limit=12),
        "concept_groups": extract_concept_groups(idea),
        "research_domains": detect_research_domains(idea),
        "query_pages": query_pages,
        "sources": sources_seen,
        "by_source": by_source,
        "note": " ".join(notes),
        "pagination": {
            "pages_fetched": len(query_pages),
            "max_pages_per_query": max_pages,
            "result_limit": max_results,
            "per_query_limit": per_query_limit,
        },
        "medical_only": True,
        "candidate_count": before_filters,
        "screening_eligible": sum(bool(p.get("search_screening", {}).get("eligible")) for p in papers),
        "screening_rejected": sum(not p.get("search_screening", {}).get("eligible", False) for p in papers) if pico else 0,
        "medical_excluded": medical_excluded,
        "raw_results": len(raw_items),
        "unique_results": len(_deduplicate_papers(normalized)),
    }
    return (papers, metadata) if include_metadata else papers
