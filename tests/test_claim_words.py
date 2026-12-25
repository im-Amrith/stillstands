"""Why an AI answer about a claim is refused, and numbers that a scan misread."""
import json

import pytest

from stillstands import judgment, quotes
from stillstands.judgment import Passage, Sentence, flat, words
from stillstands.quotes import ClaimResult, _check_words

PAGE = ("The alleged bribe takers had the protection of Article I 05 (2) and were not answerable in a court of law. The Act of l989 and rule 1O apply. "
        "The appeal by the State must therefore fail on this ground alone.")


def passage(text, role="answer", view=None):
    return Passage(1, text, [Sentence(1, s) for s in judgment.split_sentences(text)], role, view)


def answer(text, verdict="SUPPORTED", no=1):
    return ClaimResult(case_no=1, verdict=verdict, passage_no=no, supporting_words=text, reason="r")


@pytest.fixture
def pdf(monkeypatch):
    """A one-page 'judgment' without a file."""
    judgment._index.cache_clear()
    monkeypatch.setattr(judgment, "pages_of", lambda path: (PAGE,))
    yield "x.pdf"
    judgment._index.cache_clear()


@pytest.mark.parametrize("scan,clean", [("Article I 05 (2)", "Article 105(2)"), ("Article l05", "Article 105"), ("Act of l989", "Act of 1989"),
                                        ("rule 1O", "rule 10"), ("section 3O2", "section 302")])
def test_misread_digits_are_the_same_number(scan, clean):
    assert flat(words(scan)) == flat(words(clean))


@pytest.mark.parametrize("a,b", [("Article 105", "Article 106"), ("Article I 05", "Article 205"), ("Part I 20 days", "Part 120 days"),
                                 ("clause i of", "clause 1 of"), ("oil", "011"), ("Schedule I", "Schedule 1")])
def test_different_numbers_and_real_words_stay_different(a, b):
    assert flat(words(a)) != flat(words(b))


def test_quote_check_ignores_misread_digits_but_not_other_numbers(pdf):
    q = "had the protection of Article {} (2) and were not answerable in a court of law"
    assert judgment.find_quote(pdf, q.format(105)).status == "EXACT"
    assert judgment.find_quote(pdf, q.format(106)).status == "ALTERED"
    assert judgment.find_quote(pdf, q.format(205)).status == "ALTERED"


def test_an_answer_that_quotes_a_misread_number_is_used(pdf):
    page, text = _check_words(answer("had the protection of Article 105(2) and were not answerable"), [passage(PAGE)], pdf)
    assert page == 1 and "Article I 05 (2)" in text                      # shown as the PDF prints it


def test_each_refusal_has_its_reason(pdf):
    p = passage(PAGE)
    other = passage("Nothing about that is said in this passage at all.")
    assert _check_words(answer("too short"), [p], pdf) == "no_words"
    assert _check_words(answer("the members of the house were rightly convicted by the trial judge"), [p], pdf) == "not_in_judgment"
    assert _check_words(answer("The appeal by the State must therefore fail"), [other], pdf) == "other_passage"
    assert _check_words(answer("The appeal by the State must therefore fail", "NOT_SUPPORTED"), [passage(PAGE, view="separate opinion")], pdf) == "separate_opinion"
    assert _check_words(answer("The appeal by the State must therefore fail"), [passage(PAGE, view="minority")], pdf) == "separate_opinion"
    argued = passage("Learned counsel submitted that the appeal by the State must fail.", role="argument")
    assert _check_words(answer("the appeal by the State must fail"), [argued], pdf) == "not_courts_voice"


def test_the_saved_reason_holds_no_text(tmp_path, monkeypatch):
    monkeypatch.setattr(quotes.config, "CACHE_DIR", tmp_path)
    quotes._record_refusal("1998_2_870_1015", answer("secret words from the draft"), "scan_error")
    row = json.loads((tmp_path / "claim_refusals.jsonl").read_text(encoding="utf-8"))
    assert set(row) == {"ts", "case_id", "verdict", "passage_no", "refused"} and row["refused"] == "scan_error"
