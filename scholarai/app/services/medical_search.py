"""Medical hypothesis decomposition, query generation, and relevance ranking.

This module is deliberately deterministic: it does not invent clinical details or
claim that heuristic relevance scores are measures of evidence quality.
"""
import re
from datetime import datetime, timezone

from app.services.hypothesis import detect_research_domains


PICO_SYNONYMS = {
    "pm2.5": ("fine particulate matter", "particulate matter", "ambient particulate matter"),
    "sleep duration": ("sleep hours", "sleep time", "sleep deprivation", "sleep restriction"),
    "memory": ("working memory", "short-term memory", "memory performance", "cognitive function"),
    "attention": ("sustained attention", "attentional performance", "concentration"),
    "physical activity": ("exercise", "physical exercise", "physical fitness"),
    "blood pressure": ("hypertension", "systolic blood pressure", "diastolic blood pressure"),
    "type 2 diabetes": ("T2D", "type II diabetes", "diabetes mellitus"),
    "obesity": ("body mass index", "BMI", "adiposity"),
    "depression": ("depressive symptoms", "major depressive disorder"),
    "anxiety": ("anxiety symptoms", "anxiety disorder"),
    "mortality": ("death", "all-cause mortality", "survival"),
}

POPULATION_TERMS = (
    "university students", "college students", "students", "children",
    "adolescents", "adults", "older adults", "elderly", "pregnant women",
    "patients", "men", "women", "infants", "newborns",
)
STUDY_DESIGN_TERMS = {
    "randomized controlled trial": ("randomized controlled trial", "randomised controlled trial", "RCT"),
    "cohort": ("cohort study", "prospective cohort", "retrospective cohort"),
    "case-control": ("case-control", "case control"),
    "cross-sectional": ("cross-sectional", "cross sectional"),
    "systematic review": ("systematic review",),
    "meta-analysis": ("meta-analysis", "meta analysis"),
}


def _clean(value):
    return " ".join(str(value or "").split()).strip(" .,:;-")


def _find_first(text, terms):
    lowered = text.casefold()
    matches = [(lowered.find(term.casefold()), term) for term in terms if lowered.find(term.casefold()) >= 0]
    return min(matches)[1] if matches else ""


def is_medical_hypothesis(hypothesis):
    text = str(hypothesis or "").casefold()
    return "Medicine and health" in detect_research_domains(text) or any(
        term in text for term in (
            "sleep", "memory", "attention", "cognitive", "blood pressure",
            "diabetes", "hypertension", "cancer", "patient", "clinical", "disease", "health",
            "infection", "mortality", "symptom", "treatment", "therapy",
            "exercise", "nutrition", "pregnancy", "heart", "lung",
        )
    )


def decompose_pico(hypothesis):
    """Extract conservative, rule-based PICO fields from a medical hypothesis."""
    original = " ".join(str(hypothesis or "").split())
    text = original.casefold()
    population = _find_first(text, POPULATION_TERMS)

    # Exposure/intervention is inferred from common relational constructions.
    exposure = ""
    patterns = (
        r"\b(?:sleep(?:ing)?|sleep duration)\b\s+(?:at least|less than|for|of)?\s*(\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*(?:hours?|minutes?|days?|nights?|mg|%)?)",
        r"\b(pm\s*2\.?5|fine particulate matter|particulate matter|air pollution)\b",
        r"\b(?:chronic|acute|long-term|short-term)?\s*([^,;.]+?\b(?:exposure|intake|consumption|activity|smoking|vaccination|breastfeeding|nutrition))",
        r"\b(?:does|do|did|is|are)\s+(.+?)\s+(?:improve|improves|improved|increase|increases|increased|decrease|decreases|reduce|reduces|affect|affects)\b",
        r"(?:exposure to|exposed to|use of|using|consumption of|intake of)\s+([^,.;]+)",
        r"(?:sleeping|sleep)\s+(?:for|of|at least|less than)\s+(.+?)(?:\s+(?:perform|improve|increase|decrease|compared|than|while|who)\b|[,. ;]|$)",
        r"(?:higher|increased|greater|lower|reduced)\s+([^,.;]+?)\s+(?:is|are|was|were|may|can)",
    )
    for pattern in patterns:
        match = re.search(pattern, original, re.IGNORECASE)
        if match:
            exposure = _clean(match.group(1))
            break

    outcome = ""
    outcome_patterns = (
        r"\b(?:increases?|decreases?|reduces?|improves?|affects?|is associated with)\s+(.+?)\s+(?:through|via|mediated by)\b",
        r"\bperform(?:s|ed)?\s+(?:better|worse|higher|lower)\s+(?:on|in)\s+(.+?)\s+(?:than|compared)\b",
        r"(?:improve|improves|improved|increase|increases|decrease|decreases|reduce|reduces|affect|affects|associated with)\s+([^,.;]+)",
        r"(?:perform|performs|performed)\s+(?:better|worse|higher|lower)\s+(?:on|in)\s+(.+?)(?:\s+(?:than|compared)\b|[,. ;]|$)",
        r"(?:risk of|incidence of|prevalence of)\s+([^,.;]+)",
    )
    for pattern in outcome_patterns:
        match = re.search(pattern, original, re.IGNORECASE)
        if match:
            outcome = _clean(match.group(1))
            break

    comparator = ""
    comparator_match = re.search(
        r"\b(compared with|compared to|versus|vs\.?|than)\s+([^,.;]+)",
        original, re.IGNORECASE,
    )
    if comparator_match:
        comparator = _clean(comparator_match.group(2))

    study_designs = [
        name for name, terms in STUDY_DESIGN_TERMS.items()
        if any(term.casefold() in text for term in terms)
    ]
    study_designs_explicit = bool(study_designs)
    if not study_designs:
        study_designs = ["cohort", "cross-sectional", "case-control", "systematic review"]

    domains = detect_research_domains(original)
    medical_domains = [d for d in domains if d == "Medicine and health" or d == "Biological and life sciences"]
    measurements = re.findall(
        r"\b(?:\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*(?:hours?|minutes?|days?|weeks?|months?|years?|mg|mL|ng|µg|%|Hz|participants?|patients?|adults?)|(?:four|4)[ -]weeks?)\b",
        original,
        flags=re.IGNORECASE,
    )
    mechanisms = []
    mechanism_match = re.search(
        r"\b(?:through|via|mediated by)\s+([^,.;]+)",
        original,
        re.IGNORECASE,
    )
    if mechanism_match:
        mechanisms = [_clean(mechanism_match.group(1))]
    time_match = re.search(
        r"\b(?:for|over|after)\s+(\d+(?:\.\d+)?\s*(?:hours?|minutes?|days?|weeks?|months?|years?|nights?))\b",
        original,
        re.IGNORECASE,
    )
    return {
        "population": population,
        "exposure_intervention": exposure,
        "comparator": comparator,
        "outcome": outcome,
        "mechanisms": mechanisms,
        "measurements": measurements,
        "time": _clean(time_match.group(1)) if time_match else "",
        "original_hypothesis": original,
        "study_designs": study_designs,
        "study_designs_explicit": study_designs_explicit,
        "medical_fields": medical_domains or (["Medicine and health"] if any(
            term in text for term in ("sleep", "memory", "patient", "disease", "health", "clinical", "blood", "diabetes", "hypertension", "cancer", "exercise", "nutrition", "infection")
        ) else []),
        "extraction_method": "heuristic",
    }


def generate_medical_queries(hypothesis, pico, max_queries=8):
    """Build focused medical queries while retaining the original hypothesis."""
    original = " ".join(str(hypothesis or "").split())
    if not original:
        return []
    candidates = [original[:500]]
    population = pico.get("population", "")
    exposure = pico.get("exposure_intervention", "")
    outcome = pico.get("outcome", "")
    comparator = pico.get("comparator", "")
    mechanisms = [
        token.strip() for token in re.split(r"\b(?:through|via|mediated by)\b", original, flags=re.IGNORECASE)
        if token.strip()
    ][1:]
    measurements = re.findall(
        r"\b\d+(?:\.\d+)?(?:\s*[-–]\s*\d+(?:\.\d+)?)?\s*(?:hours?|minutes?|days?|weeks?|months?|years?|mg|mL|ng|µg|%|Hz|participants?|patients?)\b",
        original,
        flags=re.IGNORECASE,
    )

    if "pm2.5" in exposure.casefold():
        candidates.append(f"pm2.5 {outcome}".strip())
    core = [part for part in (population, exposure, outcome) if part]
    if len(core) >= 2:
        candidates.append(" ".join(core))
    if exposure and outcome:
        candidates.append(f"{exposure} {outcome}")
    if population and outcome:
        candidates.append(f"{population} {outcome}")
    if comparator and exposure:
        candidates.append(f"{exposure} {comparator}")
    if population:
        candidates.append(f"{population} study clinical observational")
    if mechanisms:
        for mechanism in mechanisms[:2]:
            candidates.append(f"{exposure} {mechanism} {outcome}".strip())
    for measurement in measurements[:2]:
        candidates.append(f"{exposure} {outcome} {measurement}".strip())
    if exposure and outcome:
        candidates.append(f"{exposure} and {outcome} systematic review")
        candidates.append(f"{exposure} and {outcome} conflicting studies")

    concepts = " ".join((exposure, outcome, original)).casefold()
    for canonical, alternatives in PICO_SYNONYMS.items():
        if canonical in concepts:
            for alternative in alternatives:
                if exposure and canonical in exposure.casefold():
                    candidates.append(f"{population} {alternative} {outcome}".strip())
                elif outcome and canonical in outcome.casefold():
                    candidates.append(f"{population} {exposure} {alternative}".strip())
                else:
                    candidates.append(f"{alternative} {outcome}".strip())

    unique, seen = [], set()
    for index, query in enumerate(candidates):
        query = original if index == 0 else _clean(query)
        key = re.sub(r"[^a-z0-9]+", " ", query.casefold()).strip()
        if key and key not in seen:
            seen.add(key)
            unique.append(query[:500])
        if len(unique) >= max(1, min(int(max_queries), 12)):
            break
    return unique


def score_medical_relevance(paper, pico, weights=None):
    """Return a transparent 0-100 topic relevance score, separate from quality."""
    weights = weights or {
        "population": 0.20, "exposure": 0.25, "outcome": 0.25,
        "study_design": 0.15, "recency": 0.10, "comparator": 0.05,
    }
    text = " ".join((str(paper.get("title") or ""), str(paper.get("abstract") or ""))).casefold()
    scores = {}
    for key, field in (
        ("population", "population"),
        ("exposure", "exposure_intervention"),
        ("outcome", "outcome"),
        ("comparator", "comparator"),
    ):
        term = str(pico.get(field) or "").casefold()
        if not term:
            scores[key] = None
        else:
            aliases = list(PICO_SYNONYMS.get(term, ()))
            for canonical, alternatives in PICO_SYNONYMS.items():
                if canonical in term:
                    aliases.extend(alternatives)
            if key == "exposure" and ("sleep" in term or ("hour" in term and any(char.isdigit() for char in term))):
                aliases.extend(PICO_SYNONYMS["sleep duration"])
            if key == "outcome" and "memory" in term:
                aliases.extend(PICO_SYNONYMS["memory"])
            if key == "population" and "university" in term:
                aliases.extend(("college students", "undergraduate students", "higher education students"))
            scores[key] = 1.0 if term in text or any(a.casefold() in text for a in aliases) else 0.0

    designs = pico.get("study_designs") or []
    if not designs or not pico.get("study_designs_explicit"):
        scores["study_design"] = None
    else:
        design_text = " ".join((str(paper.get("study_type") or ""), text)).casefold()
        scores["study_design"] = 1.0 if any(
            any(term.casefold() in design_text for term in STUDY_DESIGN_TERMS.get(design, (design,)))
            for design in designs
        ) else 0.0

    year_match = re.search(r"\b(19|20)\d{2}\b", str(paper.get("year") or paper.get("published") or ""))
    if year_match:
        age = max(0, datetime.now(timezone.utc).year - int(year_match.group(0)))
        scores["recency"] = max(0.0, 1.0 - age / 20.0)
    else:
        scores["recency"] = None

    active = [(key, weight) for key, weight in weights.items() if scores.get(key) is not None]
    denominator = sum(weight for _, weight in active)
    value = (sum(scores[key] * weight for key, weight in active) / denominator * 100) if denominator else 0.0
    return {"score": round(value, 1), "components": scores, "weights": dict(weights)}


def apply_medical_filters(papers, config):
    """Apply only explicitly configured local filters; defaults preserve all papers."""
    result = list(papers)
    try:
        years = int(config.get("MEDICAL_SEARCH_DATE_YEARS", 0) or 0)
    except (TypeError, ValueError):
        years = 0
    if years in (5, 10, 20):
        current_year = datetime.now(timezone.utc).year
        result = [
            paper for paper in result
            if not re.search(r"\b(19|20)\d{2}\b", str(paper.get("year") or paper.get("published") or ""))
            or int(re.search(r"\b(19|20)\d{2}\b", str(paper.get("year") or paper.get("published") or "")).group(0)) >= current_year - years
        ]

    requested_population = str(config.get("MEDICAL_SEARCH_POPULATION", "") or "").strip().casefold()
    if requested_population:
        result = [
            paper for paper in result
            if requested_population in " ".join((str(paper.get("title") or ""), str(paper.get("abstract") or ""))).casefold()
        ]

    requested_field = str(config.get("MEDICAL_SEARCH_FIELD", "") or "").strip().casefold()
    if requested_field:
        result = [
            paper for paper in result
            if requested_field in " ".join((str(paper.get("category") or ""), str(paper.get("title") or ""), str(paper.get("abstract") or ""))).casefold()
        ]

    requested_types = config.get("MEDICAL_SEARCH_PUBLICATION_TYPES", "")
    if isinstance(requested_types, str):
        requested_types = [item.strip().casefold() for item in requested_types.split(",") if item.strip()]
    if requested_types:
        result = [
            paper for paper in result
            if any(kind in str(paper.get("study_type") or "").casefold() for kind in requested_types)
        ]

    requested_designs = config.get("MEDICAL_SEARCH_STUDY_DESIGNS", "")
    if isinstance(requested_designs, str):
        requested_designs = [item.strip().casefold() for item in requested_designs.split(",") if item.strip()]
    if requested_designs:
        filtered = []
        for paper in result:
            text = " ".join((str(paper.get("study_type") or ""), str(paper.get("title") or ""), str(paper.get("abstract") or ""))).casefold()
            if any(design in text for design in requested_designs):
                filtered.append(paper)
        result = filtered
    return result


def is_medical_paper(paper):
    """Conservative topical screen; source membership alone is not proof of relevance."""
    text = " ".join(str(paper.get(k) or "") for k in ("title", "abstract", "category", "journal")).casefold()
    domains = detect_research_domains(text)
    if "Medicine and health" in domains:
        return True
    return bool(re.search(r"\b(clinical|medical|medicine|patient[s]?|disease[s]?|diagnos\w*|therap\w*|treatment[s]?|epidemiolog\w*|cardiovascular|diabetes|hypertension|cancer|mortality|morbidity|health|biomedical|hospital|neuropsycholog\w*|psychiatr\w*|patholog\w*|infection[s]?|physiolog\w*|pharmacolog\w*|oncolog\w*|stroke|sleep|pregnan\w*|immunolog\w*|vaccin\w*|surgery|nursing)\b", text))
