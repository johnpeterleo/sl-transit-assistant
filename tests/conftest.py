import re
import socket
import zlib
from pathlib import Path

import numpy as np
import pytest

from src.retrieval import index
from src.tools.search_tool import set_index

FIXTURES = Path(__file__).parent / "fixtures" / "documents"
DIMENSIONS = 64


def fake_encode(texts: list[str]) -> np.ndarray:
    """Deterministic stand-in for the model: hashed bag of words, normalized."""
    vectors = np.zeros((len(texts), DIMENSIONS), dtype=np.float32)
    for row, text in enumerate(texts):
        for word in re.findall(r"\w+", text.lower()):
            # crc32, because hash() differs between Python processes.
            vectors[row, zlib.crc32(word.encode("utf-8")) % DIMENSIONS] += 1
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(norms, 1e-12)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Fail any test that reaches for the network or the real model."""
    def refuse(*args, **kwargs):
        raise AssertionError("Tests must not use the network or load a model")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(index, "load_model", refuse)
    yield
    set_index(None)


@pytest.fixture
def fixture_index(tmp_path):
    return index.HybridIndex.from_folder(FIXTURES, encode=fake_encode, cache_dir=tmp_path)
