"""Conservative concept-pair screening, not a measure of evidence quality."""
import re

# Synonyms and related search terms; these are not assertions of equivalence.
GROUPS = (
 ("systemic inflammation", "low-grade inflammation", "inflammation", "inflammatory markers", "inflammatory biomarkers"),
 ("major depressive disorder", "major depression", "depression", "depressive symptoms"),
 ("amyloid beta", "amyloid-beta", "abeta"),
 ("alzheimer disease", "alzheimer's disease", "alzheimer"),
 ("vitamin d deficiency", "vitamin d", "25-hydroxyvitamin d"),
 ("parkinson disease", "parkinson's disease", "parkinson"),
 ("type 2 diabetes", "type 2 diabetes mellitus", "t2dm"),
 ("visceral obesity", "visceral adiposity", "visceral fat"),
 ("gut microbiome", "gut microbiota", "intestinal microbiota"),
 ("c-reactive protein", "crp"),
 ("interleukin 6", "interleukin-6", "il-6"),
 ("sleep duration", "sleep time", "sleep hours"),
 ("memory", "memory performance", "working memory"),
 ("pm2.5", "pm 2.5", "fine particulate matter"),
 ("cardiovascular disease", "heart disease"),
)
STOP = set("a an the of in on to and or is are be been by for with from that this these those may can could does do did has have higher lower increased increase increases reduce reduces reduced reduction risk associated association contributes contribute contributing causes cause causal development progression severity through via mediated between hypothesis study studies effects effect relationship related linked link than compared patients chronic low grade".split())
REL = re.compile(r"\b(?:associat\w*|correlat\w*|relationship|risk|predict\w*|contribut\w*|caus\w*|effect\w*|impact\w*|reduc\w*|increas\w*|decreas\w*|mediati\w*|compared|versus|trial|evaluat\w*|investigat\w*|examin\w*|found|findings|result\w*)\b", re.I)

def norm(text):
    return " ".join(re.findall(r"[\w]+(?:\.\d+)?", str(text or "").casefold()))

def contains(text, phrase):
    p = norm(phrase)
    return bool(p and (" " + p + " ") in (" " + norm(text) + " "))

def concepts(text):
    remaining = " " + norm(text) + " "
    found = []
    for group in sorted(GROUPS, key=lambda g: max(len(norm(x)) for x in g), reverse=True):
        matches = [norm(a) for a in group if contains(remaining, a)]
        if matches:
            found.append(group)
            for alias in sorted(matches, key=len, reverse=True):
                remaining = remaining.replace(" " + alias + " ", " ")
    return found

def profile(hypothesis, pico=None):
    groups = concepts(hypothesis)
    parts = re.split(r"\b(?:contributes? to|causes?|increases?|decreases?|reduces?|improves?|affects?|is associated with|are associated with|is linked to|predicts?)\b", hypothesis, maxsplit=1, flags=re.I)
    if len(parts) == 2:
        left, right = concepts(parts[0]), concepts(parts[1])
        if left and right:
            return {"left": left, "right": right, "groups": groups, "fallback": False}
    if len(groups) >= 2:
        return {"left": groups[:1], "right": groups[1:], "groups": groups, "fallback": True}
    return {"left": [], "right": [], "groups": groups, "fallback": True,
            "words": list(dict.fromkeys(w for w in norm(hypothesis).split() if len(w)>2 and w not in STOP))}

def targeted_queries(hypothesis, pico, limit=8):
    p = profile(hypothesis, pico)
    if not p["left"] or not p["right"]:
        from app.services.hypothesis import expand_search_queries
        return expand_search_queries(hypothesis, max_queries=limit)
    left, right = p["left"][0], p["right"][0]
    candidates = [
        f"{left[0]} AND {right[0]}",
        f"{left[1]} AND {right[1]}",
        f"{left[0]} AND {right[0]} systematic review",
        f"{left[0]} AND {right[0]} cohort",
        f"{left[0]} AND {right[0]} clinical trial",
        f"{left[0]} AND {right[0]} mechanism",
        f"{left[0]} AND {right[0]} null association",
        f"{left[-1]} AND {right[-1]}",
        hypothesis[:500],
    ]
    if len(p["groups"]) > 2:
        candidates.insert(2, " AND ".join(g[0] for g in p["groups"][:3]))
    result, seen = [], set()
    for q in candidates:
        key = norm(q)
        if key not in seen:
            result.append(q[:500]); seen.add(key)
        if len(result) >= max(1, min(int(limit), 12)):
            break
    return result

def screen(paper, hypothesis, pico=None):
    p = profile(hypothesis, pico)
    title = str(paper.get("title") or "")
    abstract = str(paper.get("abstract") or "")
    text = title + ". " + abstract
    def hits(groups, txt):
        return sum(any(contains(txt, a) for a in g) for g in groups)
    if p["left"] and p["right"]:
        left, right = bool(hits(p["left"], text)), bool(hits(p["right"], text))
        title_both = bool(hits(p["left"], title) and hits(p["right"], title))
        linked = any(hits(p["left"], sentence) and hits(p["right"], sentence) and REL.search(sentence)
                     for sentence in re.split(r"(?<=[.!?])\s+|[\n;]", text))
        score = 35*left + 35*right + 15*title_both + 15*bool(linked)
        eligible = bool(left and right and (linked or title_both) and abstract.strip())
        reason = "Both endpoints with joint title or relationship cue" if eligible else "Missing endpoint, relationship context or abstract"
    else:
        words = set(p.get("words", []))
        matched = sum(contains(text, w) for w in words)
        coverage = matched / max(1, len(words))
        score = round(100*coverage)
        eligible = bool(abstract.strip() and matched >= 3 and coverage >= .65)
        reason = "Lexical fallback; manual review needed"
    return {"score": score, "eligible": eligible, "reason": reason,
            "method": "concept_relation_heuristic", "fallback": p["fallback"]}
