import re
from urllib.parse import urlparse

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import PrivacyViolationError
from app.providers.base import LLMProvider

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
_WORD_RE = re.compile(r"[a-zA-Z0-9_]+")


def _is_local_url(url: str) -> bool:
    return (urlparse(url).hostname or "").lower() in _LOCAL_HOSTS


class ExtractiveLocalLLMProvider:
    """
    Deterministic, zero-dependency, offline-safe fallback provider that extracts
    the highest-relevance verbatim lines from retrieved context blocks without
    hallucinating facts or external references.
    """

    model_name = "extractive_local"

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        # Extract question and numbered context blocks if present
        q_match = re.search(r"QUESTION:\s*(.+)", prompt)
        question = q_match.group(1).strip() if q_match else prompt
        q_terms = {t.lower() for t in _WORD_RE.findall(question) if len(t) > 2}

        blocks = re.findall(r"(\[S\d+\][^\n]*\n[\s\S]*?)(?=\n\[S\d+\]|\nQUESTION:|\Z)", prompt)
        if not blocks:
            return "Insufficient evidence in the provided context to answer this question."

        scored_lines: list[tuple[int, str, str]] = []
        for block in blocks:
            tag_match = re.match(r"(\[S\d+\])", block)
            tag = tag_match.group(1) if tag_match else ""
            lines = block.splitlines()[1:]
            for line in lines:
                clean = line.strip()
                if not clean or clean.startswith("#"):
                    continue
                l_terms = {t.lower() for t in _WORD_RE.findall(clean)}
                overlap = len(q_terms & l_terms)
                scored_lines.append((overlap, tag, clean))

        scored_lines.sort(key=lambda item: item[0], reverse=True)
        top = [item for item in scored_lines if item[0] > 0][:5]
        if not top:
            top = scored_lines[:3]
        if not top:
            return "Insufficient evidence in the provided context to answer this question."

        bullets = [f"- {text} {tag}".strip() for _, tag, text in top]
        return "Based on your indexed notes:\n" + "\n".join(bullets)


class OllamaLLMProvider:
    def __init__(
        self,
        base_url: str,
        model_name: str,
        timeout_seconds: int = 60,
        privacy_mode: str = "local_only",
    ) -> None:
        if privacy_mode == "local_only" and not _is_local_url(base_url):
            raise PrivacyViolationError("Non-local Ollama endpoint blocked by local_only mode")
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        payload: dict[str, object] = {
            "model": self.model_name,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if system_prompt:
            payload["system"] = system_prompt
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(f"{self.base_url}/api/generate", json=payload)
            resp.raise_for_status()
            return str(resp.json().get("response", "")).strip()


class OpenAICompatibleLLMProvider:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_name: str,
        timeout_seconds: int = 60,
        privacy_mode: str = "local_only",
    ) -> None:
        if privacy_mode == "local_only" and not _is_local_url(base_url):
            raise PrivacyViolationError(
                "External OpenAI-compatible LLM endpoint blocked by local_only mode"
            )
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json={
                    "model": self.model_name,
                    "messages": messages,
                    "temperature": temperature,
                },
            )
            resp.raise_for_status()
            choices = resp.json().get("choices", [])
            if not choices:
                return ""
            return str(choices[0]["message"]["content"]).strip()


class GeminiLLMProvider:
    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-2.0-flash",
        timeout_seconds: int = 60,
        privacy_mode: str = "local_only",
    ) -> None:
        if privacy_mode == "local_only":
            raise PrivacyViolationError("Gemini cloud API blocked by local_only privacy mode")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        if not self.api_key:
            raise ValueError("LLM_API_KEY is required for Gemini provider")
        full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent?key={self.api_key}"
        )
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(
                url,
                json={
                    "contents": [{"parts": [{"text": full_prompt}]}],
                    "generationConfig": {"temperature": temperature},
                },
            )
            resp.raise_for_status()
            candidates = resp.json().get("candidates", [])
            if not candidates:
                return ""
            parts = candidates[0].get("content", {}).get("parts", [])
            return "".join(str(p.get("text", "")) for p in parts).strip()


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.llm_provider == "none":
        return ExtractiveLocalLLMProvider()
    if cfg.llm_provider == "ollama":
        return OllamaLLMProvider(
            base_url=cfg.llm_base_url,
            model_name=cfg.llm_model,
            timeout_seconds=cfg.llm_timeout_seconds,
            privacy_mode=cfg.privacy_mode,
        )
    if cfg.llm_provider == "openai_compatible":
        return OpenAICompatibleLLMProvider(
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            model_name=cfg.llm_model,
            timeout_seconds=cfg.llm_timeout_seconds,
            privacy_mode=cfg.privacy_mode,
        )
    return GeminiLLMProvider(
        api_key=cfg.llm_api_key,
        model_name=cfg.llm_model,
        timeout_seconds=cfg.llm_timeout_seconds,
        privacy_mode=cfg.privacy_mode,
    )
