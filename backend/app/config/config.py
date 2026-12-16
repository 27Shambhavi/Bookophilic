import os
from pathlib import Path
from typing import List, Optional
from pydantic_settings import BaseSettings

ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_PATH = ROOT_DIR / ".env"


class Settings(BaseSettings):
    DATABASE_URL: str = "mysql+pymysql://root:password@localhost:3306/bookophilic"
    JWT_SECRET: str = "supersecretjwtkeyforbookophilic123!"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Local Ollama (optional last-resort fallback)
    OLLAMA_BASE_URL: Optional[str] = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"

    # Gemini & Agentic RAG settings
    GEMINI_API_KEY: str = ""
    GEMINI_MODELS: str = "gemini-2.5-flash,gemini-2.5-flash-lite"
    EMBEDDING_PROVIDER: str = "sentence_transformers"
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    AGENT_MAX_RETRIES: int = 2
    RELEVANCE_THRESHOLD: float = 0.35
    TAVILY_API_KEY: Optional[str] = ""

    @property
    def gemini_models_list(self) -> List[str]:
        models = [m.strip() for m in (self.GEMINI_MODELS or "").split(",") if m.strip()]
        return models or ["gemini-2.5-flash", "gemini-2.5-flash-lite"]

    class Config:
        env_file = str(ENV_PATH) if ENV_PATH.exists() else ".env"
        extra = "ignore"


settings = Settings()
