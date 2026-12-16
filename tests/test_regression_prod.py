import builtins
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
for p in (BACKEND_DIR, AI_SERVICES_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)


def _build_test_client():
    from app.database.connection import get_db
    from app.database.db import Base
    from app.main import app

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    return app, TestClient(app)


class TestPreExistingEndpointsRegression(unittest.TestCase):
    def _exercise_all_core_endpoints(self, client: TestClient, email: str):
        r_reg = client.post(
            "/api/auth/register",
            json={"email": email, "password": "Password1!", "full_name": "Regression Tester"},
        )
        self.assertEqual(r_reg.status_code, 201, r_reg.text)

        r_login = client.post(
            "/api/auth/login",
            data={"username": email, "password": "Password1!"},
        )
        self.assertEqual(r_login.status_code, 200, r_login.text)
        token = r_login.json()["access_token"]
        hdr = {"Authorization": f"Bearer {token}"}

        r_me = client.get("/api/auth/me", headers=hdr)
        self.assertEqual(r_me.status_code, 200)

        r_pref = client.put(
            "/api/auth/preferences",
            json={"preferred_genres": "Philosophy,Self-help", "reading_goal_pages": 40},
            headers=hdr,
        )
        self.assertEqual(r_pref.status_code, 200, r_pref.text)
        self.assertEqual(r_pref.json()["reading_goal_pages"], 40)

        r_book = client.post(
            "/api/books/",
            json={
                "title": "Meditations",
                "author": "Marcus Aurelius",
                "description": "Stoic reflections on inner control and resilience.",
                "page_count": 200,
            },
            headers=hdr,
        )
        self.assertEqual(r_book.status_code, 201, r_book.text)
        book_id = r_book.json()["id"]

        r_books = client.get("/api/books/", headers=hdr)
        self.assertEqual(r_books.status_code, 200)
        self.assertEqual(len(r_books.json()), 1)

        r_note_post = client.post(
            "/api/notes/",
            json={"book_id": book_id, "content": "Power over your mind, not outside events.", "page_number": 12},
            headers=hdr,
        )
        self.assertEqual(r_note_post.status_code, 201, r_note_post.text)

        r_notes_get = client.get("/api/notes/", headers=hdr)
        self.assertEqual(r_notes_get.status_code, 200)
        self.assertEqual(len(r_notes_get.json()), 1)

        r_due = client.get("/api/flashcards/due", headers=hdr)
        self.assertEqual(r_due.status_code, 200)

        with patch("local_ollama.ollama_client.requests.post", side_effect=ConnectionError("offline")):
            r_fc = client.post(
                "/api/flashcards/generate",
                json={"book_id": book_id, "text_content": "Marcus Aurelius wrote Meditations.", "count": 2},
                headers=hdr,
            )
            self.assertEqual(r_fc.status_code, 200, r_fc.text)
            self.assertGreaterEqual(len(r_fc.json()), 1)

            r_rec_get = client.get("/api/recommendations/", headers=hdr)
            self.assertEqual(r_rec_get.status_code, 200)

            r_rec_gen = client.post("/api/recommendations/generate", headers=hdr)
            self.assertEqual(r_rec_gen.status_code, 200, r_rec_gen.text)
            rec_data = r_rec_gen.json()["data"]
            self.assertGreaterEqual(len(rec_data), 1)
            self.assertTrue(rec_data[0].get("recommended_title"))

            r_rag = client.post(
                "/api/ai/rag",
                json={"query": "What does Marcus Aurelius say about the mind?"},
                headers=hdr,
            )
            self.assertEqual(r_rag.status_code, 200, r_rag.text)
            self.assertIn("answer", r_rag.json())

        return hdr

    def test_core_endpoints_with_agentic_mocked_present(self):
        app, client = _build_test_client()
        from app.routes import ai_routes
        from embeddings.vector_store import SimpleVectorStore

        orig_vs = ai_routes.rag_service.vector_store
        with tempfile.TemporaryDirectory() as tmp:
            ai_routes.rag_service.vector_store = SimpleVectorStore(filepath=os.path.join(tmp, "v.json"))
            try:
                hdr = self._exercise_all_core_endpoints(client, "present@example.com")
                with patch(
                    "app.services.agentic_rag_service.AgenticRagService.query",
                    return_value={
                        "answer": "Grounded mock response",
                        "route": "library_rag",
                        "sources": [],
                        "trace": [],
                        "used_fallback": False,
                        "provider_used": "gemini:mock",
                    },
                ):
                    r_ag = client.post("/api/ai/agentic-rag", json={"query": "Test"}, headers=hdr)
                    self.assertEqual(r_ag.status_code, 200)
                    self.assertEqual(r_ag.json()["answer"], "Grounded mock response")
            finally:
                ai_routes.rag_service.vector_store = orig_vs
                app.dependency_overrides.clear()

    def test_core_endpoints_when_agentic_imports_missing(self):
        app, client = _build_test_client()
        from app.routes import ai_routes
        from embeddings.vector_store import SimpleVectorStore

        orig_import = builtins.__import__
        orig_vs = ai_routes.rag_service.vector_store

        def blocked_agentic_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name.startswith(("langgraph", "google.genai", "bs4", "duckduckgo_search", "ddgs", "agentic_rag")):
                raise ImportError(f"Simulated missing package: {name}")
            return orig_import(name, globals, locals, fromlist, level)

        with tempfile.TemporaryDirectory() as tmp:
            ai_routes.rag_service.vector_store = SimpleVectorStore(filepath=os.path.join(tmp, "v.json"))
            try:
                # Remove cached agentic modules so lazy import re-runs under ImportError simulation
                saved_mods = {
                    k: sys.modules.pop(k)
                    for k in list(sys.modules.keys())
                    if k.startswith(("langgraph", "agentic_rag"))
                }
                try:
                    with patch("builtins.__import__", side_effect=blocked_agentic_import):
                        hdr = self._exercise_all_core_endpoints(client, "missing@example.com")

                        r_health = client.get("/api/health")
                        self.assertEqual(r_health.status_code, 200)
                        self.assertFalse(r_health.json()["agentic"])

                        r_ag = client.post("/api/ai/agentic-rag", json={"query": "Test"}, headers=hdr)
                        self.assertEqual(r_ag.status_code, 503)
                        self.assertIn("not available", r_ag.json()["detail"].lower())
                finally:
                    sys.modules.update(saved_mods)
            finally:
                ai_routes.rag_service.vector_store = orig_vs
                app.dependency_overrides.clear()


class TestGeminiEmbeddingsAndProductionConfig(unittest.TestCase):
    def test_gemini_embedding_provider(self):
        from agentic_rag.embeddings import EmbeddingService

        fake_client = MagicMock()
        emb_item = MagicMock()
        emb_item.values = [3.0, 4.0]
        fake_resp = MagicMock()
        fake_resp.embeddings = [emb_item]
        fake_client.models.embed_content.return_value = fake_resp

        svc = EmbeddingService(
            provider="gemini",
            gemini_api_key="AIzaFake",
            gemini_embedding_model="gemini-embedding-001",
            genai_client=fake_client,
        )
        vec = svc.embed_text("Stoicism and inner peace")
        self.assertEqual(len(vec), 2)
        self.assertAlmostEqual(vec[0], 0.6, places=5)
        self.assertAlmostEqual(vec[1], 0.8, places=5)
        self.assertEqual(svc.active_model_id, "gemini:gemini-embedding-001")

    def test_production_requires_non_default_jwt_secret(self):
        from app.config.config import DEFAULT_DEV_JWT_SECRET, Settings

        prod_bad = Settings(ENVIRONMENT="production", JWT_SECRET=DEFAULT_DEV_JWT_SECRET)
        with self.assertRaises(RuntimeError) as ctx:
            prod_bad.validate_production_security()
        self.assertIn("JWT_SECRET", str(ctx.exception))

        prod_empty = Settings(ENVIRONMENT="production", JWT_SECRET="")
        with self.assertRaises(RuntimeError) as ctx_empty:
            prod_empty.validate_production_security()
        self.assertIn("JWT_SECRET", str(ctx_empty.exception))

        # Non-production must NOT fail even when JWT_SECRET is default and RENDER=true
        with patch.dict(os.environ, {"RENDER": "true"}, clear=False):
            dev_ok = Settings(ENVIRONMENT="development", JWT_SECRET=DEFAULT_DEV_JWT_SECRET)
            self.assertFalse(dev_ok.is_production)
            dev_ok.validate_production_security()

        prod_good = Settings(ENVIRONMENT="production", JWT_SECRET="a-very-strong-prod-secret-xyz")
        self.assertTrue(prod_good.is_production)
        prod_good.validate_production_security()

    def test_normalize_database_url_and_default(self):
        from app.config.config import Settings
        from app.database.connection import normalize_database_url

        dev_settings = Settings(ENVIRONMENT="development", DATABASE_URL="")
        self.assertEqual(dev_settings.DATABASE_URL, "")
        self.assertEqual(
            normalize_database_url("postgres://user:pass@dpg-xyz.oregon-postgres.render.com/bookophilic"),
            "postgresql://user:pass@dpg-xyz.oregon-postgres.render.com/bookophilic?sslmode=require",
        )
        self.assertEqual(
            normalize_database_url("postgresql://user:pass@host/db?sslmode=disable"),
            "postgresql://user:pass@host/db?sslmode=disable",
        )
        self.assertEqual(
            normalize_database_url("postgresql://user:pass@localhost:5432/db"),
            "postgresql://user:pass@localhost:5432/db",
        )

    def test_health_reports_db_persistent(self):
        _, client = _build_test_client()
        r = client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("db_persistent", body)
        self.assertIsInstance(body["db_persistent"], bool)


if __name__ == "__main__":
    unittest.main()
