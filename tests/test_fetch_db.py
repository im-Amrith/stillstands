import importlib.util
import io

import pytest

from stillstands import config


@pytest.fixture()
def mod(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("fetch_db", config.ROOT / "scripts" / "fetch_db.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "DB", tmp_path / "law.db")
    monkeypatch.setenv("LAW_DB_URL", "https://example.invalid/law.db")
    monkeypatch.setattr(m.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"abc"))
    return m


def test_right_hash_is_kept_and_wrong_hash_fails_the_build(mod, monkeypatch):
    with pytest.raises(SystemExit, match="wrong SHA-256"):
        mod.main()
    assert not mod.DB.exists() and not mod.DB.with_suffix(".part").exists()
    monkeypatch.setattr(mod, "WANT", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    mod.main()
    assert mod.DB.read_bytes() == b"abc"
