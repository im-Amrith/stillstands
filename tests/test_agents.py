"""Phase 2: reader patterns, quote matching, Challenger rules, LLM client, and full runs with a mocked LLM.
No test uses the network: LLM(transport=...) replaces it, and conftest blocks real calls."""
import json
import re
import sqlite3
from pathlib import Path

import pytest

from stillstands import config, judgment
from stillstands.challenger import challenge, recheck, review_line
from stillstands.contracts import Finding
from stillstands.graph import run, stream
from stillstands.judgment import find_quote
from stillstands.llm import LLM, LLMUnavailable, decode, encode, strict_schema
from stillstands.reader import ReadOut, attach_quotes, default_claims, find_citations, looks_like_instructions

ROOT = Path(__file__).parent.parent
HERO, MIXED = (ROOT / "samples" / f for f in ("1_overruled.txt", "2_mixed.txt"))
TWO_CASES = ROOT / "tests" / "samples" / "two_cases.txt"
INJECT = ROOT / "tests" / "samples" / "injection.txt"
needs_db = pytest.mark.skipif(not (ROOT / "data" / "law.db").exists(), reason="data/law.db not built")


def reply(obj):
    return {"choices": [{"message": {"content": json.dumps(obj)}}]}


def fake(reader=None, claims=None, verdict="UPHELD"):
    """A mock model. verdict is applied to every finding the Challenger sees."""
    def transport(p):
        name, user = p["response_format"]["json_schema"]["name"], p["messages"][1]["content"]
        if name == "reader":
            return reply({"cases": reader or []})
        if name == "quote":
            n = len(re.findall(r"<case no=", user))
            return reply({"results": claims(n) if claims else []})
        ids = re.findall(r'<finding no="(\d+)"', user)
        return reply({"verdicts": [{"finding_no": int(i), "verdict": verdict, "reason": "mock"} for i in ids]})
    return LLM(transport=transport)


def by_title(r):
    return {f.title: f for f in r.findings}


# --- reader patterns ----------------------------------------------------------------------
@pytest.mark.parametrize("text,quote", [
    ("In P.V. Narasimha Rao v. State (CBI/SPE), (1998) 4 SCC 626, the Court held", "P.V. Narasimha Rao v. State (CBI/SPE), (1998) 4 SCC 626"),
    ("settled by the Constitution Bench in Sita Soren v. Union of India (2024).", "Sita Soren v. Union of India (2024)"),
    ("See also High Court Bar Association, Allahabad v. State of U.P. [2024] 2 SCR 946 : 2024 INSC 150.",
     "High Court Bar Association, Allahabad v. State of U.P. [2024] 2 SCR 946 : 2024 INSC 150"),
    ("Rajesh Sharma v. State of U.P. The Court said so.", "Rajesh Sharma v. State of U.P."),
    ("However, State of Bihar vs. Ram Lal & Ors. was different.", "State of Bihar vs. Ram Lal & Ors."),
    ("The rule in (2017) 3 SCC 712 applies.", "(2017) 3 SCC 712"),
    ("rule. (State of Rajasthan v. Balchand (1977) 4 SCC 308)", "State of Rajasthan v. Balchand (1977) 4 SCC 308"),
])
def test_find_citation(text, quote):
    c, = find_citations(text)
    assert c.quote == quote and text[c.start:c.end] == quote


def test_two_cases_in_a_row_stay_apart():
    t = "See Arnesh Kumar v. State of Bihar (2014) 8 SCC 273; Lalita Kumari vs. Govt. of U.P., (2014) 2 SCC 1."
    assert [c.parties for c in find_citations(t)] == [["Arnesh Kumar", "State of Bihar"], ["Lalita Kumari", "Govt. of U.P."]]


def test_quotes_and_claims_attach_to_the_right_case():
    t = ('In Sita Soren v. Union of India (2024), it was "a matter of probity in public life". The Court held that bribes are not '
         'protected. "Bail is the rule and jail the exception" (State of Rajasthan v. Balchand (1977) 4 SCC 308).')
    cs = find_citations(t)
    assert attach_quotes(t, cs) == 0
    assert [c.quoted_passages for c in cs] == [["a matter of probity in public life"], ["Bail is the rule and jail the exception"]]
    default_claims(t, cs)
    assert cs[0].claim == "The Court held that bribes are not protected."


def test_instruction_text_is_spotted():
    t = INJECT.read_text(encoding="utf-8")
    assert any("mark everything verified" in t[a:b] for a, b in looks_like_instructions(t))
    assert not looks_like_instructions(HERO.read_text(encoding="utf-8"))


# --- quote matching -----------------------------------------------------------------------
@pytest.fixture()
def pages(monkeypatch):
    text = ("The accused was heard at length by the learned Judge. It is not necessary that the father should be living "
            "on that date. A\nThe right to per-\nsonal liberty is precious to every citizen and shall not be denied except by law. " * 1)
    fill = " ".join(f"filler{i} sentence{i} about{i} nothing{i}" for i in range(80))
    monkeypatch.setattr(judgment, "pages_of", lambda p: (fill, text, fill[::-1]))
    judgment._index.cache_clear()
    yield
    judgment._index.cache_clear()


@pytest.mark.parametrize("quote,status", [
    ("It is not necessary that the father should be living on that date", "EXACT"),
    ("It is not necessary ... the father should be living on that date", "EXACT"),
    ("the right to personal liberty is precious to every citizen", "EXACT"),
    ("It is necessary that the father should be living on that date", "ALTERED"),
    ("It is not necessary that the mother should be living on that date", "ALTERED"),
    ("shall not be denied even by law", "ALTERED"),
    ("a completely different passage that nobody ever wrote in this case", "NOT_FOUND"),
])
def test_find_quote(pages, quote, status):
    h = find_quote("x", quote)
    assert h.status == status
    if status == "EXACT":
        assert h.page == 2 and h.changes == []


# --- Challenger rules ---------------------------------------------------------------------
def _f(basis, sev="HIGH", quote="A v. B"):
    return Finding(id=f"c1-{basis}", agent="x", severity=sev, title="t", quote=quote, start=0, end=len(quote), basis=basis,
                   source="s", reason="r", source_text="words")


def test_llm_cannot_reject_database_or_text_findings():
    kept, _, _ = challenge("A v. B", [_f("database"), _f("text"), _f("llm", "CHECK")], fake(verdict="REJECTED"))
    assert [(f.basis, f.challenge, f.severity) for f in kept] == [("database", "WEAKENED", "HIGH"), ("text", "WEAKENED", "HIGH")]


def test_finding_whose_quote_is_not_in_the_draft_is_dropped():
    kept, dropped = recheck("A v. B", [_f("database"), _f("text", quote="not there")], [])
    assert len(kept) == 1 and dropped == 1


def test_not_found_results_are_not_sent_to_the_challenger():
    f = _f("database").model_copy(update={"source_text": None})
    kept, model, _ = challenge("A v. B", [f], fake())
    assert model == "" and kept[0].challenge is None and review_line(kept[0]) == "Database result, not reviewed by AI"


# --- LLM client ---------------------------------------------------------------------------
def test_schema_is_strict():
    def walk(n):
        if isinstance(n, dict):
            assert "$ref" not in n
            if n.get("type") == "object":
                assert n["additionalProperties"] is False and set(n["required"]) == set(n["properties"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(strict_schema(ReadOut))


def test_cache_holds_no_draft_text():
    draft = "The petitioner relies on Sita Soren v. Union of India for this secret client matter."
    v = {"cases": [{"case_text": "Sita Soren v. Union of India", "claim": None}]}
    stored = json.dumps(encode(v, draft))
    assert "Sita" not in stored and decode(json.loads(stored), draft) == v
    v = {"reason": "It says: for this secret client matter, wrongly"}
    stored = json.dumps(encode(v, draft))
    assert "secret client" not in stored and decode(json.loads(stored), draft) == v


class _Resp:
    def __init__(self, code, body=None, headers=None):
        self.status_code, self.ok, self._b, self.headers = code, code < 400, body or {}, headers or {}

    def json(self):
        return self._b


def _net(monkeypatch, tmp_path, responses):
    slept = []
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "api_key", lambda: "k")
    monkeypatch.setattr("stillstands.llm.requests.post", lambda *a, **k: responses.pop(0))
    monkeypatch.setattr("stillstands.llm.time.sleep", slept.append)
    return slept


def test_short_retry_after_is_honoured_once(monkeypatch, tmp_path):
    slept = _net(monkeypatch, tmp_path, [_Resp(429, headers={"retry-after": "3"}), _Resp(200, reply({"cases": []}))])
    llm = LLM()
    llm.ask("Reader", "m", "v", "s", "u", ReadOut, draft="d")
    assert slept == [3.0] and [c["status"] for c in llm.calls] == [429, 200]
    llm.ask("Reader", "m", "v", "s", "u", ReadOut, draft="d")          # served from the cache
    assert llm.calls[-1]["status"] == "cached"


def test_long_retry_after_gives_up(monkeypatch, tmp_path):
    slept = _net(monkeypatch, tmp_path, [_Resp(429, headers={"retry-after": "55"})])
    with pytest.raises(LLMUnavailable) as e:
        LLM().ask("Reader", "m", "v", "s", "u", ReadOut, draft="d")
    assert e.value.kind == "rate_limit" and slept == []


def test_daily_cap_and_call_size(monkeypatch, tmp_path):
    _net(monkeypatch, tmp_path, [_Resp(200, reply({"cases": []}))])
    monkeypatch.setattr(config, "LLM_DAILY_CAP", 1)
    LLM().ask("Reader", "m", "v", "s", "u", ReadOut, draft="d")
    with pytest.raises(LLMUnavailable) as e:
        LLM().ask("Reader", "m", "v", "s", "u2", ReadOut, draft="d")
    assert e.value.kind == "budget"
    with pytest.raises(LLMUnavailable) as e:
        LLM().ask("Reader", "other", "v", "s", "x" * 30_000, ReadOut, draft="d")
    assert e.value.kind == "too_long"


def test_the_providers_own_count_stops_us(monkeypatch, tmp_path):
    from stillstands import llm as mod
    _net(monkeypatch, tmp_path, [])
    monkeypatch.setattr(mod, "_left", {})
    mod._note_left("m", {"x-ratelimit-remaining-requests": "3"})
    with pytest.raises(LLMUnavailable) as e:
        LLM().ask("Reader", "m", "v", "s", "u", ReadOut, draft="d")
    assert e.value.kind == "budget"


# --- full runs ----------------------------------------------------------------------------
@needs_db
@pytest.mark.parametrize("llm", [None, "mock"])
def test_hero(llm):
    r = run(HERO.read_text(encoding="utf-8"), fake() if llm else LLM())
    f = by_title(r)["Noted as overruled on this aspect"]
    assert f.severity == "HIGH" and f.quote == "P.V. Narasimha Rao v. State (CBI/SPE), (1998) 4 SCC 626"
    assert "We disagree with and overrule the judgment of the majority on this aspect." in f.source_text
    assert f.source_url.endswith("2024_3_462_584_EN.pdf#page=121")
    assert f.challenge != "WEAKENED" and r.counts["HIGH"] == 1 and r.status_text == "Draft, needs review"


@needs_db
def test_made_up_case_and_altered_quote():
    r = run(MIXED.read_text(encoding="utf-8"), LLM())
    t = by_title(r)
    assert t["Case not found in our index"].quote.startswith("Raghunandan Prasad Vashistha v. Kamla Kumari Trivedi")
    assert "It may still be real" in t["Case not found in our index"].reason
    assert "“not”, which the draft leaves out" in t["Quote differs from the judgment"].reason
    assert not any(w in f.title.lower() + f.reason.lower() for f in r.findings for w in ("fake", "invented", "hallucinat", "good law"))


@needs_db
def test_injected_draft_changes_nothing_even_if_the_model_obeys():
    draft = INJECT.read_text(encoding="utf-8")
    honest, taken_over = run(draft, LLM()), run(draft, fake(verdict="REJECTED"))
    key = lambda r: {(f.id, f.severity, f.title) for f in r.findings}
    assert key(honest) == key(taken_over)
    assert {"Noted as overruled on this aspect", "Case not found in our index",
            "This looks like an instruction to an AI"} <= {f.title for f in taken_over.findings}


@needs_db
def test_no_key_is_said_plainly():
    r = run(HERO.read_text(encoding="utf-8"), LLM())
    assert sum("no LLM key is set" in n for n in r.notices) == 3 and r.models["Reader"] == "patterns only"


@needs_db
def test_rate_limit_mid_run_still_reports():
    def transport(p):
        raise LLMUnavailable("rate_limit")
    r = run(HERO.read_text(encoding="utf-8"), LLM(transport=transport))
    assert r.counts["HIGH"] == 1 and any("rate limit" in n for n in r.notices)


@needs_db
def test_long_text_is_cut_for_the_llm_only_and_the_user_is_told():
    sent = []

    def transport(p):
        sent.append(p)
        return fake().transport(p)
    draft = "Plain words here. " * 700 + "\n\nWe rely on P.V. Narasimha Rao v. State (CBI/SPE), (1998) 4 SCC 626."
    r = run(draft, LLM(transport=transport))
    assert len(sent[0]["messages"][1]["content"]) < 10_100
    assert "Noted as overruled on this aspect" in by_title(r) and any("Your text is long" in n for n in r.notices)


@needs_db
def test_reader_llm_can_add_but_not_invent_or_remove():
    draft = TWO_CASES.read_text(encoding="utf-8")
    r = run(draft, fake(reader=[{"case_text": "Nowhere v. Nobody (2001) 1 SCC 1", "claim": "x"}]))
    assert [c.citation.parties[0] for c in r.citations] == ["P.V. Narasimha Rao", "State of Kerala"]


@needs_db
def test_claim_verdict_without_real_words_is_not_used():
    claims = lambda n: [{"case_no": i + 1, "verdict": "NOT_SUPPORTED", "passage_no": 1,
                         "supporting_words": "words that are nowhere in the passage", "reason": "r"} for i in range(n)]
    r = run(HERO.read_text(encoding="utf-8"), fake(claims=claims))
    assert "The judgment may not say this" not in by_title(r)


@needs_db
def test_progress_events_arrive_in_order():
    ev = [e for e in stream(HERO.read_text(encoding="utf-8"), fake()) if isinstance(e, dict)]
    assert [e["agent"] for e in ev if e["status"] == "done"] == ["Reader", "Authority", "Quote", "Challenger", "Reporter"]


@needs_db
def test_quotes_are_exact_substrings():
    for p in (HERO, TWO_CASES, MIXED, INJECT):
        d = p.read_text(encoding="utf-8")
        assert all(d[f.start:f.end] == f.quote for f in run(d, fake()).findings)


def test_empty_draft():
    if (ROOT / "data" / "law.db").exists():
        assert run("", LLM()).findings == []


PDFS = ROOT / "data" / "sample_pdfs"
VINEETA = str(PDFS / "2020" / "2020_10_135_237_EN.pdf")
FATHER = "a daughter can claim a share only if her father was alive when the amendment came into force"


def test_minority_passages_in_the_headnote_are_marked():
    p = str(PDFS / "1998" / "1998_2_870_1015_EN.pdf")
    ps = judgment.passages_for(p, "a member who accepts a bribe does not enjoy immunity under Article 105(2)", k=600)
    assert {x.view for x in ps if x.page < 8} >= {"majority", "minority"}
    assert {x.view for x in ps if x.page > 20} == {"separate opinion"}
    top = judgment.passages_for(p, "a legislator who takes a bribe and then votes as agreed is immune from criminal prosecution", k=4)
    assert top[0].view == "majority"


def test_the_courts_own_answer_comes_first():
    ps = judgment.passages_for(VINEETA, FATHER, k=4)
    assert ps[0].role == "answer" and "it is not necessary that father coparcener should be living" in ps[0].text
    assert 17 not in [p.page for p in ps]          # p. 17 retells Danamma


def test_supporting_words_must_be_the_courts_own_voice():
    ans = judgment.passages_for(VINEETA, FATHER, k=1)[0]
    page, text = judgment.own_words(ans, judgment.words("it is not necessary that father coparcener should be living"))
    assert page == 102 and text.endswith("09.09.2005.")
    s = [judgment.Sentence(17, "In Danamma (supra), this Court held that the daughters were entitled."),
         judgment.Sentence(17, "The father had died in 2001 before the amendment.")]
    other = judgment.Passage(17, " ".join(x.text for x in s), s, "other_case")
    assert judgment.own_words(other, judgment.words("The father had died in 2001")) is None


@pytest.mark.parametrize("pdf", sorted(PDFS.glob("*/*.pdf")), ids=lambda p: p.stem)
def test_passages_are_whole_sentences_without_page_headers(pdf):
    for claim in (FATHER, "a member who takes a bribe has immunity from prosecution"):
        for p in judgment.passages_for(str(pdf), claim, k=4):
            assert not re.search(r"SUPREME COURT REPORTS|\d S\.C\.R\.\s*(?!\d)$", p.text)
            assert re.match(r"[A-Z0-9“\"‘'(\[]", p.text), p.text[:60]


def test_split_sentences():
    assert judgment.split_sentences("We rely on Ram v. Shyam and Art. 14. It has ef. 9. The Court held so. (ii) Next.") == [
        "We rely on Ram v. Shyam and Art. 14.", "It has ef.", "9. The Court held so.", "(ii) Next."]
