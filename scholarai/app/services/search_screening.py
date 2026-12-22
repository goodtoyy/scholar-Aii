"""Transparent topical screening; relevance is not evidence direction."""
import re
from app.services.hypothesis import extract_keywords, SYNONYMS

STOP = set("the and for with from that this does are was were can may how what than into among between study studies research effect effects associated association increase increases decrease decreases improve improves reduce reduces risk using use has have will more less".split())


def _tokens(text):
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").casefold())
            if len(w) > 2 and w not in STOP}


def screen(paper, idea, pico=None):
    pico = pico or {}
    text = " ".join(str(paper.get(k) or "") for k in ("title", "abstract"))
    words = _tokens(text)
    groups = {}
    for field in ("population", "exposure_intervention", "outcome"):
        value = pico.get(field)
        if not isinstance(value, str) or not value.strip():
            continue
        terms = _tokens(value)
        # Expand only synonyms explicitly present in the extracted concept.
        variants = [value]
        for canonical, alternatives in SYNONYMS.items():
            if canonical.casefold() in value.casefold():
                variants.extend(alternatives)
        matched = any(_tokens(v) and _tokens(v).issubset(words) for v in variants)
        groups[field] = bool(matched or (terms and len(terms & words) / len(terms) >= 0.75))
    keywords = _tokens(" ".join(extract_keywords(idea, limit=12)))
    overlap = len(keywords & words) / max(1, len(keywords))
    core = [groups[k] for k in ("exposure_intervention", "outcome") if k in groups]
    if len(core) == 2:
        eligible = all(core)
        score = 70 * sum(core) / 2 + 30 * overlap
    else:
        eligible = bool(keywords and overlap >= 0.5 and (not core or all(core)))
        score = 100 * overlap
    return {"eligible": eligible, "score": round(score, 1), "concept_matches": groups,
            "note": "Topical overlap only; does not establish support or causality."}
