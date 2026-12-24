"""Paths and settings. Secrets come from .env only."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DB_PATH = ROOT / "data" / "law.db"
PDF_DIRS = [ROOT / "data" / "sample_pdfs", ROOT / "data" / "pdfs"]   # bundled first, then the local cache
CACHE_DIR = ROOT / "data" / "cache"

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
READER_MODEL = os.getenv("READER_MODEL") or "openai/gpt-oss-20b"
LLM_MODEL = os.getenv("LLM_MODEL") or "openai/gpt-oss-120b"            # claim support, compliance
CHALLENGER_MODEL = os.getenv("CHALLENGER_MODEL") or "qwen/qwen3.8-27b"
CHALLENGER_FALLBACK = os.getenv("CHALLENGER_FALLBACK") or "openai/gpt-oss-20b"
LLM_DAILY_CAP = int(os.getenv("LLM_DAILY_CAP") or 90)                  # calls per model per 24 h, our own stop

DRAFT_CHARS_TO_LLM = 10_000
CALL_TOKEN_LIMIT = 6_000        # prompt + output, per call
MAX_RETRY_AFTER = 12            # seconds we are willing to wait once on a rate limit


def api_key() -> str:
    return os.getenv("LLM_API_KEY", "").strip()
