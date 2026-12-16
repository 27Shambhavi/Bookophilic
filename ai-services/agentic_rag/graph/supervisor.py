"""LLM-based intent classifier / supervisor for Bookophilic Agentic RAG."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from agentic_rag.llm_client import GeminiFailoverClient

VALID_ROUTES = (
    "library_rag",
    "web_rag",
    "web_search",
    "flashcards",
    "study_review",
    "recommend_books",
    "mentor",
    "general",
)

SUPERVISOR_SCHEMA_HINT = """{
  "route": "one of: library_rag, web_rag, web_search, flashcards, study_review, recommend_books, mentor, general",
  "is_comparison": false,
  "sub_queries": ["optional list of per-book sub-queries when comparing multiple books"],
  "chain_flashcards": false,
  "reason": "short 1-sentence justification"
}"""


class SupervisorRouter:
    """Routes reading queries by user intent using GeminiFailoverClient."""

    def __init__(self, llm_client: Optional[GeminiFailoverClient] = None):
        self.llm = llm_client or GeminiFailoverClient()

    def classify(
        self,
        query: str,
        chat_history: Optional[List[Dict[str, str]]] = None,
        active_web_url: Optional[str] = None,
        provided_url: Optional[str] = None,
        mentor: Optional[str] = None,
        user_book_titles: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        history_lines: List[str] = []
        for turn in (chat_history or [])[-4:]:
            role = turn.get("role", "user")
            content = str(turn.get("content", ""))[:240]
            history_lines.append(f"{role}: {content}")
        history_block = "\n".join(history_lines) if history_lines else "None"

        books_block = ", ".join(user_book_titles[:15]) if user_book_titles else "Unknown"
        web_ctx = provided_url or active_web_url or "None"

        prompt = (
            "You are the Supervisor router for Bookophilic, an AI personal reading and study assistant.\n"
            "Classify the user's intent into ONE route:\n"
            "- library_rag: Questions about the user's own books, uploaded PDFs, notes, highlights, or flashcards, or comparing books in their library.\n"
            "- web_rag: Questions referencing a provided or active web article/URL that has been added to their reading context.\n"
            "- web_search: Questions explicitly asking to search the web or clearly about external/recent book news, author biographies, or general literary facts outside their personal library.\n"
            "- flashcards: Requests to generate or create new flashcards (optionally after retrieving topic info from their library).\n"
            "- study_review: Requests about due flashcards, SM-2 spaced repetition reviews, weak topics, or study schedule.\n"
            "- recommend_books: Requests for book recommendations or what to read next.\n"
            "- mentor: Requests asking for philosophical advice, coaching, or a reply in the persona of their mentor.\n"
            "- general: Broad reading/study methodology questions not requiring library lookup or web search.\n\n"
            "Also determine:\n"
            "- is_comparison: true if the user is comparing two or more books/topics across books.\n"
            "- sub_queries: if is_comparison is true, split the question into 2-4 focused sub-queries (one per book/concept).\n"
            "- chain_flashcards: true if the user asks to retrieve/summarize from their library AND turn it into flashcards.\n\n"
            f"Active Mentor: {mentor or 'Socrates'}\n"
            f"Active or Provided Web URL: {web_ctx}\n"
            f"User's Library Book Titles: {books_block}\n"
            f"Recent Chat History:\n{history_block}\n\n"
            f"Current User Query: {query}"
        )

        parsed = self.llm.generate_json(prompt, schema_hint=SUPERVISOR_SCHEMA_HINT)
        if not isinstance(parsed, dict) or not parsed.get("route"):
            # Safe fallback per spec: fall back to library_rag if classification fails
            if provided_url:
                return {
                    "route": "web_rag",
                    "is_comparison": False,
                    "sub_queries": [],
                    "chain_flashcards": False,
                    "reason": "Classification failed; routing to web_rag because a URL was provided.",
                }
            return {
                "route": "library_rag",
                "is_comparison": False,
                "sub_queries": [],
                "chain_flashcards": False,
                "reason": "Classification failed; falling back to library_rag.",
            }

        route = str(parsed.get("route", "library_rag")).strip().lower()
        if route not in VALID_ROUTES:
            route = "library_rag"

        # If user explicitly supplied a URL in this turn and classifier defaulted to library_rag ambiguously,
        # keep web_rag when no book_id was targeted and active URL matches query context? Respect LLM choice if valid,
        # unless route == "web_rag" without any web source.
        if route == "web_rag" and not (provided_url or active_web_url):
            route = "library_rag"

        raw_subs = parsed.get("sub_queries") or []
        sub_queries = [str(s).strip() for s in raw_subs if str(s).strip()][:4]

        return {
            "route": route,
            "is_comparison": bool(parsed.get("is_comparison", False)),
            "sub_queries": sub_queries if parsed.get("is_comparison") else [],
            "chain_flashcards": bool(parsed.get("chain_flashcards", False)),
            "reason": str(parsed.get("reason") or f"Routed to {route} by intent."),
        }
