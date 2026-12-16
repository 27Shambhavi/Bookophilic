"""Gemini LLM client with ordered model failover and optional Ollama fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

import requests

from agentic_rag.config_loader import get_settings

logger = logging.getLogger(__name__)

try:
    from google import genai
    from google.genai import types as genai_types
except Exception:  # pragma: no cover - optional import guard
    genai = None
    genai_types = None


TRANSIENT_MARKERS = (
    "429",
    "resource_exhausted",
    "quota",
    "rate limit",
    "rate_limit",
    "too many requests",
    "503",
    "502",
    "500",
    "504",
    "unavailable",
    "deadline_exceeded",
    "timeout",
    "timed out",
    "connection",
    "overloaded",
    "not found",
    "404",
)


def _extract_json_payload(raw_text: str) -> Any:
    """Safely extract a JSON object or array from an LLM response string."""
    if not raw_text or not isinstance(raw_text, str):
        return None

    cleaned = raw_text.strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Try fenced markdown code blocks
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
    if fenced:
        try:
            return json.loads(fenced.group(1).strip())
        except json.JSONDecodeError:
            pass

    # Try locating outermost object or array
    candidates = []
    obj_start, obj_end = cleaned.find("{"), cleaned.rfind("}")
    if obj_start != -1 and obj_end > obj_start:
        candidates.append(cleaned[obj_start : obj_end + 1])

    arr_start, arr_end = cleaned.find("["), cleaned.rfind("]")
    if arr_start != -1 and arr_end > arr_start:
        candidates.append(cleaned[arr_start : arr_end + 1])

    # Prefer whichever delimiter starts earlier
    candidates.sort(key=lambda s: cleaned.find(s))
    for cand in candidates:
        try:
            return json.loads(cand)
        except json.JSONDecodeError:
            continue
    return None


class GeminiFailoverClient:
    """Calls Gemini models in configured order, falling back to Ollama only if reachable."""

    USER_FRIENDLY_UNAVAILABLE = (
        "I could not reach an AI model right now due to provider rate limits or network "
        "unavailability. Please try again in a moment."
    )

    def __init__(
        self,
        api_key: Optional[str] = None,
        models: Optional[List[str]] = None,
        ollama_base_url: Optional[str] = None,
        ollama_model: Optional[str] = None,
        genai_client: Any = None,
    ):
        settings = get_settings()
        self.api_key = (api_key if api_key is not None else settings.GEMINI_API_KEY) or ""
        if models is not None:
            self.models = [m.strip() for m in models if m and m.strip()]
        else:
            self.models = list(settings.gemini_models_list)

        self.ollama_base_url = (
            ollama_base_url if ollama_base_url is not None else (settings.OLLAMA_BASE_URL or "")
        ).strip()
        self.ollama_model = (
            ollama_model if ollama_model is not None else (settings.OLLAMA_MODEL or "llama3")
        ).strip()

        self._genai_client = genai_client
        self.last_provider: str = "none"
        self.last_error: Optional[str] = None

    def _redact(self, message: str) -> str:
        if self.api_key and self.api_key in message:
            return message.replace(self.api_key, "[REDACTED]")
        return message

    def _get_genai_client(self):
        if self._genai_client is not None:
            return self._genai_client
        if not self.api_key or genai is None:
            return None
        self._genai_client = genai.Client(api_key=self.api_key)
        return self._genai_client

    @staticmethod
    def _is_failover_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(marker in msg for marker in TRANSIENT_MARKERS)

    def _call_gemini_model(
        self,
        model_name: str,
        prompt: str,
        system: Optional[str] = None,
        json_mode: bool = False,
        temperature: float = 0.3,
    ) -> str:
        client = self._get_genai_client()
        if client is None:
            raise RuntimeError("Gemini client unavailable or API key not configured.")

        config_kwargs: Dict[str, Any] = {"temperature": temperature}
        if system:
            config_kwargs["system_instruction"] = system
        if json_mode:
            config_kwargs["response_mime_type"] = "application/json"

        config = (
            genai_types.GenerateContentConfig(**config_kwargs)
            if genai_types is not None
            else config_kwargs
        )
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=config,
        )
        text = getattr(response, "text", None)
        if text is None and hasattr(response, "candidates") and response.candidates:
            parts = getattr(response.candidates[0].content, "parts", [])
            text = "".join(getattr(p, "text", "") for p in parts)
        if not text or not str(text).strip():
            raise RuntimeError(f"Empty response returned by Gemini model {model_name}.")
        return str(text).strip()

    def _is_ollama_reachable(self) -> bool:
        if not self.ollama_base_url:
            return False
        try:
            resp = requests.get(f"{self.ollama_base_url.rstrip('/')}/api/tags", timeout=1.5)
            return resp.status_code == 200
        except Exception:
            return False

    def _call_ollama(self, prompt: str, system: Optional[str] = None, temperature: float = 0.3) -> Optional[str]:
        if not self._is_ollama_reachable():
            return None
        url = f"{self.ollama_base_url.rstrip('/')}/api/generate"
        payload: Dict[str, Any] = {
            "model": self.ollama_model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if system:
            payload["system"] = system
        try:
            resp = requests.post(url, json=payload, timeout=20)
            resp.raise_for_status()
            text = resp.json().get("response", "")
            return text.strip() if text and text.strip() else None
        except Exception:
            return None

    def generate_with_meta(
        self,
        prompt: str,
        system: Optional[str] = None,
        json_mode: bool = False,
        temperature: float = 0.3,
    ) -> Dict[str, Any]:
        """Generate text trying Gemini models in order, then reachable Ollama."""
        self.last_error = None
        self.last_provider = "none"

        errors: List[str] = []

        if self.api_key:
            for model_name in self.models:
                try:
                    text = self._call_gemini_model(
                        model_name=model_name,
                        prompt=prompt,
                        system=system,
                        json_mode=json_mode,
                        temperature=temperature,
                    )
                    provider = f"gemini:{model_name}"
                    self.last_provider = provider
                    logger.info("LLM answered via provider=%s", provider)
                    return {"text": text, "provider_used": provider, "ok": True, "error": None}
                except Exception as exc:
                    safe_err = self._redact(str(exc))
                    errors.append(f"{model_name}: {safe_err}")
                    logger.warning("Gemini model %s failed (%s); trying next fallback.", model_name, safe_err)
                    if not self._is_failover_error(exc):
                        # Still try remaining configured Gemini models before giving up
                        continue
        else:
            errors.append("GEMINI_API_KEY is not configured.")

        # Optional last-resort Ollama fallback (only if reachable)
        ollama_text = self._call_ollama(prompt=prompt, system=system, temperature=temperature)
        if ollama_text:
            provider = f"ollama:{self.ollama_model}"
            self.last_provider = provider
            logger.info("LLM answered via provider=%s", provider)
            return {"text": ollama_text, "provider_used": provider, "ok": True, "error": None}

        self.last_error = "; ".join(errors) if errors else "No LLM provider available."
        logger.error("All LLM providers failed: %s", self.last_error)
        return {
            "text": self.USER_FRIENDLY_UNAVAILABLE,
            "provider_used": "none",
            "ok": False,
            "error": self.last_error,
        }

    def generate(self, prompt: str, system: Optional[str] = None) -> str:
        """Generate a text response with automatic model failover."""
        result = self.generate_with_meta(prompt=prompt, system=system, json_mode=False)
        return result["text"]

    def generate_json(self, prompt: str, schema_hint: str = "") -> Any:
        """Generate and safely parse JSON output, retrying once if parsing fails."""
        system_msg = (
            "You are a precise JSON generator. Return ONLY valid JSON matching the requested schema. "
            "Do not include markdown commentary."
        )
        full_prompt = prompt
        if schema_hint:
            full_prompt = f"{prompt}\n\nExpected JSON schema:\n{schema_hint}"

        for attempt in range(2):
            attempt_prompt = (
                full_prompt
                if attempt == 0
                else (
                    f"{full_prompt}\n\nCRITICAL: Your previous output was not valid JSON. "
                    "Return ONLY a strictly valid JSON object or array."
                )
            )
            meta = self.generate_with_meta(
                prompt=attempt_prompt,
                system=system_msg,
                json_mode=True,
                temperature=0.1,
            )
            if not meta["ok"]:
                return {}
            parsed = _extract_json_payload(meta["text"])
            if parsed is not None:
                return parsed
            logger.warning("JSON parse failed on attempt %d from %s", attempt + 1, meta["provider_used"])

        return {}
