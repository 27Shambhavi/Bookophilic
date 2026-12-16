import importlib
import os
import sys
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
AI_SERVICES_DIR = os.path.join(ROOT_DIR, "ai-services")


def _ensure_ai_services_on_path() -> None:
    if AI_SERVICES_DIR not in sys.path:
        sys.path.append(AI_SERVICES_DIR)


class AgenticUnavailableError(RuntimeError):
    """Raised when optional Agentic RAG dependencies or modules are unavailable."""


class AgenticSSRFError(ValueError):
    """Raised when a requested Web RAG URL violates SSRF protections."""


class AgenticRagService:
    """Lazy thin backend wrapper over ai-services/agentic_rag.

    Never imports langgraph, google-genai, sentence-transformers, or ddgs at module import
    time so the core FastAPI server always boots cleanly.
    """

    def _get_web_ingest_tool(self):
        _ensure_ai_services_on_path()
        try:
            mod = importlib.import_module("agentic_rag.tools.web_ingest")
            return mod.WebIngestTool(), mod.SSRFBlockedError
        except ImportError as exc:
            raise AgenticUnavailableError(
                f"Agentic Web RAG dependencies are not available: {exc}"
            ) from exc

    def query(
        self,
        db: Session,
        user_id: int,
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        book_id: Optional[int] = None,
        mentor: Optional[str] = None,
        url: Optional[str] = None,
    ) -> Dict[str, Any]:
        _ensure_ai_services_on_path()
        try:
            graph_mod = importlib.import_module("agentic_rag.graph.graph")
            web_mod = importlib.import_module("agentic_rag.tools.web_ingest")
        except ImportError as exc:
            raise AgenticUnavailableError(
                f"Agentic RAG dependencies are not available: {exc}"
            ) from exc

        try:
            result = graph_mod.run_agentic_rag(
                query=query,
                user_id=user_id,
                db=db,
                chat_history=chat_history,
                book_id=book_id,
                mentor=mentor,
                url=url,
            )
        except web_mod.SSRFBlockedError as exc:
            raise AgenticSSRFError(str(exc)) from exc

        return {
            "answer": result.get("answer", ""),
            "route": result.get("route", "library_rag"),
            "sources": result.get("sources", []),
            "trace": result.get("trace", []),
            "used_fallback": bool(result.get("used_fallback", False)),
            "provider_used": result.get("provider_used", "none"),
        }

    def ingest_web_url(self, user_id: int, url: str) -> Dict[str, Any]:
        tool, ssrf_cls = self._get_web_ingest_tool()
        try:
            return tool.ingest_url(user_id=user_id, url=url)
        except ssrf_cls as exc:
            raise AgenticSSRFError(str(exc)) from exc

    def list_web_sources(self, user_id: int) -> List[Dict[str, Any]]:
        tool, _ = self._get_web_ingest_tool()
        return tool.list_web_sources(user_id=user_id)

    def delete_web_source(self, user_id: int, doc_id: str) -> int:
        tool, _ = self._get_web_ingest_tool()
        return tool.delete_web_source(user_id=user_id, doc_id=doc_id)

    @staticmethod
    def health_status() -> Dict[str, Any]:
        _ensure_ai_services_on_path()
        from app.config.config import settings

        agentic_ok = True
        agentic_reason = "available"
        for mod_name in ("langgraph.graph", "bs4", "agentic_rag.graph.graph"):
            try:
                importlib.import_module(mod_name)
            except Exception as exc:
                agentic_ok = False
                agentic_reason = f"missing {mod_name}: {exc}"
                break

        emb_provider = (settings.EMBEDDING_PROVIDER or "sentence_transformers").strip().lower()
        emb_available = False
        if emb_provider == "gemini":
            try:
                importlib.import_module("google.genai")
                emb_available = bool((settings.GEMINI_API_KEY or "").strip())
            except Exception:
                emb_available = False
        elif emb_provider == "sentence_transformers":
            try:
                importlib.import_module("safetensors.numpy")
                importlib.import_module("tokenizers")
                emb_available = True
            except Exception:
                try:
                    importlib.import_module("sentence_transformers")
                    emb_available = True
                except Exception:
                    emb_available = False
        elif emb_provider == "ollama":
            emb_available = bool((settings.OLLAMA_BASE_URL or "").strip())

        llm_provider = "none"
        try:
            importlib.import_module("google.genai")
            if (settings.GEMINI_API_KEY or "").strip():
                llm_provider = f"gemini:{settings.gemini_models_list[0]}"
        except Exception:
            pass
        if llm_provider == "none" and (settings.OLLAMA_BASE_URL or "").strip():
            llm_provider = f"ollama_configured:{settings.OLLAMA_MODEL}"

        return {
            "agentic": agentic_ok,
            "agentic_detail": agentic_reason,
            "embeddings_provider": emb_provider,
            "embeddings_ready": emb_available,
            "llm_provider": llm_provider,
        }
