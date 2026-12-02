from __future__ import annotations

import pytest

from tests.fakes import DeterministicEmbeddings, fake_chat_model


@pytest.fixture
def deterministic_chat():
    return fake_chat_model("respuesta uno", "respuesta dos")


@pytest.fixture
def deterministic_embeddings() -> DeterministicEmbeddings:
    return DeterministicEmbeddings()
