from __future__ import annotations

import hashlib
from collections.abc import Iterable

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage


def fake_chat_model(*responses: str | AIMessage) -> GenericFakeChatModel:
    """Fake determinista solo para tests; jamás se usa en una captura."""
    messages = (
        response if isinstance(response, AIMessage) else AIMessage(response)
        for response in responses
    )
    return GenericFakeChatModel(messages=messages)


class DeterministicEmbeddings(Embeddings):
    """Embeddings estables y pequeños para probar aislamiento y búsquedas."""

    dimensions = 8

    def _embed(self, text: str) -> list[float]:
        raw = hashlib.sha256(text.encode("utf-8")).digest()[: self.dimensions]
        return [round((value - 127.5) / 127.5, 6) for value in raw]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


def finite_messages(values: Iterable[str]) -> GenericFakeChatModel:
    return fake_chat_model(*values)
