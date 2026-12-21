import hashlib
import math
import re
from urllib.parse import urlparse

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import PrivacyViolationError
from app.providers.base import EmbeddingProvider

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


def _is_local_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in _LOCAL_HOSTS


class LocalHashEmbeddingProvider:
    """
    Deterministic, zero-dependency, offline-safe embedding provider using signed
    feature hashing over word tokens, word bigrams, and character 3-grams.
    Produces L2-normalized vectors suitable for cosine similarity and testing
    without external model downloads.
    """

    def __init__(self, dimension: int = 384, model_version: str = "1.0") -> None:
        self.model_name = "local_hash"
        self.model_version = model_version
        self.dimension = dimension

    def _hash_feature(self, feature: str) -> tuple[int, float]:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        raw = int.from_bytes(digest, "little")
        idx = raw % self.dimension
        sign = 1.0 if ((raw >> 63) & 1) == 0 else -1.0
        return idx, sign

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dimension
        tokens = [t.lower() for t in _TOKEN_RE.findall(text)]
        if not tokens:
            return vec

        for token in tokens:
            idx, sign = self._hash_feature(f"w:{token}")
            vec[idx] += sign * 1.5
            # Add character trigrams for partial/morphological matching
            padded = f"<{token}>"
            if len(padded) >= 3:
                for i in range(len(padded) - 2):
                    g_idx, g_sign = self._hash_feature(f"c:{padded[i:i+3]}")
                    vec[g_idx] += g_sign * 0.4

        for i in range(len(tokens) - 1):
            b_idx, b_sign = self._hash_feature(f"b:{tokens[i]}_{tokens[i+1]}")
            vec[b_idx] += b_sign * 0.8

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            inv = 1.0 / norm
            vec = [v * inv for v in vec]
        return vec

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]


class OllamaEmbeddingProvider:
    def __init__(
        self,
        base_url: str,
        model_name: str,
        dimension: int = 384,
        timeout_seconds: int = 60,
        privacy_mode: str = "local_only",
    ) -> None:
        if privacy_mode == "local_only" and not _is_local_url(base_url):
            raise PrivacyViolationError("Non-local Ollama endpoint blocked by local_only mode")
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.model_version = "ollama"
        self.dimension = dimension
        self.timeout_seconds = timeout_seconds

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            for text in texts:
                resp = await client.post(
                    f"{self.base_url}/api/embeddings",
                    json={"model": self.model_name, "prompt": text},
                )
                resp.raise_for_status()
                emb = resp.json()["embedding"]
                vectors.append([float(x) for x in emb])
        if vectors:
            self.dimension = len(vectors[0])
        return vectors


class OpenAICompatibleEmbeddingProvider:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_name: str,
        dimension: int = 1536,
        timeout_seconds: int = 60,
        privacy_mode: str = "local_only",
    ) -> None:
        if privacy_mode == "local_only" and not _is_local_url(base_url):
            raise PrivacyViolationError(
                "External OpenAI-compatible embedding endpoint blocked by local_only mode"
            )
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.model_version = "openai_compat"
        self.dimension = dimension
        self.timeout_seconds = timeout_seconds

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(
                f"{self.base_url}/embeddings",
                headers=headers,
                json={"model": self.model_name, "input": texts},
            )
            resp.raise_for_status()
            data = sorted(resp.json()["data"], key=lambda item: item["index"])
            vectors = [[float(x) for x in item["embedding"]] for item in data]
        if vectors:
            self.dimension = len(vectors[0])
        return vectors


class SentenceTransformersEmbeddingProvider:
    """Optional local neural embedding provider (requires `.[ml]` extra)."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "sentence-transformers is not installed. Install with: uv pip install -e '.[ml]'"
            ) from exc
        self._model = SentenceTransformer(model_name)
        self.model_name = model_name
        self.model_version = "st"
        self.dimension = int(self._model.get_sentence_embedding_dimension())

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        embeddings = self._model.encode(texts, normalize_embeddings=True)
        return [row.tolist() for row in embeddings]


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    if cfg.embedding_provider == "local_hash":
        return LocalHashEmbeddingProvider(dimension=cfg.embedding_dimension)
    if cfg.embedding_provider == "ollama":
        return OllamaEmbeddingProvider(
            base_url=cfg.embedding_base_url,
            model_name=cfg.embedding_model,
            dimension=cfg.embedding_dimension,
            timeout_seconds=cfg.embedding_timeout_seconds,
            privacy_mode=cfg.privacy_mode,
        )
    if cfg.embedding_provider == "openai_compatible":
        return OpenAICompatibleEmbeddingProvider(
            base_url=cfg.embedding_base_url,
            api_key=cfg.embedding_api_key,
            model_name=cfg.embedding_model,
            dimension=cfg.embedding_dimension,
            timeout_seconds=cfg.embedding_timeout_seconds,
            privacy_mode=cfg.privacy_mode,
        )
    return SentenceTransformersEmbeddingProvider(model_name=cfg.embedding_model)
