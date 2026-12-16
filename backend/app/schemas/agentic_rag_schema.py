from pydantic import BaseModel, Field
from typing import Any, Dict, List, Optional


class ChatTurn(BaseModel):
    role: str = Field(..., description="Message role: 'user' or 'assistant'")
    content: str = Field(..., description="Message text")


class AgenticRagRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Reader question or command")
    chat_history: Optional[List[ChatTurn]] = None
    book_id: Optional[int] = None
    mentor: Optional[str] = None
    url: Optional[str] = None


class AgentSourceItem(BaseModel):
    source_type: str
    title: str
    book_id: Optional[int] = None
    page_number: Optional[int] = None
    chunk_index: Optional[int] = None
    url: Optional[str] = None
    snippet: Optional[str] = None
    score: Optional[float] = None


class AgentTraceStep(BaseModel):
    node: str
    action: str
    duration_ms: float
    details: Optional[Dict[str, Any]] = None


class AgenticRagResponse(BaseModel):
    answer: str
    route: str
    sources: List[AgentSourceItem] = []
    trace: List[AgentTraceStep] = []
    used_fallback: bool = False
    provider_used: str = "none"


class WebIngestRequest(BaseModel):
    url: str = Field(..., min_length=1, description="HTTP/HTTPS URL to index for Web RAG")


class WebIngestResponse(BaseModel):
    doc_id: str
    url: str
    title: str
    chunks_indexed: int
    already_indexed: bool


class WebSourceItem(BaseModel):
    doc_id: str
    url: str
    title: str
    chunks_count: int
    created_at: Optional[str] = None
    is_active: bool = False


class WebDeleteResponse(BaseModel):
    deleted_chunks: int
    doc_id: str
    message: str
