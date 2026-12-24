import json

import pytest
from fastapi.testclient import TestClient

from stillstands import app as web
from stillstands import config, load
from test_agents import HERO, INJECT, needs_db

pytestmark = needs_db


@pytest.fixture()
def client():
    web._seen.clear()
    web._ai.clear()
    return TestClient(web.app)


def lines(r):
    return [json.loads(x) for x in r.text.splitlines()]


def test_page_and_headers(client):
    r = client.get("/")
    assert r.status_code == 200 and "Vanga / Dattam Labs" in r.text and "CC BY 4.0" in r.text and "not legal advice" in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"]
    js = (config.ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert not any(x in js for x in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("))


def test_check_streams_progress_then_report(client):
    out = lines(client.post("/api/check", data={"text": HERO.read_text(encoding="utf-8")}))
    assert set(out[0]) == {"draft", "limit"} and out[0]["limit"] is None and out[-1]["report"]["status_text"] == "Draft, needs review"
    done = [e["agent"] for e in out[1:-1] if e["status"] != "started"]
    assert set(done) == {"Reader", "Authority", "Quote", "Compliance", "Challenger", "Reporter"}
    d = out[0]["draft"]
    assert all(d[f["start"]:f["end"]] == f["quote"] for f in out[-1]["report"]["findings"])


def test_bad_input_gets_a_plain_answer(client):
    for kw, code in (({"data": {"text": " "}}, 400), ({"files": {"file": ("a.docx", b"PK\x03\x04zz")}}, 400),
                     ({"data": {"sample": "../../.env"}}, 404), ({"files": {"file": ("a.txt", b"x" * (load.MAX_BYTES + 300_000))}}, 413)):
        r = client.post("/api/check", **kw)
        assert r.status_code == code and r.json()["error"].endswith((".", "!"))


def test_nothing_is_stored_or_logged(client, capfd, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    before = {p for p in config.ROOT.rglob("*") if p.is_file() and not {".venv", ".git", "__pycache__", ".pytest_cache"} & set(p.parts)}
    client.post("/api/check", data={"text": "UNIQUEWORD42 " + INJECT.read_text(encoding="utf-8")})
    after = {p for p in config.ROOT.rglob("*") if p.is_file() and not {".venv", ".git", "__pycache__", ".pytest_cache"} & set(p.parts)}
    assert before == after and not list(tmp_path.rglob("*.json"))
    assert "UNIQUEWORD42" not in "".join(capfd.readouterr())


def test_an_internal_error_does_not_leak_text(client, monkeypatch, capfd):
    def boom(draft, llm):
        raise RuntimeError(draft)
        yield
    monkeypatch.setattr(web, "stream", boom)
    r = client.post("/api/check", data={"text": "SECRETWORD in a long enough draft"})
    assert "error" in lines(r)[-1] and "SECRETWORD" not in json.dumps(lines(r)[1:]) + "".join(capfd.readouterr())


def test_too_many_checks_are_refused(client, monkeypatch):
    monkeypatch.setattr(web, "PER_CLIENT", 1)
    client.post("/api/check", data={"text": "A short draft with no cases in it."})
    assert client.post("/api/check", data={"text": "A short draft with no cases in it."}).status_code == 429


def test_ai_limits_say_so_and_the_check_still_works(client, monkeypatch):
    calls = []
    monkeypatch.setattr(config, "api_key", lambda: "x")
    monkeypatch.setattr("stillstands.llm.requests.post", lambda *a, **k: calls.append(1) or (_ for _ in ()).throw(AssertionError("called")))
    monkeypatch.setattr(web, "AI_PER_VISITOR", 0)
    out = lines(client.post("/api/check", data={"text": HERO.read_text(encoding="utf-8")}))
    assert "AI checks for today" in out[0]["limit"] and not calls
    assert out[-1]["report"]["counts"]["HIGH"] == 1 and any("today's AI checks" in n for n in out[-1]["report"]["notices"])
    monkeypatch.setattr(web, "AI_PER_VISITOR", 5)
    monkeypatch.setattr(web, "AI_PER_DAY", 0)
    assert "free site has used" in lines(client.post("/api/check", data={"text": HERO.read_text(encoding="utf-8")}))[0]["limit"] and not calls


def test_ai_limit_counts_per_visitor():
    web._ai.clear()
    assert [web._ai_off("a") for _ in range(web.AI_PER_VISITOR + 1)] == [""] * web.AI_PER_VISITOR + ["visitor_limit"]
    assert web._ai_off("b") == ""
    web._ai.clear()


def test_visitor_address_cannot_be_set_by_hand_off_render(monkeypatch):
    class R:
        client = type("C", (), {"host": "10.0.0.1"})
        headers = {"cf-connecting-ip": "1.2.3.4"}
    monkeypatch.delenv("RENDER", raising=False)
    a = web._visitor(R)
    R.headers = {"cf-connecting-ip": "5.6.7.8"}
    assert web._visitor(R) == a and "10.0.0.1" not in a


def test_health(client, monkeypatch, tmp_path):
    assert client.get("/health").json() == {"status": "ok"}
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "none.db")
    assert client.get("/health").status_code == 503


def test_no_queue_leak(client):
    lines(client.post("/api/check", data={"text": "A short draft with no cases in it."}))
    assert web._waiting == 0


def test_approval_needs_a_name(client):
    assert client.post("/api/approve", json={"name": " 1 "}).status_code == 400
    a = client.post("/api/approve", json={"name": "  Test   Person "}).json()
    assert a["approved_by"] == "Test Person" and a["approved_at"]


@pytest.mark.parametrize("s", web.SAMPLE_INFO)
def test_saved_samples_match_their_draft(client, s):
    r = client.get(f"/api/samples/{s}").json()
    assert r["report"]["status_text"] == "Draft, needs review" and r["report"]["approved_by"] is None
    assert all(r["draft"][f["start"]:f["end"]] == f["quote"] for f in r["report"]["findings"])
    assert not any(e["status"] == "limited" for e in r["events"])
