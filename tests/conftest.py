import pytest


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    """Tests never spend LLM calls: no key, and a real request fails loudly."""
    from stillstands import config

    monkeypatch.setattr(config, "api_key", lambda: "")

    def boom(*a, **k):
        raise AssertionError("a test tried to call the LLM")
    monkeypatch.setattr("stillstands.llm.requests.post", boom)
