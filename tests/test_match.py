"""Matcher tests: a tiny in-memory index, plus the real index when it has been built."""
import sqlite3
from pathlib import Path

import pytest

from stillstands.db import SCHEMA
from stillstands.match import match_citation, match_names
from stillstands.names import norm

FAKE = "Zorblatt Industries v. Quixotic Holdings"


@pytest.fixture()
def con():
    c = sqlite3.connect(":memory:")
    c.executescript(SCHEMA)
    rows = [
        ("2009_13_1254_1264", "MOHD. IBRAHIM & ORS.", "STATE OF BIHAR & ANR.", "[2009] 13 S.C.R. 1254", "2009 INSC 1", 2009),
        ("2012_7_988_1010", "AMIT KAPOOR", "RAMESH CHANDER & ANR.", "[2012] 7 S.C.R. 988", "2012 INSC 2", 2012),
        ("2009_9_1_10", "K.K. AHUJA", "V.K. VORA & ANR.", "[2009] 9 S.C.R. 1", "2009 INSC 3", 2009),
        ("1990_1_1_5", "QUIXOTIC TRADERS", "STATE OF GOA", "[1990] 1 S.C.R. 1", "1990 INSC 4", 1990),
    ]
    for cid, p, r, cite, nc, y in rows:
        c.execute(
            "INSERT INTO cases(id, nc, title, petitioner, respondent, pet_norm, res_norm, citation, year, tar_year)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (cid, nc, f"{p} versus {r}", p, r, norm(p), norm(r), cite, y, y),
        )
    c.execute("INSERT INTO cases_fts(cases_fts) VALUES ('rebuild')")
    return c


def test_made_up_case_matches_nothing(con):
    r = match_citation(con, FAKE)
    assert r.status == "NOT_FOUND" and r.case_id is None and r.candidates == []
    assert match_names(con, "Zorblatt Industries", "Quixotic Holdings").status == "NOT_FOUND"


def test_scr_key_match(con):
    r = match_citation(con, "Mohd. Ibrahim v. State of Bihar [2009] 13 SCR 1254 : (2009) 8 SCC 751")
    assert (r.status, r.case_id, r.how) == ("MATCHED", "2009_13_1254_1264", "scr")


def test_name_match_with_initials_and_year(con):
    r = match_citation(con, "K K Ahuja v. V K Vora [2009] 9 SCR : (2009) 10 SCC 48")
    assert (r.status, r.case_id, r.how) == ("MATCHED", "2009_9_1_10", "names")


def test_one_side_only_is_never_matched(con):
    r = match_citation(con, "Amit Kapoor v. Union of India (2012) 9 SCC 460")
    assert r.status == "POSSIBLE" and r.case_id is None


def test_wrong_year_is_not_matched(con):
    r = match_citation(con, "Amit Kapoor v. Ramesh Chander (1975) 9 SCC 460")
    assert r.status != "MATCHED"


REAL_DB = Path(__file__).parent.parent / "data" / "law.db"


@pytest.mark.skipif(not REAL_DB.exists(), reason="data/law.db not built")
def test_made_up_case_matches_nothing_in_real_index():
    c = sqlite3.connect(REAL_DB)
    r = match_citation(c, FAKE)
    assert r.status == "NOT_FOUND" and r.candidates == []
