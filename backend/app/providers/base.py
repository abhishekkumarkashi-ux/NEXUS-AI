from typing import Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    model_name: str
    model_version: str
    dimension: int

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into normalized float vectors."""
        ...
