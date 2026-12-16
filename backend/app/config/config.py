import os
from pathlib import Path
from typing import List, Optional
from pydantic_settings import BaseSettings

ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_PATH = ROOT_DIR / ".env"
DEFAULT_DEV_JWT_SECRET = "supersecretjwtkeyforbookophilic123!"


class Settings(BaseSettings):
    DATABASE_URL: str = "mysql+pymysql://root:password@localhost:3306/bookophilic"
    JWT_SECRET: str = DEFAULT_DEV_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    ENVIRONMENT: str = "development"

    # CORS (comma-separated origins)
    ALLOWED_ORIGINS: str = "https://bookophilic.vercel.app,http://localhost:5173,http://127.0.0.1:5173"

    # Local Ollama (optional last-resort fallback)
    OLLAMA_BASE_URL: Optional[str] = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3"

    # Gemini & Agentic RAG settings
    GEMINI_API_KEY: str = ""
    GEMINI_MODELS: str = "gemini-2.5-flash,gemini-2.5-flash-lite"
    EMBEDDING_PROVIDER: str = "sentence_transformers"
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    AGENT_MAX_RETRIES: int = 2
    RELEVANCE_THRESHOLD: float = 0.35
    TAVILY_API_KEY: Optional[str] = ""

    @property
    def gemini_models_list(self) -> List[str]:
        models = [m.strip() for m in (self.GEMINI_MODELS or "").split(",") if m.strip()]
        return models or ["gemini-2.5-flash", "gemini-2.5-flash-lite"]

    @property
    def allowed_origins_list(self) -> List[str]:
        origins = [o.strip().rstrip("/") for o in (self.ALLOWED_ORIGINS or "").split(",") if o.strip()]
        return origins or ["https://bookophilic.vercel.app", "http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def is_production(self) -> bool:
        env = (self.ENVIRONMENT or "").strip().lower()
        return env == "production" or os.getenv("RENDER", "").strip().lower() == "true"

    def validate_production_security(self) -> None:
        """Fail loudly in production if JWT_SECRET is missing or left at dev placeholder."""
        if self.is_production:
            secret = (self.JWT_SECRET or "").strip()
            if not secret or secret == DEFAULT_DEV_JWT_SECRET:
                raise RuntimeError(
                    "FATAL: JWT_SECRET environment variable must be set to a strong secret in production."
                )

    class Config:
        env_file = str(ENV_PATH) if ENV_PATH.exists() else ".env"
        extra = "ignore"


settings = Settings()
