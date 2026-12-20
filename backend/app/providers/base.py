from typing import Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    model_name: str
    model_version: str
    dimension: int

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into normalized float vectors."""
        ...


@runtime_checkable
class LLMProvider(Protocol):
    model_name: str

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.2,
    ) -> str:
        """Generate a completion for the given prompt."""
        ...
