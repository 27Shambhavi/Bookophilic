"""Web search fallback tool using Tavily (if configured) or DuckDuckGo."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import requests

from agentic_rag.config_loader import get_settings

logger = logging.getLogger(__name__)


class WebSearchTool:
    """Searches the web for book/reading context when personal library lacks answers."""

    def __init__(self, tavily_api_key: Optional[str] = None):
        settings = get_settings()
        self.tavily_api_key = (
            tavily_api_key if tavily_api_key is not None else (settings.TAVILY_API_KEY or "")
        ).strip()

    def search(self, query: str, max_results: int = 5) -> List[Dict[str, str]]:
        if not query or not query.strip():
            return []

        if self.tavily_api_key:
            try:
                return self._search_tavily(query, max_results=max_results)
            except Exception as exc:
                logger.warning("Tavily search failed (%s); falling back to DuckDuckGo.", exc)

        return self._search_duckduckgo(query, max_results=max_results)

    def _search_tavily(self, query: str, max_results: int = 5) -> List[Dict[str, str]]:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={
                "api_key": self.tavily_api_key,
                "query": query,
                "search_depth": "basic",
                "max_results": max_results,
            },
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        results: List[Dict[str, str]] = []
        for item in data.get("results", [])[:max_results]:
            results.append(
                {
                    "title": str(item.get("title") or item.get("url") or "Web Result"),
                    "url": str(item.get("url") or ""),
                    "snippet": str(item.get("content") or ""),
                }
            )
        return results

    def _search_duckduckgo(self, query: str, max_results: int = 5) -> List[Dict[str, str]]:
        try:
            try:
                from duckduckgo_search import DDGS
            except ImportError:
                from ddgs import DDGS

            results: List[Dict[str, str]] = []
            with DDGS() as ddgs:
                for item in ddgs.text(query, max_results=max_results):
                    results.append(
                        {
                            "title": str(item.get("title") or item.get("href") or "Web Result"),
                            "url": str(item.get("href") or item.get("link") or ""),
                            "snippet": str(item.get("body") or item.get("snippet") or ""),
                        }
                    )
            return results[:max_results]
        except Exception as exc:
            logger.warning("DuckDuckGo search failed gracefully: %s", exc)
            return []
