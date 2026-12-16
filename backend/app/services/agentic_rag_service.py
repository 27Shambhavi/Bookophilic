import os
import sys
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
AI_SERVICES_DIR = os.path.join(ROOT_DIR, "ai-services")
if AI_SERVICES_DIR not in sys.path:
    sys.path.insert(0, AI_SERVICES_DIR)

from agentic_rag.graph.graph import run_agentic_rag
from agentic_rag.tools.web_ingest import SSRFBlockedError, WebIngestTool


class AgenticRagService:
    """Thin backend wrapper over ai-services/agentic_rag."""

    def __init__(self):
        self.web_ingest_tool = WebIngestTool()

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
        result = run_agentic_rag(
            query=query,
            user_id=user_id,
            db=db,
            chat_history=chat_history,
            book_id=book_id,
            mentor=mentor,
            url=url,
        )
        return {
            "answer": result.get("answer", ""),
            "route": result.get("route", "library_rag"),
            "sources": result.get("sources", []),
            "trace": result.get("trace", []),
            "used_fallback": bool(result.get("used_fallback", False)),
            "provider_used": result.get("provider_used", "none"),
        }

    def ingest_web_url(self, user_id: int, url: str) -> Dict[str, Any]:
        return self.web_ingest_tool.ingest_url(user_id=user_id, url=url)

    def list_web_sources(self, user_id: int) -> List[Dict[str, Any]]:
        return self.web_ingest_tool.list_web_sources(user_id=user_id)

    def delete_web_source(self, user_id: int, doc_id: str) -> int:
        return self.web_ingest_tool.delete_web_source(user_id=user_id, doc_id=doc_id)
