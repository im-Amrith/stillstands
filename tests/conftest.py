import pytest


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch, tmp_path):
    """Tests never spend LLM calls: no key, and a real request fails loudly."""
    from stillstands import config

    monkeypatch.setattr(config, "api_key", lambda: "")
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)       # no test writes to the real call log

    def boom(*a, **k):
        raise AssertionError("a test tried to call the LLM")
    monkeypatch.setattr("stillstands.llm.requests.post", boom)
