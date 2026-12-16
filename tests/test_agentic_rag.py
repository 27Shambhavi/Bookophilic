import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT_DIR, "backend")
AI_SERVICES_DIR = os.path.join(ROOT_DIR, "ai-services")
for p in (AI_SERVICES_DIR, BACKEND_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from agentic_rag.embeddings import EmbeddingService
from agentic_rag.graph.graph import run_agentic_rag
from agentic_rag.graph.nodes import AgentNodeToolbox
from agentic_rag.graph.supervisor import SupervisorRouter
from agentic_rag.llm_client import GeminiFailoverClient
from agentic_rag.reindex import backup_vector_file
from agentic_rag.tools.library_search import LibrarySearchTool
from agentic_rag.tools.web_ingest import SSRFBlockedError, WebIngestTool, validate_and_normalize_url
from agentic_rag.tools.web_search import WebSearchTool
from agentic_rag.vector_store import SimpleVectorStoreBackend
from embeddings.vector_store import SimpleVectorStore


def _deterministic_embed(texts):
    """Lightweight semantic-keyword + trigram embedding for offline unit tests (32-dim)."""
    vocab = [
        "stoic", "marcus", "aurelius", "control", "mind", "obstacle",
        "habit", "cue", "routine", "reward", "atomic", "clear",
        "recall", "spaced", "repetition", "memory", "flashcard",
        "focus", "deep", "work", "cal", "newport", "distraction",
        "ai", "superintelligence", "alignment", "bostrom", "web",
        "meditations", "philosophy", "python", "quantum",
    ]
    vecs = []
    for t in texts:
        low = t.lower()
        v = [1.0 if w in low else 0.0 for w in vocab]
        if sum(v) == 0.0:
            v[0] = 0.01
            v[-1] = 1.0
        norm = sum(x * x for x in v) ** 0.5
        vecs.append([x / norm for x in v])
    return vecs


class FakeGenAIClient:
    """Simulates google.genai.Client for model failover testing."""

    def __init__(self, model_behaviors):
        self.model_behaviors = model_behaviors
        self.calls = []
        self.models = self

    def generate_content(self, model, contents, config=None):
        self.calls.append(model)
        action = self.model_behaviors.get(model)
        if isinstance(action, Exception):
            raise action
        resp = MagicMock()
        resp.text = action
        return resp


class TestGeminiFailover(unittest.TestCase):
    def test_failover_from_429_to_second_model(self):
        fake = FakeGenAIClient(
            {
                "gemini-2.5-flash": RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded"),
                "gemini-2.5-flash-lite": "Answered by flash-lite",
            }
        )
        client = GeminiFailoverClient(
            api_key="AIzaFakeKey12345",
            models=["gemini-2.5-flash", "gemini-2.5-flash-lite"],
            ollama_base_url="",
            genai_client=fake,
        )
        out = client.generate("Summarize Meditations")
        self.assertEqual(out, "Answered by flash-lite")
        self.assertEqual(fake.calls, ["gemini-2.5-flash", "gemini-2.5-flash-lite"])
        self.assertEqual(client.last_provider, "gemini:gemini-2.5-flash-lite")

    def test_fallback_to_reachable_ollama_and_skip_unreachable(self):
        fake = FakeGenAIClient(
            {
                "gemini-2.5-flash": RuntimeError("503 UNAVAILABLE"),
            }
        )
        client = GeminiFailoverClient(
            api_key="AIzaSecretKeyXYZ",
            models=["gemini-2.5-flash"],
            ollama_base_url="http://localhost:11434",
            ollama_model="llama3",
            genai_client=fake,
        )

        # Case 1: Ollama reachable
        with patch("agentic_rag.llm_client.requests.get") as m_get, patch(
            "agentic_rag.llm_client.requests.post"
        ) as m_post:
            m_get.return_value.status_code = 200
            m_post.return_value.status_code = 200
            m_post.return_value.json.return_value = {"response": "Ollama answered cleanly"}
            out = client.generate("Explain active recall")
            self.assertEqual(out, "Ollama answered cleanly")
            self.assertEqual(client.last_provider, "ollama:llama3")

        # Case 2: Ollama unreachable -> skipped silently, friendly error returned, key redacted
        fake2 = FakeGenAIClient(
            {"gemini-2.5-flash": RuntimeError("429 key AIzaSecretKeyXYZ exhausted")}
        )
        client2 = GeminiFailoverClient(
            api_key="AIzaSecretKeyXYZ",
            models=["gemini-2.5-flash"],
            ollama_base_url="http://localhost:11434",
            genai_client=fake2,
        )
        with patch("agentic_rag.llm_client.requests.get", side_effect=ConnectionError("refused")):
            out2 = client2.generate("Explain active recall")
            self.assertIn("could not reach an ai model", out2.lower())
            self.assertEqual(client2.last_provider, "none")
            self.assertNotIn("AIzaSecretKeyXYZ", client2.last_error or "")
            self.assertNotIn("AIzaSecretKeyXYZ", out2)

    def test_generate_json_retries_once_on_malformed_json(self):
        responses = ["not json at all", '```json\n{"route": "library_rag"}\n```']

        class SequentialClient:
            def __init__(self):
                self.idx = 0
                self.models = self

            def generate_content(self, model, contents, config=None):
                resp = MagicMock()
                resp.text = responses[self.idx]
                self.idx += 1
                return resp

        fake = SequentialClient()
        client = GeminiFailoverClient(
            api_key="fake",
            models=["gemini-2.5-flash"],
            ollama_base_url="",
            genai_client=fake,
        )
        parsed = client.generate_json("Classify intent", schema_hint='{"route": "str"}')
        self.assertEqual(parsed, {"route": "library_rag"})
        self.assertEqual(fake.idx, 2)


class TestVectorSafetyAndSSRF(unittest.TestCase):
    def test_different_dimensions_are_never_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            vpath = os.path.join(tmp, "vectors.json")
            raw = SimpleVectorStore(filepath=vpath)
            # Legacy 128-dim vector
            raw.add_vector("legacy_128", [0.5] * 128)
            backend = SimpleVectorStoreBackend(store=raw)
            backend.add(
                "real_32",
                [1.0] + [0.0] * 31,
                metadata={"user_id": 1, "text": "hello"},
                embedding_model="test:model",
            )
            hits = backend.search([1.0] + [0.0] * 31, top_k=5, embedding_model="test:model")
            ids = [h["id"] for h in hits]
            self.assertEqual(ids, ["real_32"])
            self.assertNotIn("legacy_128", ids)

            backup = backup_vector_file(vpath)
            self.assertTrue(os.path.exists(backup))

    def test_ssrf_blocking(self):
        blocked_urls = [
            "http://localhost/secret",
            "http://127.0.0.1:8000/api/auth/me",
            "http://10.0.0.5/internal",
            "http://172.16.0.10/admin",
            "http://192.168.1.1/router",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]:8000/",
            "file:///etc/passwd",
            "ftp://example.com/book.pdf",
        ]
        for url in blocked_urls:
            with self.assertRaises(SSRFBlockedError, msg=f"Expected SSRF block for {url}"):
                validate_and_normalize_url(url)

        # Hostname resolving to private IP must also be blocked
        def fake_private_dns(host, port, type=None):
            return [(2, 1, 6, "", ("192.168.0.50", port))]

        with self.assertRaises(SSRFBlockedError):
            validate_and_normalize_url("https://rebind.example.com/article", resolver=fake_private_dns)

        # Public DNS resolution passes and normalizes
        def fake_public_dns(host, port, type=None):
            return [(2, 1, 6, "", ("93.184.216.34", port))]

        norm = validate_and_normalize_url("HTTPS://Example.COM/meditations#section1", resolver=fake_public_dns)
        self.assertEqual(norm, "https://example.com/meditations")


class TestSupervisorUserIsolationAndAgentLoop(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        from app.database.db import Base
        import app.models.user_model
        import app.models.book_model
        import app.models.note_model
        import app.models.flashcard_model
        import app.models.reading_tracker_model

        Base.metadata.create_all(bind=self.engine)
        SessionLocal = sessionmaker(bind=self.engine)
        self.db = SessionLocal()

        from app.models.user_model import User
        from app.models.book_model import Book, PDFChunk
        from app.models.note_model import Note

        self.user_a = User(email="a@example.com", hashed_password="x", full_name="User A")
        self.user_b = User(email="b@example.com", hashed_password="x", full_name="User B")
        self.db.add_all([self.user_a, self.user_b])
        self.db.commit()
        self.db.refresh(self.user_a)
        self.db.refresh(self.user_b)

        self.book_a = Book(
            title="Meditations",
            author="Marcus Aurelius",
            description="Stoic philosophy on mind control and inner resilience.",
            user_id=self.user_a.id,
        )
        self.book_b = Book(
            title="Secret Diary B",
            author="User B",
            description="Confidential personal note about quantum encryption.",
            user_id=self.user_b.id,
        )
        self.db.add_all([self.book_a, self.book_b])
        self.db.commit()
        self.db.refresh(self.book_a)
        self.db.refresh(self.book_b)

        self.db.add(
            PDFChunk(
                book_id=self.book_a.id,
                user_id=self.user_a.id,
                chunk_index=0,
                page_number=14,
                content="You have power over your mind, not outside events. Realize this and find strength.",
            )
        )
        self.db.add(
            Note(
                book_id=self.book_b.id,
                user_id=self.user_b.id,
                page_number=2,
                content="User B secret quantum encryption formula.",
            )
        )
        self.db.commit()

        self.tmp_dir = tempfile.TemporaryDirectory()
        self.vec_path = os.path.join(self.tmp_dir.name, "vectors.json")
        self.web_state = os.path.join(self.tmp_dir.name, "web_state.json")
        self.embedder = EmbeddingService(encoder=_deterministic_embed)
        self.vstore = SimpleVectorStoreBackend(filepath=self.vec_path)
        self.lib_tool = LibrarySearchTool(vector_store=self.vstore, embedder=self.embedder)

    def tearDown(self):
        self.db.close()
        self.tmp_dir.cleanup()

    def test_user_isolation(self):
        hits_a = self.lib_tool.search(self.db, self.user_a.id, "quantum encryption secret", top_k=5)
        for h in hits_a:
            self.assertNotIn("Secret Diary B", h["book_title"])
            self.assertNotIn("User B secret", h["text"])

        hits_b = self.lib_tool.search(self.db, self.user_b.id, "Meditations Marcus Aurelius", top_k=5)
        for h in hits_b:
            self.assertNotIn("Meditations", h["book_title"])

    def test_supervisor_routes_and_fallback_to_library_rag(self):
        mock_llm = MagicMock()
        mock_llm.generate_json.return_value = {
            "route": "mentor",
            "is_comparison": False,
            "sub_queries": [],
            "chain_flashcards": False,
            "reason": "User asks mentor advice",
        }
        router = SupervisorRouter(llm_client=mock_llm)
        res = router.classify("What would Marcus Aurelius say about setbacks?", mentor="Marcus Aurelius")
        self.assertEqual(res["route"], "mentor")

        # Invalid/empty JSON falls back to library_rag
        mock_llm.generate_json.return_value = {}
        res2 = router.classify("Explain stoicism")
        self.assertEqual(res2["route"], "library_rag")

    def test_retry_rewrite_loop_and_web_search_fallback(self):
        # Mock LLM that classifies as library_rag, rejects relevance, rewrites twice, then synthesizes web fallback
        class MockLLM:
            def __init__(self):
                self.last_provider = "gemini:mock"
                self.rewrite_calls = 0

            def generate_json(self, prompt, schema_hint=""):
                if "Supervisor router" in prompt:
                    return {
                        "route": "library_rag",
                        "is_comparison": False,
                        "sub_queries": [],
                        "chain_flashcards": False,
                        "reason": "Library lookup",
                    }
                if "Assess whether the retrieved personal library snippets" in prompt:
                    return {"relevant": False, "reason": "Topic not present in user's books."}
                if "Check whether every factual claim" in prompt:
                    return {"supported": True, "unsupported_claims": [], "verified_answer": ""}
                return {}

            def generate_with_meta(self, prompt, system=None):
                if "Rewrite this reading/library search query" in prompt:
                    self.rewrite_calls += 1
                    return {
                        "text": f"rewritten query attempt {self.rewrite_calls}",
                        "provider_used": "gemini:mock",
                        "ok": True,
                        "error": None,
                    }
                return {
                    "text": "Not found in your library. Based on web search, Rust was created by Graydon Hoare.",
                    "provider_used": "gemini:mock",
                    "ok": True,
                    "error": None,
                }

        mock_web = MagicMock(spec=WebSearchTool)
        mock_web.search.return_value = [
            {
                "title": "Rust Programming Language History",
                "url": "https://example.org/rust",
                "snippet": "Rust was started by Graydon Hoare in 2006.",
            }
        ]

        llm = MockLLM()
        toolbox = AgentNodeToolbox(
            db=self.db,
            llm_client=llm,
            library_tool=self.lib_tool,
            web_ingest_tool=WebIngestTool(
                vector_store=self.vstore,
                embedder=self.embedder,
                state_filepath=self.web_state,
            ),
            web_search_tool=mock_web,
            relevance_threshold=0.35,
            max_retries=2,
        )

        out = run_agentic_rag(
            query="Who invented the Rust programming language?",
            user_id=self.user_a.id,
            db=self.db,
            toolbox=toolbox,
        )
        self.assertEqual(out["route"], "library_rag")
        self.assertTrue(out["used_fallback"])
        self.assertIn("not found in your library", out["answer"].lower())
        self.assertEqual(llm.rewrite_calls, 2)
        nodes_visited = [t["node"] for t in out["trace"]]
        self.assertEqual(nodes_visited.count("rewrite_query"), 2)
        self.assertIn("web_search_fallback", nodes_visited)
        self.assertTrue(any(s.get("url") == "https://example.org/rust" for s in out["sources"]))

    def test_web_ingest_dedup_active_source_and_user_isolation(self):
        html = """
        <html><head><title>Stoicism Overview</title></head>
        <body>
          <nav>Menu</nav>
          <p>Marcus Aurelius practiced Stoic mindfulness and recorded daily exercises in Meditations.</p>
          <script>console.log('ignored')</script>
        </body></html>
        """

        class FakeResp:
            status_code = 200
            headers = {"Content-Length": str(len(html))}
            encoding = "utf-8"

            def raise_for_status(self):
                pass

            def iter_content(self, chunk_size=16384):
                yield html.encode("utf-8")

        def public_dns(host, port, type=None):
            return [(2, 1, 6, "", ("93.184.216.34", port))]

        tool = WebIngestTool(
            vector_store=self.vstore,
            embedder=self.embedder,
            state_filepath=self.web_state,
            http_get=lambda *a, **kw: FakeResp(),
            resolver=public_dns,
        )

        res1 = tool.ingest_url(self.user_a.id, "https://example.org/stoicism#top")
        self.assertFalse(res1["already_indexed"])
        self.assertEqual(res1["title"], "Stoicism Overview")
        self.assertGreaterEqual(res1["chunks_indexed"], 1)

        # Duplicate ingest for same user skips re-indexing
        res2 = tool.ingest_url(self.user_a.id, "https://example.org/stoicism")
        self.assertTrue(res2["already_indexed"])

        # Active web source is set for user_a, not user_b
        self.assertEqual(tool.get_active_web_source(self.user_a.id), "https://example.org/stoicism")
        self.assertIsNone(tool.get_active_web_source(self.user_b.id))
        self.assertEqual(len(tool.list_web_sources(self.user_b.id)), 0)

        hits_a = tool.search_web_docs(self.user_a.id, "Marcus Aurelius Stoic")
        self.assertEqual(len(hits_a), 1)
        hits_b = tool.search_web_docs(self.user_b.id, "Marcus Aurelius Stoic")
        self.assertEqual(len(hits_b), 0)

        deleted = tool.delete_web_source(self.user_a.id, res1["doc_id"])
        self.assertGreaterEqual(deleted, 1)
        self.assertIsNone(tool.get_active_web_source(self.user_a.id))

    def test_action_tools_wrappers(self):
        from agentic_rag.tools.action_tools import ActionTools

        fc_res = ActionTools.generate_flashcards(
            db=self.db,
            user_id=self.user_a.id,
            book_id=self.book_a.id,
            text="Stoicism teaches focusing only on what is within your control.",
            count=2,
        )
        self.assertTrue(fc_res["ok"])
        self.assertGreaterEqual(fc_res["count"], 1)

        review_res = ActionTools.get_due_reviews_and_weak_topics(self.db, self.user_a.id)
        self.assertTrue(review_res["ok"])
        self.assertGreaterEqual(review_res["stats"]["total_cards"], 1)

        rec_res = ActionTools.recommend_books(self.db, self.user_a.id, count=3)
        self.assertTrue(rec_res["ok"])
        self.assertGreaterEqual(rec_res["count"], 1)

        mentor_res = ActionTools.mentor_reply("Marcus Aurelius", "How do I stay calm?", db=self.db, user_id=self.user_a.id)
        self.assertTrue(mentor_res["ok"])
        self.assertEqual(mentor_res["mentor"], "Marcus Aurelius")
        self.assertTrue(len(mentor_res["reply"]) > 10)


class TestFastAPIAgenticRoutes(unittest.TestCase):
    def test_routes_require_auth_and_handle_ssrf(self):
        from app.main import app

        client = TestClient(app)
        # Unauthenticated request must return 401
        r_unauth = client.post("/api/ai/agentic-rag", json={"query": "hello"})
        self.assertEqual(r_unauth.status_code, 401)

        from app.dependencies.auth import get_current_user
        from app.models.user_model import User

        app.dependency_overrides[get_current_user] = lambda: User(
            id=1, email="test@bookophilic.local", hashed_password="x", full_name="Tester"
        )
        try:
            r_ssrf = client.post("/api/ai/web-rag/ingest", json={"url": "http://127.0.0.1:8000/admin"})
            self.assertEqual(r_ssrf.status_code, 400)
            self.assertIn("Blocked", r_ssrf.json()["detail"])
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
