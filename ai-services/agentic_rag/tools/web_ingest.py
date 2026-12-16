"""Web RAG ingestion & retrieval tool with strict SSRF protection."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from agentic_rag.embeddings import EmbeddingService, get_embedding_service
from agentic_rag.vector_store import SimpleVectorStoreBackend, VectorStore

MAX_PAGE_BYTES = 2 * 1024 * 1024  # 2 MB cap
REQUEST_TIMEOUT = 10
MAX_REDIRECTS = 5

BLOCKED_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]


class SSRFBlockedError(ValueError):
    """Raised when a URL points to a disallowed or private/local network target."""


def _is_disallowed_ip(ip_str: str) -> bool:
    ip_obj = ipaddress.ip_address(ip_str)
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return True
    for net in BLOCKED_NETWORKS:
        if ip_obj.version == net.version and ip_obj in net:
            return True
    return False


def validate_and_normalize_url(url: str, resolver=None) -> str:
    """Validate URL scheme/host and block private/local IPs to prevent SSRF."""
    if not url or not isinstance(url, str):
        raise ValueError("URL cannot be empty.")
    raw = url.strip()
    parsed = urlparse(raw)

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise SSRFBlockedError("Only http and https URLs are allowed.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise ValueError("URL must include a valid hostname.")

    if hostname in ("localhost", "localhost.localdomain", "metadata.google.internal") or hostname.endswith(
        (".localhost", ".local", ".internal")
    ):
        raise SSRFBlockedError(f"Blocked local or internal hostname: {hostname}")

    # Check if hostname is an IP literal
    is_ip_literal = False
    try:
        ipaddress.ip_address(hostname)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False

    if is_ip_literal:
        if _is_disallowed_ip(hostname):
            raise SSRFBlockedError(f"Blocked private or local IP address: {hostname}")
    else:
        resolve_fn = resolver or socket.getaddrinfo
        port = parsed.port or (443 if scheme == "https" else 80)
        try:
            addr_info = resolve_fn(hostname, port, type=socket.SOCK_STREAM)
        except Exception as exc:
            raise ValueError(f"Could not resolve hostname '{hostname}': {exc}") from exc

        if not addr_info:
            raise ValueError(f"Hostname '{hostname}' did not resolve to any address.")

        for entry in addr_info:
            resolved_ip = entry[4][0]
            # Strip IPv6 zone index if present (e.g. fe80::1%eth0)
            resolved_ip = resolved_ip.split("%")[0]
            if _is_disallowed_ip(resolved_ip):
                raise SSRFBlockedError(
                    f"Blocked URL '{hostname}' resolving to private/local IP {resolved_ip}."
                )

    # Normalize URL (strip fragment, lowercase scheme/netloc host)
    netloc = hostname
    if ":" in hostname:  # IPv6 literal
        netloc = f"[{hostname}]"
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"

    normalized = urlunparse(
        (scheme, netloc, parsed.path or "/", parsed.params, parsed.query, "")
    )
    return normalized


def _chunk_text(text: str, chunk_size: int = 1000, overlap: int = 150) -> List[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]
    chunks: List[str] = []
    start = 0
    step = max(100, chunk_size - overlap)
    while start < len(clean):
        end = start + chunk_size
        piece = clean[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(clean):
            break
        start += step
    return chunks


class WebIngestTool:
    """Ingests safe web pages for Web RAG scoped strictly to user_id."""

    def __init__(
        self,
        vector_store: Optional[VectorStore] = None,
        embedder: Optional[EmbeddingService] = None,
        state_filepath: Optional[str] = None,
        http_get=None,
        resolver=None,
    ):
        self.vector_store = vector_store or SimpleVectorStoreBackend()
        self.embedder = embedder or get_embedding_service()
        self._http_get = http_get or requests.get
        self._resolver = resolver
        if state_filepath is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
            self.state_filepath = os.path.join(base_dir, "dataset", "embeddings", "active_web_sources.json")
        else:
            self.state_filepath = state_filepath

    def _load_active_map(self) -> Dict[str, str]:
        if os.path.exists(self.state_filepath):
            try:
                with open(self.state_filepath, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def _save_active_map(self, data: Dict[str, str]) -> None:
        os.makedirs(os.path.dirname(self.state_filepath), exist_ok=True)
        try:
            with open(self.state_filepath, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception:
            pass

    def get_active_web_source(self, user_id: int) -> Optional[str]:
        return self._load_active_map().get(str(user_id))

    def set_active_web_source(self, user_id: int, url: Optional[str]) -> None:
        data = self._load_active_map()
        if url:
            data[str(user_id)] = url
        else:
            data.pop(str(user_id), None)
        self._save_active_map(data)

    @staticmethod
    def _doc_id_for_url(user_id: int, norm_url: str) -> str:
        digest = hashlib.sha256(norm_url.encode("utf-8")).hexdigest()[:16]
        return f"web_u{user_id}_{digest}"

    def _fetch_safe_html(self, norm_url: str) -> tuple[str, str]:
        current_url = norm_url
        headers = {"User-Agent": "Bookophilic-Reader/1.0 (+reading-assistant)"}

        for _ in range(MAX_REDIRECTS + 1):
            resp = self._http_get(
                current_url,
                timeout=REQUEST_TIMEOUT,
                headers=headers,
                allow_redirects=False,
                stream=True,
            )
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("Location")
                if not loc:
                    raise ValueError("Redirect response missing Location header.")
                next_raw = urljoin(current_url, loc)
                current_url = validate_and_normalize_url(next_raw, resolver=self._resolver)
                continue

            resp.raise_for_status()
            content_length = resp.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_PAGE_BYTES:
                raise ValueError(f"Page exceeds maximum allowed size ({MAX_PAGE_BYTES} bytes).")

            chunks: List[bytes] = []
            total = 0
            for part in resp.iter_content(chunk_size=16384):
                if part:
                    total += len(part)
                    if total > MAX_PAGE_BYTES:
                        raise ValueError(f"Page exceeded maximum allowed size ({MAX_PAGE_BYTES} bytes).")
                    chunks.append(part)
            raw_bytes = b"".join(chunks)
            encoding = resp.encoding or "utf-8"
            return current_url, raw_bytes.decode(encoding, errors="replace")

        raise ValueError("Too many redirects while fetching URL.")

    def ingest_url(self, user_id: int, url: str) -> Dict[str, Any]:
        """Validate, fetch, clean, chunk, embed, and index a URL for user_id."""
        norm_url = validate_and_normalize_url(url, resolver=self._resolver)
        existing = self.vector_store.filter_by_metadata(
            {"user_id": user_id, "type": "web", "url": norm_url}
        )
        if existing:
            first_meta = existing[0].get("metadata", {})
            self.set_active_web_source(user_id, norm_url)
            return {
                "doc_id": first_meta.get("doc_id") or self._doc_id_for_url(user_id, norm_url),
                "url": norm_url,
                "title": first_meta.get("title") or norm_url,
                "chunks_indexed": len(existing),
                "already_indexed": True,
            }

        final_url, html = self._fetch_safe_html(norm_url)
        soup = BeautifulSoup(html, "html.parser")
        title = (soup.title.string.strip() if soup.title and soup.title.string else "") or final_url

        for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
            tag.decompose()

        body_text = soup.get_text(separator=" ", strip=True)
        chunks = _chunk_text(body_text, chunk_size=1000, overlap=150)
        if not chunks:
            raise ValueError("No readable text content found at the provided URL.")

        doc_id = self._doc_id_for_url(user_id, norm_url)
        vectors = self.embedder.embed_batch(chunks)
        now_iso = datetime.utcnow().isoformat()

        records = []
        for idx, (chunk_text, vec) in enumerate(zip(chunks, vectors)):
            records.append(
                {
                    "id": f"{doc_id}_chunk_{idx}",
                    "vector": vec,
                    "embedding_model": self.embedder.active_model_id,
                    "metadata": {
                        "user_id": user_id,
                        "type": "web",
                        "url": norm_url,
                        "final_url": final_url,
                        "title": title,
                        "doc_id": doc_id,
                        "chunk_index": idx,
                        "text": chunk_text,
                        "created_at": now_iso,
                    },
                }
            )
        self.vector_store.add_batch(records)
        self.set_active_web_source(user_id, norm_url)

        return {
            "doc_id": doc_id,
            "url": norm_url,
            "title": title,
            "chunks_indexed": len(records),
            "already_indexed": False,
        }

    def search_web_docs(
        self,
        user_id: int,
        query: str,
        url: Optional[str] = None,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        if not query or not query.strip():
            return []
        filters: Dict[str, Any] = {"user_id": user_id, "type": "web"}
        if url:
            filters["url"] = validate_and_normalize_url(url, resolver=self._resolver)
        else:
            active = self.get_active_web_source(user_id)
            if active:
                filters["url"] = active

        query_vec = self.embedder.embed_text(query)
        hits = self.vector_store.search(
            query_vector=query_vec,
            top_k=top_k,
            filters=filters,
            embedding_model=self.embedder.active_model_id,
        )
        # If active URL filter returned nothing, try all user's web sources
        if not hits and "url" in filters and not url:
            hits = self.vector_store.search(
                query_vector=query_vec,
                top_k=top_k,
                filters={"user_id": user_id, "type": "web"},
                embedding_model=self.embedder.active_model_id,
            )

        results: List[Dict[str, Any]] = []
        for h in hits:
            meta = h.get("metadata", {})
            if meta.get("user_id") != user_id:
                continue
            results.append(
                {
                    "doc_id": meta.get("doc_id") or h["id"],
                    "url": meta.get("url", ""),
                    "title": meta.get("title", meta.get("url", "Web Source")),
                    "chunk_index": meta.get("chunk_index", 0),
                    "text": meta.get("text", ""),
                    "score": round(float(h["score"]), 4),
                    "source_type": "web",
                }
            )
        return results

    def list_web_sources(self, user_id: int) -> List[Dict[str, Any]]:
        records = self.vector_store.filter_by_metadata({"user_id": user_id, "type": "web"})
        active_url = self.get_active_web_source(user_id)
        grouped: Dict[str, Dict[str, Any]] = {}
        for rec in records:
            meta = rec.get("metadata", {})
            doc_id = meta.get("doc_id")
            if not doc_id:
                continue
            if doc_id not in grouped:
                url = meta.get("url", "")
                grouped[doc_id] = {
                    "doc_id": doc_id,
                    "url": url,
                    "title": meta.get("title", url),
                    "chunks_count": 0,
                    "created_at": meta.get("created_at"),
                    "is_active": url == active_url,
                }
            grouped[doc_id]["chunks_count"] += 1
        return list(grouped.values())

    def delete_web_source(self, user_id: int, doc_id: str) -> int:
        matches = self.vector_store.filter_by_metadata(
            {"user_id": user_id, "type": "web", "doc_id": doc_id}
        )
        removed_urls = {m.get("metadata", {}).get("url") for m in matches}
        deleted = 0
        if hasattr(self.vector_store, "delete_by_metadata"):
            deleted = self.vector_store.delete_by_metadata(
                {"user_id": user_id, "type": "web", "doc_id": doc_id}
            )
        else:
            for m in matches:
                self.vector_store.delete(m["id"])
                deleted += 1

        active_url = self.get_active_web_source(user_id)
        if active_url and active_url in removed_urls:
            self.set_active_web_source(user_id, None)
        return deleted
