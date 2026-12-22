"""Direct integrations for public scientific literature APIs.

These integrations are optional: configure DIRECT_SCIENTIFIC_SOURCES=true to
merge their results with ScholarXIV.  Failures are isolated and returned as
source diagnostics rather than aborting the investigation.
"""
import logging
import time
import xml.etree.ElementTree as ET

import requests

logger = logging.getLogger(__name__)


def _get_json(url, params, timeout, headers=None, attempts=2):
    last_error = None
    for attempt in range(attempts):
        try:
            response = requests.get(
                url, params=params, headers=headers or {}, timeout=timeout
            )
            if response.status_code == 429:
                time.sleep(0.25 * (2 ** attempt))
                last_error = f"{url}: HTTP 429"
                continue
            if not response.ok:
                last_error = f"{url}: HTTP {response.status_code}"
                continue
            return response.json()
        except requests.exceptions.RequestException as exc:
            last_error = f"{url}: {type(exc).__name__}"
            if attempt + 1 < attempts:
                time.sleep(0.25 * (2 ** attempt))
    return {"_source_error": last_error or f"{url}: unavailable"}


def search_europepmc(query, limit=20, timeout=15):
    payload = _get_json(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        {"query": query, "format": "json", "pageSize": min(limit, 100)},
        timeout,
    )
    if "_source_error" in payload:
        return [], payload["_source_error"]
    papers = []
    for item in payload.get("resultList", {}).get("result", []) or []:
        papers.append({
            "paper_id": item.get("id") or item.get("pmcid") or "",
            "title": item.get("title") or "",
            "abstract": item.get("abstractText") or "",
            "authors": item.get("authorString") or "",
            "year": item.get("pubYear") or "",
            "published": item.get("firstPublicationDate") or "",
            "url": f"https://europepmc.org/article/{item.get('source', '')}/{item.get('id', '')}" if item.get("id") else "",
            "doi": item.get("doi") or "",
            "source": "Europe PMC",
            "journal": item.get("journalTitle") or "",
        })
    return papers, ""


def search_crossref(query, limit=20, timeout=15):
    payload = _get_json(
        "https://api.crossref.org/works",
        {"query": query, "rows": min(limit, 100), "select": "DOI,title,author,published,abstract,URL,type"},
        timeout,
        headers={"User-Agent": "ScholarAI/1.0 (mailto:research@example.com)"},
    )
    if "_source_error" in payload:
        return [], payload["_source_error"]
    papers = []
    for item in payload.get("message", {}).get("items", []) or []:
        title = item.get("title") or []
        if not title:
            continue
        published = item.get("published", {}).get("date-parts", [[]])[0]
        year = str(published[0]) if published else ""
        authors = ", ".join(
            " ".join(part for part in (author.get("given"), author.get("family")) if part)
            for author in item.get("author", []) or []
        )
        papers.append({
            "paper_id": item.get("DOI") or "",
            "title": title[0],
            "abstract": item.get("abstract") or "",
            "authors": authors,
            "year": year,
            "published": str(year),
            "url": item.get("URL") or (f"https://doi.org/{item['DOI']}" if item.get("DOI") else ""),
            "doi": item.get("DOI") or "",
            "source": "Crossref",
            "study_type": item.get("type") or "",
        })
    return papers, ""


def _openalex_abstract(index):
    """Reconstruct the abstract from OpenAlex's positional inverted index."""
    if not isinstance(index, dict):
        return ""
    words = {}
    for word, positions in index.items():
        if not isinstance(word, str) or not isinstance(positions, list):
            continue
        for position in positions:
            if isinstance(position, int) and 0 <= position < 20000:
                words[position] = word
    return " ".join(words[position] for position in sorted(words))


def search_openalex(query, limit=20, timeout=15):
    payload = _get_json(
        "https://api.openalex.org/works",
        {"search": query, "per-page": min(limit, 100)},
        timeout,
        headers={"User-Agent": "ScholarAI/1.0"},
    )
    if "_source_error" in payload:
        return [], payload["_source_error"]
    papers = []
    for item in payload.get("results", []) or []:
        title = item.get("title") or item.get("display_name")
        if not title:
            continue
        authors = ", ".join(
            entry.get("author", {}).get("display_name", "")
            for entry in item.get("authorships", []) or []
            if entry.get("author", {}).get("display_name")
        )
        papers.append({
            "paper_id": item.get("id") or item.get("doi") or "",
            "title": title,
            "abstract": _openalex_abstract(item.get("abstract_inverted_index")),
            "authors": authors,
            "year": item.get("publication_year") or "",
            "published": str(item.get("publication_year") or ""),
            "url": item.get("doi") or item.get("id") or "",
            "doi": (item.get("doi") or "").replace("https://doi.org/", ""),
            "source": "OpenAlex",
            "citation_count": item.get("cited_by_count"),
        })
    return papers, ""


def search_pubmed(query, limit=20, timeout=15):
    esearch = _get_json(
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        {"db": "pubmed", "term": query, "retmax": min(limit, 100), "retmode": "json"},
        timeout,
    )
    if "_source_error" in esearch:
        return [], esearch["_source_error"]
    ids = esearch.get("esearchresult", {}).get("idlist", []) or []
    if not ids:
        return [], ""
    try:
        response = requests.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
            params={"db": "pubmed", "id": ",".join(ids), "retmode": "xml"},
            timeout=timeout,
        )
        if not response.ok:
            return [], f"PubMed efetch: HTTP {response.status_code}"
        root = ET.fromstring(response.text)
    except (requests.exceptions.RequestException, ET.ParseError) as exc:
        return [], f"PubMed efetch: {type(exc).__name__}"

    papers = []
    for article in root.findall(".//PubmedArticle"):
        medline = article.find("./MedlineCitation")
        article_data = medline.find("./Article") if medline is not None else None
        if article_data is None:
            continue
        title_node = article_data.find("./ArticleTitle")
        abstract_nodes = article_data.findall(".//AbstractText")
        abstract = " ".join("".join(node.itertext()).strip() for node in abstract_nodes if "".join(node.itertext()).strip())
        pmid = medline.findtext("./PMID") or ""
        year = article_data.findtext("./Journal/JournalIssue/PubDate/Year") or ""
        journal = article_data.findtext("./Journal/Title") or ""
        authors = []
        for author in article_data.findall(".//Author"):
            name = " ".join(filter(None, (
                author.findtext("./ForeName"), author.findtext("./LastName")
            )))
            if name:
                authors.append(name)
        doi = ""
        for identifier in article.findall(".//ArticleId"):
            if identifier.attrib.get("IdType") == "doi":
                doi = identifier.text or ""
                break
        papers.append({
            "paper_id": pmid,
            "title": "".join(title_node.itertext()).strip() if title_node is not None else "",
            "abstract": abstract,
            "authors": ", ".join(authors),
            "year": year,
            "published": year,
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
            "doi": doi,
            "source": "PubMed",
            "journal": journal,
        })
    return [paper for paper in papers if paper["title"]], ""


def search_semantic_scholar(query, limit=20, timeout=15, api_key=""):
    headers = {"Accept": "application/json"}
    if api_key:
        headers["x-api-key"] = api_key
    payload = _get_json(
        "https://api.semanticscholar.org/graph/v1/paper/search",
        {"query": query, "limit": min(limit, 100), "fields": "title,abstract,authors,year,url,externalIds,venue,citationCount"},
        timeout,
        headers=headers,
    )
    if "_source_error" in payload:
        return [], payload["_source_error"]
    papers = []
    for item in payload.get("data", []) or []:
        title = item.get("title")
        if not title:
            continue
        external = item.get("externalIds") or {}
        papers.append({
            "paper_id": item.get("paperId") or external.get("DOI") or "",
            "title": title,
            "abstract": item.get("abstract") or "",
            "authors": ", ".join(author.get("name", "") for author in item.get("authors", []) or []),
            "year": item.get("year") or "",
            "published": str(item.get("year") or ""),
            "url": item.get("url") or (f"https://doi.org/{external['DOI']}" if external.get("DOI") else ""),
            "doi": external.get("DOI") or "",
            "source": "Semantic Scholar",
            "journal": item.get("venue") or "",
            "citation_count": item.get("citationCount"),
        })
    return papers, ""


def search_all_sources(query, config, limit=20):
    """Run direct public sources in-process; each result is independently de-identified."""
    searches = (
        ("PubMed", search_pubmed, float(config.get("PUBMED_TIMEOUT", 15))),
        ("Europe PMC", search_europepmc, float(config.get("EUROPEPMC_TIMEOUT", 15))),
        ("Crossref", search_crossref, float(config.get("CROSSREF_TIMEOUT", 15))),
        ("OpenAlex", search_openalex, float(config.get("OPENALEX_TIMEOUT", 15))),
    )
    semantic_key = str(config.get("SEMANTIC_SCHOLAR_API_KEY", "") or "").strip()
    if semantic_key:
        searches = searches + (("Semantic Scholar", search_semantic_scholar, float(config.get("SEMANTIC_SCHOLAR_TIMEOUT", 15))),)
    papers, errors = [], []
    for name, search, timeout in searches:
        try:
            if name == "Semantic Scholar":
                found, error = search(
                    query,
                    limit=limit,
                    timeout=timeout,
                    api_key=semantic_key,
                )
            else:
                found, error = search(query, limit=limit, timeout=timeout)
            papers.extend(found)
            if error:
                errors.append({"source": name, "error": error})
        except Exception as exc:
            logger.warning("Direct source %s failed: %s", name, type(exc).__name__)
            errors.append({"source": name, "error": type(exc).__name__})
    return papers, errors
