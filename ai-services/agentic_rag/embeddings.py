"""Real embedding provider for Bookophilic Agentic RAG (no fake sine fallback)."""

from __future__ import annotations

import glob
import json
import logging
import math
import os
import threading
from pathlib import Path
from typing import Any, List, Optional

import numpy as np
import requests

from agentic_rag.config_loader import get_settings

logger = logging.getLogger(__name__)


class NumpyBertSentenceEncoder:
    """Pure-NumPy + safetensors + tokenizers BERT encoder for MiniLM models.

    Used automatically when PyTorch DLL loading is blocked by OS policy
    (e.g., Windows Application Control WinError 4551), producing identical
    mean-pooled, L2-normalized embeddings from the local HuggingFace weights.
    """

    def __init__(self, snapshot_dir: str):
        import safetensors.numpy as stn
        from tokenizers import Tokenizer

        with open(os.path.join(snapshot_dir, "config.json"), "r", encoding="utf-8") as f:
            cfg = json.load(f)

        self.hidden_size = int(cfg["hidden_size"])
        self.num_layers = int(cfg["num_hidden_layers"])
        self.num_heads = int(cfg["num_attention_heads"])
        self.head_dim = self.hidden_size // self.num_heads
        self.eps = float(cfg.get("layer_norm_eps", 1e-12))
        self.max_len = int(cfg.get("max_position_embeddings", 512))

        st_cfg_path = os.path.join(snapshot_dir, "sentence_bert_config.json")
        if os.path.exists(st_cfg_path):
            with open(st_cfg_path, "r", encoding="utf-8") as f:
                st_cfg = json.load(f)
            self.max_len = min(self.max_len, int(st_cfg.get("max_seq_length", self.max_len)))

        self.tokenizer = Tokenizer.from_file(os.path.join(snapshot_dir, "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=self.max_len)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self.weights = stn.load_file(os.path.join(snapshot_dir, "model.safetensors"))

    @staticmethod
    def _layer_norm(x: np.ndarray, weight: np.ndarray, bias: np.ndarray, eps: float) -> np.ndarray:
        mean = x.mean(axis=-1, keepdims=True)
        var = x.var(axis=-1, keepdims=True)
        return ((x - mean) / np.sqrt(var + eps)) * weight + bias

    @staticmethod
    def _gelu(x: np.ndarray) -> np.ndarray:
        return 0.5 * x * (1.0 + np.vectorize(math.erf)(x / math.sqrt(2.0)))

    @staticmethod
    def _softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
        x_max = np.max(x, axis=axis, keepdims=True)
        e = np.exp(x - x_max)
        return e / np.sum(e, axis=axis, keepdims=True)

    def encode(self, texts: List[str], normalize_embeddings: bool = True) -> np.ndarray:
        encodings = self.tokenizer.encode_batch(texts)
        input_ids = np.array([enc.ids for enc in encodings], dtype=np.int64)
        attention_mask = np.array([enc.attention_mask for enc in encodings], dtype=np.float32)
        token_type_ids = np.array([enc.type_ids for enc in encodings], dtype=np.int64)

        batch_size, seq_len = input_ids.shape
        pos_ids = np.arange(seq_len, dtype=np.int64)[None, :]

        w = self.weights
        x = (
            w["embeddings.word_embeddings.weight"][input_ids]
            + w["embeddings.position_embeddings.weight"][pos_ids]
            + w["embeddings.token_type_embeddings.weight"][token_type_ids]
        ).astype(np.float32)
        x = self._layer_norm(x, w["embeddings.LayerNorm.weight"], w["embeddings.LayerNorm.bias"], self.eps)

        ext_mask = (1.0 - attention_mask[:, None, None, :]) * -10000.0
        scale = 1.0 / math.sqrt(self.head_dim)

        for i in range(self.num_layers):
            p = f"encoder.layer.{i}"
            q = x @ w[f"{p}.attention.self.query.weight"].T + w[f"{p}.attention.self.query.bias"]
            k = x @ w[f"{p}.attention.self.key.weight"].T + w[f"{p}.attention.self.key.bias"]
            v = x @ w[f"{p}.attention.self.value.weight"].T + w[f"{p}.attention.self.value.bias"]

            q = q.reshape(batch_size, seq_len, self.num_heads, self.head_dim).transpose(0, 2, 1, 3)
            k = k.reshape(batch_size, seq_len, self.num_heads, self.head_dim).transpose(0, 2, 1, 3)
            v = v.reshape(batch_size, seq_len, self.num_heads, self.head_dim).transpose(0, 2, 1, 3)

            scores = (q @ k.transpose(0, 1, 3, 2)) * scale + ext_mask
            probs = self._softmax(scores, axis=-1)
            ctx = (probs @ v).transpose(0, 2, 1, 3).reshape(batch_size, seq_len, self.hidden_size)

            attn_out = ctx @ w[f"{p}.attention.output.dense.weight"].T + w[f"{p}.attention.output.dense.bias"]
            x = self._layer_norm(
                x + attn_out,
                w[f"{p}.attention.output.LayerNorm.weight"],
                w[f"{p}.attention.output.LayerNorm.bias"],
                self.eps,
            )

            inter = self._gelu(x @ w[f"{p}.intermediate.dense.weight"].T + w[f"{p}.intermediate.dense.bias"])
            ffn_out = inter @ w[f"{p}.output.dense.weight"].T + w[f"{p}.output.dense.bias"]
            x = self._layer_norm(
                x + ffn_out,
                w[f"{p}.output.LayerNorm.weight"],
                w[f"{p}.output.LayerNorm.bias"],
                self.eps,
            )

        mask_exp = attention_mask[:, :, None]
        summed = np.sum(x * mask_exp, axis=1)
        counts = np.clip(np.sum(mask_exp, axis=1), a_min=1e-9, a_max=None)
        pooled = summed / counts

        if normalize_embeddings:
            norms = np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), a_min=1e-12, a_max=None)
            pooled = pooled / norms
        return pooled


def _find_local_hf_snapshot(model_name: str) -> Optional[str]:
    repo_id = model_name if "/" in model_name else f"sentence-transformers/{model_name}"
    try:
        from huggingface_hub import snapshot_download

        return snapshot_download(repo_id=repo_id, local_files_only=True)
    except Exception:
        pass

    slug = "models--" + repo_id.replace("/", "--")
    hub_dir = Path.home() / ".cache" / "huggingface" / "hub" / slug / "snapshots"
    if hub_dir.exists():
        snaps = sorted(glob.glob(str(hub_dir / "*")))
        for snap in snaps:
            if os.path.exists(os.path.join(snap, "model.safetensors")) and os.path.exists(
                os.path.join(snap, "tokenizer.json")
            ):
                return snap
    return None


class EmbeddingService:
    """Lazy-singleton embedding provider supporting Gemini API, Sentence Transformers, and Ollama."""

    _lock = threading.Lock()
    _st_models: dict[str, Any] = {}

    def __init__(
        self,
        provider: Optional[str] = None,
        model_name: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        gemini_embedding_model: Optional[str] = None,
        ollama_base_url: Optional[str] = None,
        ollama_model: Optional[str] = None,
        encoder: Any = None,
        genai_client: Any = None,
    ):
        settings = get_settings()
        self.provider = (provider or settings.EMBEDDING_PROVIDER or "sentence_transformers").strip().lower()
        self.model_name = (model_name or getattr(settings, "EMBEDDING_MODEL", "all-MiniLM-L6-v2") or "all-MiniLM-L6-v2").strip()
        self.gemini_api_key = (gemini_api_key if gemini_api_key is not None else getattr(settings, "GEMINI_API_KEY", "")) or ""
        self.gemini_embedding_model = (
            gemini_embedding_model
            or getattr(settings, "GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
            or "gemini-embedding-001"
        ).strip()
        self.ollama_base_url = (ollama_base_url if ollama_base_url is not None else (settings.OLLAMA_BASE_URL or "")).strip()
        self.ollama_model = (ollama_model or settings.OLLAMA_MODEL or "llama3").strip()
        self._custom_encoder = encoder
        self._genai_client = genai_client
        self._dimension: Optional[int] = (
            384 if (self.provider == "sentence_transformers" and "MiniLM-L6-v2" in self.model_name) else None
        )

    @property
    def active_model_id(self) -> str:
        if self.provider == "gemini":
            return f"gemini:{self.gemini_embedding_model}"
        if self.provider == "ollama":
            return f"ollama:{self.ollama_model}"
        return f"{self.provider}:{self.model_name}"

    @property
    def dimension(self) -> Optional[int]:
        return self._dimension

    @classmethod
    def _get_sentence_transformer(cls, model_name: str):
        with cls._lock:
            if model_name not in cls._st_models:
                try:
                    import torch  # fast check before importing transformers/scipy
                    from sentence_transformers import SentenceTransformer

                    logger.info("Loading SentenceTransformer model: %s", model_name)
                    try:
                        model = SentenceTransformer(model_name)
                    except Exception:
                        model = SentenceTransformer(model_name, local_files_only=True)
                    cls._st_models[model_name] = model
                except (OSError, ImportError) as dll_err:
                    logger.warning(
                        "SentenceTransformer unavailable (%s); trying NumPy safetensors encoder.",
                        dll_err,
                    )
                    snap = _find_local_hf_snapshot(model_name)
                    if not snap:
                        raise RuntimeError(
                            f"Could not load SentenceTransformer '{model_name}' and no local safetensors snapshot found."
                        ) from dll_err
                    cls._st_models[model_name] = NumpyBertSentenceEncoder(snap)
            return cls._st_models[model_name]

    def _get_genai_client(self):
        if self._genai_client is not None:
            return self._genai_client
        if not self.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured for gemini embeddings.")
        from google import genai

        self._genai_client = genai.Client(api_key=self.gemini_api_key)
        return self._genai_client

    def embed_text(self, text: str) -> List[float]:
        """Generate a real embedding vector for a single string."""
        if not text or not text.strip():
            raise ValueError("Cannot embed empty text.")
        vectors = self.embed_batch([text])
        return vectors[0]

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Generate real embedding vectors for a batch of strings."""
        cleaned = [t.strip() for t in texts if t and t.strip()]
        if not cleaned:
            return []

        if self._custom_encoder is not None:
            vecs = self._custom_encoder(cleaned)
            if vecs:
                self._dimension = len(vecs[0])
            return vecs

        if self.provider == "gemini":
            client = self._get_genai_client()
            response = client.models.embed_content(
                model=self.gemini_embedding_model,
                contents=cleaned,
            )
            vectors: List[List[float]] = []
            for emb in getattr(response, "embeddings", []) or []:
                vals = list(getattr(emb, "values", []) or [])
                if vals:
                    norm = math.sqrt(sum(v * v for v in vals))
                    if norm > 0:
                        vals = [v / norm for v in vals]
                vectors.append(vals)
            if len(vectors) != len(cleaned) or any(not v for v in vectors):
                raise RuntimeError("Gemini embeddings API returned incomplete embedding vectors.")
            if vectors:
                self._dimension = len(vectors[0])
            return vectors

        if self.provider == "sentence_transformers":
            model = self._get_sentence_transformer(self.model_name)
            encoded = model.encode(cleaned, normalize_embeddings=True)
            vectors = [vec.tolist() if hasattr(vec, "tolist") else list(vec) for vec in encoded]
            if vectors:
                self._dimension = len(vectors[0])
            return vectors

        if self.provider == "ollama":
            if not self.ollama_base_url:
                raise RuntimeError("OLLAMA_BASE_URL is not configured for ollama embeddings.")
            url = f"{self.ollama_base_url.rstrip('/')}/api/embeddings"
            vectors = []
            for item in cleaned:
                resp = requests.post(
                    url,
                    json={"model": self.ollama_model, "prompt": item},
                    timeout=10,
                )
                resp.raise_for_status()
                emb = resp.json().get("embedding")
                if not emb:
                    raise RuntimeError("Ollama returned an empty embedding vector.")
                vectors.append(emb)
            if vectors:
                self._dimension = len(vectors[0])
            return vectors

        raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {self.provider}")


_default_embedding_service: Optional[EmbeddingService] = None
_singleton_lock = threading.Lock()


def get_embedding_service() -> EmbeddingService:
    """Return the lazy singleton EmbeddingService configured by settings."""
    global _default_embedding_service
    with _singleton_lock:
        if _default_embedding_service is None:
            _default_embedding_service = EmbeddingService()
        return _default_embedding_service
