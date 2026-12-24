"""Matcher, alias and treatment tests on a tiny in-memory index, plus the real index if built."""
import sqlite3
from pathlib import Path

import pytest

from stillstands.aliases import learn_aliases
from stillstands.bodytext import scan_pages
from stillstands.cites import extract
from stillstands.db import SCHEMA
from stillstands.match import NOT_FOUND_TEXT, match_citation, match_names
from stillstands.names import norm, tokens
from stillstands.treatment import get_treatment

FAKE = "Zorblatt Industries v. Quixotic Holdings"

CASES = [
    ("2009_13_1254_1264", "MOHD. IBRAHIM & ORS.", "STATE OF BIHAR & ANR.", "[2009] 13 S.C.R. 1254", "2009 INSC 1", 2009),
    ("2012_7_988_1010", "AMIT KAPOOR", "RAMESH CHANDER & ANR.", "[2012] 7 S.C.R. 988", "2012 INSC 2", 2012),
    ("2009_9_1_10", "K.K. AHUJA", "V.K. VORA & ANR.", "[2009] 9 S.C.R. 1", "2009 INSC 3", 2009),
    ("1990_1_1_5", "QUIXOTIC TRADERS", "STATE OF GOA", "[1990] 1 S.C.R. 1", "1990 INSC 4", 1990),
    ("1980_2_531_553", "STATE OF U.P.", "SYNTHETICS & CHEMICALS LTD.", "[1980] 2 S.C.R. 531", "1979 INSC 9", 1979),
    ("1998_2_870_1015", "P.V. NARASIMHA RAO", "STATE (CBI/SPE)", "[1998] 2 S.C.R. 870", "1998 INSC 5", 1998),
    ("2024_3_462_584", "SITA SOREN", "UNION OF INDIA", "[2024] 3 S.C.R. 462", "2024 INSC 6", 2024),
    ("2024_2_946_988", "HIGH COURT BAR ASSOCIATION, ALLAHABAD", "STATE OF U.P.", "[2024] 2 S.C.R. 946", "2024 INSC 7", 2024),
    ("2018_2_1045_1098", "ASIAN RESURFACING OF ROAD AGENCY PVT. LTD.", "CENTRAL BUREAU OF INVESTIGATION", "[2018] 2 S.C.R. 1045", "2018 INSC 8", 2018),
]


@pytest.fixture()
def con():
    c = sqlite3.connect(":memory:")
    c.executescript(SCHEMA)
    for cid, p, r, cite, nc, y in CASES:
        c.execute(
            "INSERT INTO cases(id, nc, title, petitioner, respondent, pet_norm, res_norm, citation, year, tar_year)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (cid, nc, f"{p} versus {r}", p, r, norm(p), norm(r), cite, y, y),
        )
    c.execute("INSERT INTO cases_fts(cases_fts) VALUES ('rebuild')")
    c.executemany("INSERT INTO coverage(year, cases, pdfs, parsed, partial) VALUES (?,?,?,?,?)",
                  [(2024, 1, 1, 1, 0), (2025, 1, 1, 1, 0), (2026, 1, 1, 1, 1)])
    # One unindexed case, printed in Sita Soren's Case Law Cited list.
    c.execute("INSERT INTO cited_elsewhere(pet_norm, res_norm, cites, cited_raw, citing_id) VALUES (?,?,?,?,?)",
              (" ".join(tokens("Kuldip Nayar")), " ".join(tokens("Union of India")), "(2006) 7 SCC 1",
               "Kuldip Nayar v. Union of India (2006) 7 SCC 1", "2024_3_462_584"))
    c.execute("INSERT INTO cited_elsewhere_fts(cited_elsewhere_fts) VALUES ('rebuild')")
    learn_aliases(c, [
        "Mohd. Ibrahim v. State of Bihar [2009] 13 SCR 1254 : (2009) 8 SCC 751",
        "Amit Kapoor v. Ramesh Chander [2012] 7 SCR 988 : (2012) 9 SCC 460",
        # Same SCC key printed next to two different SCR cases: ambiguous, must be dropped.
        "K K Ahuja v. V K Vora [2009] 9 SCR 1 : (2009) 10 SCC 48",
        "Quixotic Traders v. State of Goa [1990] 1 SCR 1 : (2009) 10 SCC 48",
    ])
    return c


# --- existence -------------------------------------------------------------------------
def test_made_up_case_matches_nothing(con):
    r = match_citation(con, FAKE)
    assert r.status == "NOT_FOUND" and r.case_id is None and r.candidates == []
    assert r.reason == NOT_FOUND_TEXT
    assert match_names(con, "Zorblatt Industries", "Quixotic Holdings").status == "NOT_FOUND"


def test_not_found_wording():
    assert NOT_FOUND_TEXT == ("Not found in our index of Supreme Court Reports. It may still be real. "
                              "Check manually.")


def test_scr_key_match(con):
    r = match_citation(con, "Mohd. Ibrahim v. State of Bihar [2009] 13 SCR 1254 : (2009) 8 SCC 751")
    assert (r.status, r.case_id, r.how) == ("MATCHED", "2009_13_1254_1264", "scr")


def test_scc_only_citation_resolves_through_alias(con):
    r = match_citation(con, "Mohd. Ibrahim v. State of Bihar, (2009) 8 SCC 751")
    assert (r.status, r.case_id, r.how) == ("MATCHED", "2009_13_1254_1264", "alias:SCC")


def test_ambiguous_alias_is_dropped(con):
    assert con.execute("SELECT COUNT(*) FROM aliases WHERE key='(2009) 10 SCC 48'").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM aliases WHERE key='(2012) 9 SCC 460'").fetchone()[0] == 1


def test_real_citation_with_wrong_names_is_not_matched(con):
    r = match_citation(con, "Prakash Joshi v. Municipal Board, Almora, (2009) 8 SCC 751")
    assert r.status == "POSSIBLE" and r.case_id is None and "do not match" in r.reason


def test_swapped_parties_still_match(con):
    r = match_citation(con, "Synthetics & Chemicals v. State of UP [1980] 2 SCR 531 : (1980) 2 SCC 441")
    assert (r.status, r.case_id) == ("MATCHED", "1980_2_531_553")


def test_name_match_with_initials_and_year(con):
    r = match_citation(con, "K K Ahuja v. V K Vora [2009] 9 SCR : (2009) 10 SCC 48")
    assert (r.status, r.case_id, r.how) == ("MATCHED", "2009_9_1_10", "names")


def test_one_side_only_is_never_matched(con):
    r = match_citation(con, "Amit Kapoor v. Union of India (2012)")
    assert r.status == "POSSIBLE" and r.case_id is None


def test_wrong_year_is_not_matched(con):
    r = match_citation(con, "Amit Kapoor v. Ramesh Chander (1975)")
    assert r.status == "POSSIBLE" and "not the year" in r.reason


def test_regional_report_year_is_read():
    from stillstands.match import years_in
    assert 2014 in years_in("Smt. Kamla Devi v. State of U.P. & Ors. 2014 (8) ADJ 525")


def test_cited_elsewhere_is_possible_not_found(con):
    r = match_citation(con, "Kuldip Nayar v. Union of India, (2006) 7 SCC 1")
    assert r.status == "POSSIBLE" and r.how == "cited_elsewhere" and r.case_id is None
    assert r.reason == "Not in our index, but cited in SITA SOREN versus UNION OF INDIA (2024)."


def test_report_citation_without_names_asks_for_name(con):
    r = match_citation(con, "(2017) 3 SCC 712")
    assert r.status == "NOT_FOUND" and "Add the case name" in r.reason


def test_cites_normalisation():
    keys = {(k.kind, k.key) for k in extract(
        "X v. Y [1997] 4 Suppl. SCR 56 : AIR (1965) SC 1269 : (1962) SCC Online SC 37 : [1988] 1 SCC 530")}
    assert keys == {("SCR", "[1997] SUPP. 4 S.C.R. 56"), ("AIR", "AIR 1965 SC 1269"),
                    ("SCC_ONLINE", "1962 SCC OnLine SC 37"), ("SCC", "(1988) 1 SCC 530")}


# --- treatment -------------------------------------------------------------------------
def _add(con, citing, cited, label, etype="case_law_cited", text="source"):
    con.execute("INSERT INTO treatments(citing_id, cited_id, cited_raw, label, label_raw, page, evidence_text,"
                " evidence_type) VALUES (?,?,?,?,?,?,?,?)", (citing, cited, "PV Narasimha Rao v. State (CBI/SPE)", label, label, 10, text, etype))


def test_overruled_wording_and_overruling_case(con):
    _add(con, "2024_3_462_584", "1998_2_870_1015", "overruled")
    t = get_treatment(con, "1998_2_870_1015")
    assert t.status == "OVERRULED_NOTED" and t.overruling_case is None
    assert t.summary == "Noted as overruled in SITA SOREN versus UNION OF INDIA (2024)."
    _add(con, "2024_3_462_584", "1998_2_870_1015", "overruled", "judgment_text",
         "We have considered the reasoning in PV Narasimha Rao (supra). We disagree with and overrule "
         "the judgment of the majority on this aspect.")
    t = get_treatment(con, "1998_2_870_1015")
    assert t.overruling_case == "2024_3_462_584" and "report of that judgment says it overrules it" in t.summary
    assert t.summary.startswith("Noted as overruled on this aspect in SITA SOREN")
    assert '"We disagree with and overrule the judgment of the majority on this aspect."' in t.summary


def test_overruling_sentence_about_another_case_is_not_used(con):
    _add(con, "2024_3_462_584", "1998_2_870_1015", "overruled")
    _add(con, "2024_3_462_584", "1998_2_870_1015", "overruled", "judgment_text",
         "The view in PV Narasimha Rao (supra) was cited. The decision in SMS Tea (supra) stands overruled.")
    t = get_treatment(con, "1998_2_870_1015")
    assert t.status == "OVERRULED_NOTED" and t.overruling_case is None and "SMS Tea" not in t.summary


def test_conflicting_labels_in_one_report_are_both_shown(con):
    _add(con, "2024_3_462_584", "2012_7_988_1010", "affirmed")
    _add(con, "2024_3_462_584", "2012_7_988_1010", "overruled")
    _add(con, "2024_2_946_988", "2012_7_988_1010", "relied on")
    t = get_treatment(con, "2012_7_988_1010")
    assert t.status == "OVERRULED_NOTED" and 'also marks it "affirmed"' in t.summary
    assert [e.label_raw for e in t.evidence] == ["overruled", "affirmed"]


def test_other_negative_shows_exact_label(con):
    _add(con, "2024_3_462_584", "2012_7_988_1010", "held not correct law")
    t = get_treatment(con, "2012_7_988_1010")
    assert t.status == "NEGATIVE_NOTED" and '"held not correct law"' in t.summary
    assert "overrul" not in t.summary.lower()


def test_text_only_overruling_words_are_caution_not_overruled(con):
    _add(con, "2024_3_462_584", "2012_7_988_1010", "overruled", "judgment_text",
         "The decision in Amit Kapoor stands overruled by the majority in another case.")
    t = get_treatment(con, "2012_7_988_1010")
    assert t.status == "CAUTION_NOTED" and t.overruling_case is None and "Check the passage" in t.summary


def test_reconsidered_is_caution_not_overruled(con):
    _add(con, "2024_2_946_988", "2018_2_1045_1098", "reconsidered")
    t = get_treatment(con, "2018_2_1045_1098")
    assert t.status == "CAUTION_NOTED" and "overrul" not in t.summary.lower()


def test_none_found_is_never_good_law(con):
    t = get_treatment(con, "2009_13_1254_1264")
    assert t.status == "NONE_FOUND"
    assert t.summary == "No negative treatment found in the years we cover (2024-2026; 2026 partial)."
    assert "good law" not in t.summary


def test_not_covered_when_no_later_year(con):
    con.execute("UPDATE cases SET year=2027 WHERE id='2009_13_1254_1264'")
    assert get_treatment(con, "2009_13_1254_1264").status == "NOT_COVERED"


# --- judgment text scanner -------------------------------------------------------------
def test_scanner_holding_mention_and_negation():
    pages = [
        "The holding in Chinnaiah (supra) that sub-classification is impermissible is overruled.",
        "He argued that overruling of long-settled law in PV Narasimha Rao (supra) is unwarranted.",
        "The judgment in Synthetics and Chemicals need not be overruled in relation to Section 18G.",
    ]
    hits = scan_pages(pages, ["chinnaiah", "narasimha rao", "synthetics"])
    by_page = {h.page: h for h in hits}
    assert by_page[1].holding and not by_page[1].negated
    assert not by_page[2].holding and not by_page[2].negated
    assert by_page[3].negated and not by_page[3].holding


def test_scanner_skips_case_law_cited_labels():
    hits = scan_pages(["PV Narasimha Rao v. State [1998] 2 SCR 870 – overruled."], ["narasimha rao"])
    assert hits == []


REAL_DB = Path(__file__).parent.parent / "data" / "law.db"


@pytest.mark.skipif(not REAL_DB.exists(), reason="data/law.db not built")
def test_made_up_case_matches_nothing_in_real_index():
    c = sqlite3.connect(REAL_DB)
    r = match_citation(c, FAKE)
    assert r.status == "NOT_FOUND" and r.candidates == []
