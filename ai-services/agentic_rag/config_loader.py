"""Shared configuration loader for Bookophilic Agentic RAG.

Reads settings through backend/app/config/config.py (pydantic-settings)
when available, and falls back to environment variables with safe defaults.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List, Optional


ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.append(str(BACKEND_DIR))

try:
    from app.config.config import settings as _backend_settings
except Exception:
    _backend_settings = None


def get_settings():
    """Return the backend Settings object or a lightweight fallback."""
    if _backend_settings is not None:
        return _backend_settings

    class _FallbackSettings:
        GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
        GEMINI_MODELS: str = os.getenv("GEMINI_MODELS", "gemini-2.5-flash,gemini-2.5-flash-lite")
        EMBEDDING_PROVIDER: str = os.getenv("EMBEDDING_PROVIDER", "sentence_transformers")
        EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
        GEMINI_EMBEDDING_MODEL: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
        AGENT_MAX_RETRIES: int = int(os.getenv("AGENT_MAX_RETRIES", "2"))
        RELEVANCE_THRESHOLD: float = float(os.getenv("RELEVANCE_THRESHOLD", "0.35"))
        TAVILY_API_KEY: Optional[str] = os.getenv("TAVILY_API_KEY", "")
        OLLAMA_BASE_URL: Optional[str] = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3")

        @property
        def gemini_models_list(self) -> List[str]:
            models = [m.strip() for m in (self.GEMINI_MODELS or "").split(",") if m.strip()]
            return models or ["gemini-2.5-flash", "gemini-2.5-flash-lite"]

    return _FallbackSettings()
