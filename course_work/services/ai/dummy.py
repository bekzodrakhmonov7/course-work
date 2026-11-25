"""The clients of a provider of kind "dummy": an answering model that answers every request with a fixed text, and an
embedding model that gives every text the same fixed vector. They send nothing anywhere; they take the arguments the
factory gives any kind's client (model, key, address, temperature) and use none of them."""

from __future__ import annotations

from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

ANSWER = "This is the fixed answer of the dummy provider."
VECTOR = [1.0] * 16


class DummyChatModel(BaseChatModel):
    """Answers every request with `ANSWER`."""

    model: str = "dummy"
    api_key: str | None = None
    base_url: str | None = None
    temperature: float | None = None

    @property
    def _llm_type(self) -> str:
        return "dummy"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=ANSWER))])

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs: Any):
        yield ChatGenerationChunk(message=AIMessageChunk(content=ANSWER))


class DummyEmbeddings(Embeddings):
    """Gives every text `VECTOR`."""

    def __init__(self, model: str = "dummy", api_key: str | None = None, base_url: str | None = None) -> None:
        self.model = model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [list(VECTOR) for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return list(VECTOR)
