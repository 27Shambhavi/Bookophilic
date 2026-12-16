"""LangGraph AgentState definition."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict


class AgentState(TypedDict, total=False):
    query: str
    user_id: int
    mentor: Optional[str]
    book_id: Optional[int]
    book_ids: Optional[List[int]]
    url: Optional[str]
    active_web_url: Optional[str]
    chat_history: List[Dict[str, str]]
    route: str
    rewritten_query: Optional[str]
    sub_queries: List[Dict[str, Any]]
    retrieved_chunks: List[Dict[str, Any]]
    retry_count: int
    web_context: List[Dict[str, Any]]
    tool_outputs: Dict[str, Any]
    sources: List[Dict[str, Any]]
    trace: List[Dict[str, Any]]
    used_fallback: bool
    provider_used: str
    final_answer: str
    is_relevant: bool
    relevance_reason: str
    chain_flashcards: bool
