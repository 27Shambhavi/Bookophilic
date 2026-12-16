"""LangGraph node implementations for Bookophilic Agentic RAG."""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from agentic_rag.config_loader import get_settings
from agentic_rag.graph.state import AgentState
from agentic_rag.graph.supervisor import SupervisorRouter
from agentic_rag.llm_client import GeminiFailoverClient
from agentic_rag.tools.action_tools import ActionTools
from agentic_rag.tools.library_search import LibrarySearchTool
from agentic_rag.tools.web_ingest import WebIngestTool
from agentic_rag.tools.web_search import WebSearchTool

GRADER_SCHEMA = """{
  "relevant": true,
  "reason": "short 1-sentence reason explaining whether the context answers the query"
}"""

VERIFY_SCHEMA = """{
  "supported": true,
  "unsupported_claims": [],
  "verified_answer": "cleaned answer containing only claims supported by the provided context"
}"""


def _append_trace(
    trace: List[Dict[str, Any]],
    node: str,
    action: str,
    start_ts: float,
    details: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    entry: Dict[str, Any] = {
        "node": node,
        "action": action,
        "duration_ms": round((time.perf_counter() - start_ts) * 1000.0, 2),
    }
    if details:
        entry["details"] = details
    return [*trace, entry]


class AgentNodeToolbox:
    """Container of tools and dependencies injected into LangGraph nodes."""

    def __init__(
        self,
        db: Any = None,
        llm_client: Optional[GeminiFailoverClient] = None,
        library_tool: Optional[LibrarySearchTool] = None,
        web_ingest_tool: Optional[WebIngestTool] = None,
        web_search_tool: Optional[WebSearchTool] = None,
        supervisor: Optional[SupervisorRouter] = None,
        relevance_threshold: Optional[float] = None,
        max_retries: Optional[int] = None,
    ):
        settings = get_settings()
        self.db = db
        self.llm = llm_client or GeminiFailoverClient()
        self.library_tool = library_tool or LibrarySearchTool()
        self.web_ingest_tool = web_ingest_tool or WebIngestTool(
            vector_store=self.library_tool.vector_store,
            embedder=self.library_tool.embedder,
        )
        self.web_search_tool = web_search_tool or WebSearchTool()
        self.supervisor = supervisor or SupervisorRouter(llm_client=self.llm)
        self.relevance_threshold = float(
            relevance_threshold if relevance_threshold is not None else settings.RELEVANCE_THRESHOLD
        )
        self.max_retries = int(
            max_retries if max_retries is not None else settings.AGENT_MAX_RETRIES
        )

    def _get_user_books(self, user_id: int) -> List[Any]:
        if self.db is None:
            return []
        try:
            from app.models.book_model import Book

            return self.db.query(Book).filter(Book.user_id == user_id).all()
        except Exception:
            return []

    def ingest_url_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        user_id = state["user_id"]
        url = (state.get("url") or "").strip()
        active_web_url = self.web_ingest_tool.get_active_web_source(user_id)

        if not url:
            trace = _append_trace(trace, "ingest_url", "No URL supplied; skipped", t0)
            return {"active_web_url": active_web_url, "trace": trace}

        tool_outputs = dict(state.get("tool_outputs") or {})
        try:
            res = self.web_ingest_tool.ingest_url(user_id=user_id, url=url)
            tool_outputs["web_ingest"] = res
            active_web_url = res["url"]
            action = f"Ingested URL ({res['chunks_indexed']} chunks)"
        except Exception as exc:
            tool_outputs["web_ingest_error"] = str(exc)
            action = f"URL ingest failed: {exc}"

        trace = _append_trace(trace, "ingest_url", action, t0)
        return {
            "active_web_url": active_web_url,
            "tool_outputs": tool_outputs,
            "trace": trace,
        }

    def supervisor_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        user_id = state["user_id"]
        books = self._get_user_books(user_id)
        book_titles = [b.title for b in books]

        decision = self.supervisor.classify(
            query=state["query"],
            chat_history=state.get("chat_history"),
            active_web_url=state.get("active_web_url"),
            provided_url=state.get("url"),
            mentor=state.get("mentor"),
            user_book_titles=book_titles,
        )
        route = decision["route"]
        trace = _append_trace(
            trace,
            "supervisor",
            f"Routed to '{route}' ({decision.get('reason', '')})",
            t0,
            details={"route": route, "sub_queries": decision.get("sub_queries", [])},
        )
        return {
            "route": route,
            "sub_queries": decision.get("sub_queries", []),
            "chain_flashcards": decision.get("chain_flashcards", False),
            "retry_count": int(state.get("retry_count") or 0),
            "used_fallback": False,
            "provider_used": self.llm.last_provider,
            "trace": trace,
        }

    def library_retrieve_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        user_id = state["user_id"]
        base_book_id = state.get("book_id")
        base_book_ids = state.get("book_ids") or ([base_book_id] if base_book_id else None)
        sub_queries = state.get("sub_queries") or []
        effective_query = (state.get("rewritten_query") or state["query"]).strip()

        merged: Dict[str, Dict[str, Any]] = {}

        if sub_queries and not state.get("rewritten_query"):
            # Query decomposition across books
            user_books = self._get_user_books(user_id)
            for sq in sub_queries:
                q_text = sq["query"] if isinstance(sq, dict) else str(sq)
                matched_ids = base_book_ids
                if not matched_ids and user_books:
                    q_lower = q_text.lower()
                    found = [b.id for b in user_books if b.title.lower() in q_lower]
                    if found:
                        matched_ids = found
                hits = self.library_tool.search(
                    db=self.db,
                    user_id=user_id,
                    query=q_text,
                    book_ids=matched_ids,
                    top_k=3,
                )
                for h in hits:
                    doc_id = h["doc_id"]
                    if doc_id not in merged or h["score"] > merged[doc_id]["score"]:
                        merged[doc_id] = h
            chunks = sorted(merged.values(), key=lambda x: x["score"], reverse=True)[:8]
            action = f"Decomposed into {len(sub_queries)} sub-queries; retrieved {len(chunks)} chunks"
        else:
            chunks = self.library_tool.search(
                db=self.db,
                user_id=user_id,
                query=effective_query,
                book_ids=base_book_ids,
                top_k=5,
            )
            action = f"Retrieved {len(chunks)} library chunks for query"

        top_score = chunks[0]["score"] if chunks else 0.0
        trace = _append_trace(
            trace,
            "library_retrieve",
            action,
            t0,
            details={"count": len(chunks), "top_score": top_score, "query_used": effective_query},
        )
        return {"retrieved_chunks": chunks, "trace": trace}

    def grade_relevance_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        chunks = state.get("retrieved_chunks") or []
        query = state["query"]

        if not chunks:
            trace = _append_trace(trace, "grade_relevance", "No chunks found (weak)", t0)
            return {"is_relevant": False, "relevance_reason": "No chunks retrieved.", "trace": trace}

        max_score = max(float(c.get("score", 0.0)) for c in chunks)
        if max_score < self.relevance_threshold:
            reason = f"Top similarity {max_score:.3f} below threshold {self.relevance_threshold:.3f}"
            trace = _append_trace(trace, "grade_relevance", f"Rejected: {reason}", t0)
            return {"is_relevant": False, "relevance_reason": reason, "trace": trace}

        # LLM relevance grader
        snippets = "\n".join(
            f"[{i+1}] ({c.get('book_title', 'Book')}, score={c.get('score')}): {c.get('text', '')[:300]}"
            for i, c in enumerate(chunks[:4])
        )
        prompt = (
            "Assess whether the retrieved personal library snippets contain enough relevant information "
            "to meaningfully answer the user's question (not merely coincidental keyword overlap).\n\n"
            f"User Question: {query}\n\nRetrieved Snippets:\n{snippets}"
        )
        graded = self.llm.generate_json(prompt, schema_hint=GRADER_SCHEMA)
        if isinstance(graded, dict) and "relevant" in graded:
            is_rel = bool(graded["relevant"])
            reason = str(graded.get("reason") or ("Relevant" if is_rel else "Insufficient match"))
        else:
            # If LLM is unavailable, trust threshold check
            is_rel = max_score >= self.relevance_threshold
            reason = f"Threshold-based grading (score={max_score:.3f})"

        trace = _append_trace(
            trace,
            "grade_relevance",
            f"Relevant={is_rel}: {reason}",
            t0,
            details={"is_relevant": is_rel, "max_score": max_score},
        )
        return {"is_relevant": is_rel, "relevance_reason": reason, "trace": trace}

    def rewrite_query_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        retry_count = int(state.get("retry_count") or 0) + 1
        prev_q = state.get("rewritten_query") or state["query"]

        prompt = (
            "Rewrite this reading/library search query to maximize semantic retrieval from book excerpts, "
            "notes, and flashcards. Expand key concepts or synonyms cleanly. Return ONLY the rewritten query text.\n\n"
            f"Original Question: {state['query']}\nPrevious Search Query: {prev_q}"
        )
        meta = self.llm.generate_with_meta(prompt)
        new_query = meta["text"].strip() if meta.get("ok") and meta.get("text") else prev_q
        new_query = new_query.splitlines()[0].strip(' "\'')

        trace = _append_trace(
            trace,
            "rewrite_query",
            f"Retry #{retry_count}: rewrote query",
            t0,
            details={"rewritten_query": new_query},
        )
        return {"rewritten_query": new_query, "retry_count": retry_count, "trace": trace}

    def web_rag_retrieve_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        user_id = state["user_id"]
        target_url = state.get("url") or state.get("active_web_url")

        hits = self.web_ingest_tool.search_web_docs(
            user_id=user_id,
            query=state["query"],
            url=target_url,
            top_k=5,
        )
        # Filter out low-similarity web hits if threshold applies
        good_hits = [h for h in hits if float(h.get("score", 0.0)) >= max(0.2, self.relevance_threshold - 0.1)]
        if not good_hits and hits:
            good_hits = hits[:3]

        trace = _append_trace(
            trace,
            "web_rag_retrieve",
            f"Retrieved {len(good_hits)} web page chunks",
            t0,
            details={"url": target_url, "count": len(good_hits)},
        )
        return {"web_context": good_hits, "trace": trace}

    def web_search_node(self, state: AgentState, fallback: bool = False) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        results = self.web_search_tool.search(state["query"], max_results=5)
        web_items = [
            {
                "source_type": "web_search",
                "title": r.get("title", "Web Result"),
                "url": r.get("url", ""),
                "text": r.get("snippet", ""),
                "score": 1.0,
            }
            for r in results
        ]
        node_name = "web_search_fallback" if fallback else "web_search"
        action = (
            f"Library weak after retries; web search fallback returned {len(web_items)} results"
            if fallback
            else f"Web search returned {len(web_items)} results"
        )
        trace = _append_trace(trace, node_name, action, t0, details={"count": len(web_items)})
        return {
            "web_context": web_items,
            "used_fallback": fallback,
            "trace": trace,
        }

    def flashcards_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        user_id = state["user_id"]
        book_id = state.get("book_id")
        query = state["query"]

        count_match = re.search(r"\b(\d{1,2})\b", query)
        count = int(count_match.group(1)) if count_match else 4
        count = max(1, min(10, count))

        retrieved_text = None
        if book_id is None:
            hits = self.library_tool.search(db=self.db, user_id=user_id, query=query, top_k=4)
            if hits:
                book_id = hits[0].get("book_id")
                retrieved_text = "\n\n".join(h["text"] for h in hits if h.get("text"))

        result = ActionTools.generate_flashcards(
            db=self.db,
            user_id=user_id,
            book_id=book_id,
            text=retrieved_text,
            count=count,
        )
        tool_outputs = dict(state.get("tool_outputs") or {})
        tool_outputs["flashcards"] = result

        if result.get("ok"):
            cards = result["cards"]
            lines = [f"Created and saved **{len(cards)}** flashcards for **{result['book_title']}** into your SM-2 Study Room:"]
            for idx, c in enumerate(cards, 1):
                lines.append(f"{idx}. **Q:** {c['question']}\n   **A:** {c['answer']}")
            answer = "\n".join(lines)
            sources = [
                {
                    "source_type": "flashcards",
                    "title": result["book_title"],
                    "book_id": result["book_id"],
                    "page_number": None,
                }
            ]
        else:
            answer = result.get("error", "Could not generate flashcards.")
            sources = []

        trace = _append_trace(trace, "flashcards", f"Generated {result.get('count', 0)} flashcards", t0)
        return {
            "final_answer": answer,
            "tool_outputs": tool_outputs,
            "sources": sources,
            "provider_used": "flashcard_service",
            "trace": trace,
        }

    def study_review_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        data = ActionTools.get_due_reviews_and_weak_topics(self.db, state["user_id"])
        tool_outputs = dict(state.get("tool_outputs") or {})
        tool_outputs["study_review"] = data

        stats = data.get("stats", {})
        due = data.get("due_cards", [])
        weak = data.get("weak_topics", [])

        summary_prompt = (
            "You are Bookophilic's SM-2 study coach. Summarize the user's spaced repetition review status "
            "concisely and highlight due cards and weak topics to focus on.\n\n"
            f"Stats: {stats}\nDue Cards (sample): {due[:5]}\nWeak Topics (low ease factor / unreviewed): {weak[:5]}\n"
            f"User Question: {state['query']}"
        )
        meta = self.llm.generate_with_meta(summary_prompt)
        if meta.get("ok"):
            answer = meta["text"]
            provider = meta["provider_used"]
        else:
            answer = (
                f"You have **{stats.get('due_cards', 0)}** due flashcards out of **{stats.get('total_cards', 0)}** total "
                f"(reviewed today: {stats.get('reviewed_today', 0)}). "
                + (
                    f"Weakest cards to revisit: " + "; ".join(f"{w['book_title']}: {w['question']}" for w in weak[:3])
                    if weak
                    else "All reviewed cards currently have healthy ease factors."
                )
            )
            provider = "sm2_service"

        trace = _append_trace(trace, "study_review", f"Checked SM-2 schedule ({stats.get('due_cards', 0)} due)", t0)
        return {
            "final_answer": answer,
            "tool_outputs": tool_outputs,
            "sources": [],
            "provider_used": provider,
            "trace": trace,
        }

    def recommend_books_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        data = ActionTools.recommend_books(self.db, state["user_id"], count=5)
        tool_outputs = dict(state.get("tool_outputs") or {})
        tool_outputs["recommendations"] = data

        recs = data.get("recommendations", [])
        if recs:
            lines = ["Here are your personalized Bookophilic matches:"]
            for idx, r in enumerate(recs, 1):
                pct = round(r["score"] * 100)
                lines.append(f"{idx}. **{r['title']}** by {r['author']} ({pct}% match) — {r['reason']}")
            answer = "\n".join(lines)
        else:
            answer = "Add a few books or select preferred genres in Settings so I can compute personalized book matches."

        trace = _append_trace(trace, "recommend_books", f"Generated {len(recs)} recommendations", t0)
        return {
            "final_answer": answer,
            "tool_outputs": tool_outputs,
            "sources": [],
            "provider_used": "recommendation_service",
            "trace": trace,
        }

    def mentor_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        mentor = state.get("mentor") or "Socrates"
        res = ActionTools.mentor_reply(
            mentor_name=mentor,
            question=state["query"],
            db=self.db,
            user_id=state["user_id"],
            llm_client=self.llm,
        )
        tool_outputs = dict(state.get("tool_outputs") or {})
        tool_outputs["mentor"] = res

        trace = _append_trace(trace, "mentor", f"Replied as mentor '{mentor}'", t0)
        return {
            "final_answer": res.get("reply", ""),
            "tool_outputs": tool_outputs,
            "sources": [],
            "provider_used": res.get("provider_used", self.llm.last_provider),
            "trace": trace,
        }

    def general_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        system = (
            "You are Bookophilic's reading companion. Answer questions related to reading, studying, "
            "literature, comprehension, and learning clearly and concisely."
        )
        meta = self.llm.generate_with_meta(state["query"], system=system)
        trace = _append_trace(trace, "general", "Answered general reading question", t0)
        return {
            "final_answer": meta["text"],
            "sources": [],
            "provider_used": meta.get("provider_used", "none"),
            "trace": trace,
        }

    def synthesize_and_verify_node(self, state: AgentState) -> Dict[str, Any]:
        t0 = time.perf_counter()
        trace = list(state.get("trace") or [])
        route = state.get("route", "library_rag")
        used_fallback = bool(state.get("used_fallback", False))
        chunks = state.get("retrieved_chunks") or []
        web_items = state.get("web_context") or []

        context_parts: List[str] = []
        sources: List[Dict[str, Any]] = []

        if not used_fallback and chunks:
            for idx, c in enumerate(chunks, 1):
                page = c.get("page_number")
                page_label = f"Page {page}" if page else f"Chunk {c.get('chunk_index', 0) + 1}"
                context_parts.append(
                    f"[Library {idx}: {c.get('book_title', 'Book')} ({page_label}, {c.get('source_type')})]\n{c.get('text', '')}"
                )
                sources.append(
                    {
                        "source_type": c.get("source_type", "library"),
                        "title": c.get("book_title", "Library Item"),
                        "book_id": c.get("book_id"),
                        "page_number": page,
                        "chunk_index": c.get("chunk_index", 0),
                        "snippet": (c.get("text", "")[:160] + "...") if len(c.get("text", "")) > 160 else c.get("text", ""),
                        "score": c.get("score"),
                    }
                )

        if web_items:
            for idx, w in enumerate(web_items, 1):
                context_parts.append(
                    f"[Web {idx}: {w.get('title', 'Web')} ({w.get('url', '')})]\n{w.get('text', '')}"
                )
                sources.append(
                    {
                        "source_type": w.get("source_type", "web"),
                        "title": w.get("title", "Web Source"),
                        "url": w.get("url", ""),
                        "chunk_index": w.get("chunk_index"),
                        "snippet": (w.get("text", "")[:160] + "...") if len(w.get("text", "")) > 160 else w.get("text", ""),
                        "score": w.get("score"),
                    }
                )

        context_block = "\n\n".join(context_parts)

        if not context_block.strip():
            answer = (
                "Not found in your library, and no web context was available to answer this question right now."
                if route == "library_rag"
                else "No relevant context could be retrieved to answer this question."
            )
            trace = _append_trace(trace, "synthesize_and_verify", "No context available", t0)
            return {
                "final_answer": answer,
                "sources": [],
                "provider_used": "none",
                "trace": trace,
            }

        fallback_instruction = (
            "IMPORTANT: The information was NOT found in the user's personal library. "
            "Start your response by clearly stating 'Not found in your library.' before summarizing what was found from the web.\n"
            if (route == "library_rag" and used_fallback)
            else ""
        )

        synth_prompt = (
            "You are Bookophilic's grounded reading assistant.\n"
            f"{fallback_instruction}"
            "Answer the user's question strictly using the provided Context. "
            "Cite sources inline (e.g., book title & page, or web title). "
            "Do not invent facts not present in the context.\n\n"
            f"Context:\n{context_block}\n\nUser Question: {state['query']}"
        )
        meta = self.llm.generate_with_meta(synth_prompt)
        draft_answer = meta["text"]
        provider = meta.get("provider_used", "none")

        # Verify claims against context when LLM succeeded
        if meta.get("ok") and context_block.strip():
            verify_prompt = (
                "Check whether every factual claim in the Draft Answer is directly supported by the Context. "
                "Remove or soften any unsupported claims so the answer remains strictly grounded.\n\n"
                f"Context:\n{context_block}\n\nDraft Answer:\n{draft_answer}"
            )
            ver = self.llm.generate_json(verify_prompt, schema_hint=VERIFY_SCHEMA)
            if isinstance(ver, dict) and ver.get("supported") is False:
                cleaned = str(ver.get("verified_answer") or "").strip()
                if cleaned:
                    draft_answer = cleaned
                elif ver.get("unsupported_claims"):
                    draft_answer += "\n\n*(Note: Some details could not be directly verified from retrieved sources.)*"

        if route == "library_rag" and used_fallback and "not found in your library" not in draft_answer.lower():
            draft_answer = f"Not found in your library. Based on web search:\n\n{draft_answer}"

        # Optional tool chaining: retrieve -> generate_flashcards -> save into SM-2
        tool_outputs = dict(state.get("tool_outputs") or {})
        if state.get("chain_flashcards") and chunks:
            target_book_id = state.get("book_id") or chunks[0].get("book_id")
            combined_ctx = "\n\n".join(c.get("text", "") for c in chunks[:4])
            fc_res = ActionTools.generate_flashcards(
                db=self.db,
                user_id=state["user_id"],
                book_id=target_book_id,
                text=combined_ctx,
                count=3,
            )
            tool_outputs["chained_flashcards"] = fc_res
            if fc_res.get("ok"):
                draft_answer += (
                    f"\n\n---\nSaved **{fc_res['count']}** flashcards from this retrieved context "
                    f"for **{fc_res['book_title']}** into your SM-2 Study Room."
                )

        trace = _append_trace(
            trace,
            "synthesize_and_verify",
            f"Synthesized & verified answer ({len(sources)} sources, fallback={used_fallback})",
            t0,
            details={"provider_used": provider, "used_fallback": used_fallback},
        )
        return {
            "final_answer": draft_answer,
            "sources": sources,
            "tool_outputs": tool_outputs,
            "provider_used": provider,
            "trace": trace,
        }
