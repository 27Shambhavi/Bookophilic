"""LangGraph StateGraph builder and runner for Bookophilic Agentic RAG."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from langgraph.graph import END, START, StateGraph

from agentic_rag.graph.nodes import AgentNodeToolbox
from agentic_rag.graph.state import AgentState


def build_agentic_rag_graph(toolbox: AgentNodeToolbox):
    """Construct and compile the Bookophilic Agentic RAG LangGraph."""
    graph = StateGraph(AgentState)

    graph.add_node("ingest_url", toolbox.ingest_url_node)
    graph.add_node("supervisor", toolbox.supervisor_node)
    graph.add_node("library_retrieve", toolbox.library_retrieve_node)
    graph.add_node("grade_relevance", toolbox.grade_relevance_node)
    graph.add_node("rewrite_query", toolbox.rewrite_query_node)
    graph.add_node("web_rag_retrieve", toolbox.web_rag_retrieve_node)
    graph.add_node("web_search", lambda s: toolbox.web_search_node(s, fallback=False))
    graph.add_node("web_search_fallback", lambda s: toolbox.web_search_node(s, fallback=True))
    graph.add_node("flashcards", toolbox.flashcards_node)
    graph.add_node("study_review", toolbox.study_review_node)
    graph.add_node("recommend_books", toolbox.recommend_books_node)
    graph.add_node("mentor", toolbox.mentor_node)
    graph.add_node("general", toolbox.general_node)
    graph.add_node("synthesize_and_verify", toolbox.synthesize_and_verify_node)

    graph.add_edge(START, "ingest_url")
    graph.add_edge("ingest_url", "supervisor")

    def route_after_supervisor(state: AgentState) -> str:
        route = state.get("route", "library_rag")
        mapping = {
            "library_rag": "library_retrieve",
            "web_rag": "web_rag_retrieve",
            "web_search": "web_search",
            "flashcards": "flashcards",
            "study_review": "study_review",
            "recommend_books": "recommend_books",
            "mentor": "mentor",
            "general": "general",
        }
        return mapping.get(route, "library_retrieve")

    graph.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {
            "library_retrieve": "library_retrieve",
            "web_rag_retrieve": "web_rag_retrieve",
            "web_search": "web_search",
            "flashcards": "flashcards",
            "study_review": "study_review",
            "recommend_books": "recommend_books",
            "mentor": "mentor",
            "general": "general",
        },
    )

    graph.add_edge("library_retrieve", "grade_relevance")

    def route_after_grade(state: AgentState) -> str:
        if state.get("is_relevant"):
            return "synthesize_and_verify"
        if int(state.get("retry_count") or 0) < toolbox.max_retries:
            return "rewrite_query"
        return "web_search_fallback"

    graph.add_conditional_edges(
        "grade_relevance",
        route_after_grade,
        {
            "synthesize_and_verify": "synthesize_and_verify",
            "rewrite_query": "rewrite_query",
            "web_search_fallback": "web_search_fallback",
        },
    )
    graph.add_edge("rewrite_query", "library_retrieve")

    def route_after_web_rag(state: AgentState) -> str:
        if state.get("web_context"):
            return "synthesize_and_verify"
        return "web_search_fallback"

    graph.add_conditional_edges(
        "web_rag_retrieve",
        route_after_web_rag,
        {
            "synthesize_and_verify": "synthesize_and_verify",
            "web_search_fallback": "web_search_fallback",
        },
    )

    graph.add_edge("web_search", "synthesize_and_verify")
    graph.add_edge("web_search_fallback", "synthesize_and_verify")
    graph.add_edge("synthesize_and_verify", END)
    graph.add_edge("flashcards", END)
    graph.add_edge("study_review", END)
    graph.add_edge("recommend_books", END)
    graph.add_edge("mentor", END)
    graph.add_edge("general", END)

    return graph.compile()


def run_agentic_rag(
    query: str,
    user_id: int,
    db: Any = None,
    chat_history: Optional[List[Dict[str, str]]] = None,
    book_id: Optional[int] = None,
    book_ids: Optional[List[int]] = None,
    mentor: Optional[str] = None,
    url: Optional[str] = None,
    toolbox: Optional[AgentNodeToolbox] = None,
) -> Dict[str, Any]:
    """Execute the compiled LangGraph Agentic RAG pipeline and return structured output."""
    tb = toolbox or AgentNodeToolbox(db=db)
    app = build_agentic_rag_graph(tb)

    initial_state: AgentState = {
        "query": query,
        "user_id": user_id,
        "mentor": mentor or "Socrates",
        "book_id": book_id,
        "book_ids": book_ids,
        "url": url,
        "chat_history": chat_history or [],
        "retry_count": 0,
        "trace": [],
        "sources": [],
        "tool_outputs": {},
        "used_fallback": False,
    }

    final_state = app.invoke(initial_state)
    return {
        "answer": final_state.get("final_answer", ""),
        "route": final_state.get("route", "library_rag"),
        "sources": final_state.get("sources", []),
        "trace": final_state.get("trace", []),
        "used_fallback": bool(final_state.get("used_fallback", False)),
        "provider_used": final_state.get("provider_used", "none"),
        "tool_outputs": final_state.get("tool_outputs", {}),
    }
