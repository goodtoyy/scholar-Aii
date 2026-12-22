import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "development-only-change-me")
    DATABASE_PATH = os.getenv("DATABASE_PATH", str(BASE_DIR / "instance" / "scholarai.db"))

    SCHOLARXIV_API_KEY = os.getenv("SCHOLARXIV_API_KEY", "").strip()
    SCHOLARXIV_BASE_URL = os.getenv("SCHOLARXIV_BASE_URL", "https://scholarxiv.com").rstrip("/")
    SCHOLARXIV_TIMEOUT = float(os.getenv("SCHOLARXIV_TIMEOUT", "25"))
    SCHOLARXIV_MAX_RESULTS = int(os.getenv("SCHOLARXIV_MAX_RESULTS", "70"))
    SCHOLARXIV_QUERY_RESULTS = int(os.getenv("SCHOLARXIV_QUERY_RESULTS", "35"))
    SCHOLARXIV_MAX_PAGES = int(os.getenv("SCHOLARXIV_MAX_PAGES", "2"))
    SCHOLARXIV_SEARCH_MAX_WORKERS = int(os.getenv("SCHOLARXIV_SEARCH_MAX_WORKERS", "2"))

    MEDICAL_SEARCH_MAX_QUERIES = int(os.getenv("MEDICAL_SEARCH_MAX_QUERIES", "8"))
    MEDICAL_SEARCH_DATE_YEARS = int(os.getenv("MEDICAL_SEARCH_DATE_YEARS", "0"))
    MEDICAL_SEARCH_STUDY_DESIGNS = os.getenv("MEDICAL_SEARCH_STUDY_DESIGNS", "")
    MEDICAL_SEARCH_PUBLICATION_TYPES = os.getenv("MEDICAL_SEARCH_PUBLICATION_TYPES", "")
    MEDICAL_SEARCH_POPULATION = os.getenv("MEDICAL_SEARCH_POPULATION", "")
    MEDICAL_SEARCH_FIELD = os.getenv("MEDICAL_SEARCH_FIELD", "")
    MEDICAL_SEARCH_RELEVANCE_THRESHOLD = float(os.getenv("MEDICAL_SEARCH_RELEVANCE_THRESHOLD", "35"))
    MEDICAL_SEARCH_WEIGHT_POPULATION = float(os.getenv("MEDICAL_SEARCH_WEIGHT_POPULATION", "0.20"))
    MEDICAL_SEARCH_WEIGHT_EXPOSURE = float(os.getenv("MEDICAL_SEARCH_WEIGHT_EXPOSURE", "0.25"))
    MEDICAL_SEARCH_WEIGHT_OUTCOME = float(os.getenv("MEDICAL_SEARCH_WEIGHT_OUTCOME", "0.25"))
    MEDICAL_SEARCH_WEIGHT_STUDY_DESIGN = float(os.getenv("MEDICAL_SEARCH_WEIGHT_STUDY_DESIGN", "0.15"))
    MEDICAL_SEARCH_WEIGHT_RECENCY = float(os.getenv("MEDICAL_SEARCH_WEIGHT_RECENCY", "0.10"))
    MEDICAL_SEARCH_WEIGHT_COMPARATOR = float(os.getenv("MEDICAL_SEARCH_WEIGHT_COMPARATOR", "0.05"))

    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    GEMINI_BASE_URL = os.getenv(
        "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
    ).rstrip("/")
    GEMINI_TIMEOUT = float(os.getenv("GEMINI_TIMEOUT", "45"))
    GEMINI_MAX_ATTEMPTS = int(os.getenv("GEMINI_MAX_ATTEMPTS", "2"))
    GEMINI_MAX_ANALYSIS_PAPERS = int(os.getenv("GEMINI_MAX_ANALYSIS_PAPERS", "16"))
    GEMINI_BATCH_SIZE = int(os.getenv("GEMINI_BATCH_SIZE", "4"))
    GEMINI_MAX_WORKERS = int(os.getenv("GEMINI_MAX_WORKERS", "2"))
    GEMINI_MAX_ABSTRACT_CHARS = int(os.getenv("GEMINI_MAX_ABSTRACT_CHARS", "3000"))
    GEMINI_KG_MAX_PAPERS = int(os.getenv("GEMINI_KG_MAX_PAPERS", "16"))
    GEMINI_KG_MAX_ABSTRACT_CHARS = int(os.getenv("GEMINI_KG_MAX_ABSTRACT_CHARS", "2200"))
    GEMINI_KG_BATCH_SIZE = int(os.getenv("GEMINI_KG_BATCH_SIZE", "4"))
    GEMINI_KG_MAX_WORKERS = int(os.getenv("GEMINI_KG_MAX_WORKERS", "2"))
    DIRECT_SCIENTIFIC_SOURCES = os.getenv("DIRECT_SCIENTIFIC_SOURCES", "false").strip().lower() in {"1", "true", "yes"}
    CROSSREF_TIMEOUT = float(os.getenv("CROSSREF_TIMEOUT", "15"))
    EUROPEPMC_TIMEOUT = float(os.getenv("EUROPEPMC_TIMEOUT", "15"))
    PUBMED_TIMEOUT = float(os.getenv("PUBMED_TIMEOUT", "15"))
    OPENALEX_TIMEOUT = float(os.getenv("OPENALEX_TIMEOUT", "15"))
    SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "").strip()
    SEMANTIC_SCHOLAR_TIMEOUT = float(os.getenv("SEMANTIC_SCHOLAR_TIMEOUT", "15"))
    AI_PROVIDER = os.getenv("AI_PROVIDER", "claude").strip().lower()
    OPENAI_COMPATIBLE_API_KEY = os.getenv("OPENAI_COMPATIBLE_API_KEY", "").strip()
    OPENAI_COMPATIBLE_BASE_URL = os.getenv("OPENAI_COMPATIBLE_BASE_URL", "").strip().rstrip("/")
    OPENAI_COMPATIBLE_MODEL = os.getenv("OPENAI_COMPATIBLE_MODEL", "").strip()
    OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip().rstrip("/")
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "").strip()

    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
    CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5-20250929").strip()
    ANTHROPIC_BASE_URL = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
