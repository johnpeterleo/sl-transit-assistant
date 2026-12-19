import socket

import pytest

from helpers import FIXTURES, fake_encode
from src.retrieval import index
from src.tools.search_tool import set_index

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
