"""Parser tests on text saved from three real 2025 Digital SCR PDFs (via extract_text)."""
from pathlib import Path

import pytest

from stillstands.caselaw import NoSection, parse_case_law

SAMPLES = Path(__file__).parent / "samples"


def load(prefix: str) -> str:
    (path,) = SAMPLES.glob(f"{prefix}__*.txt")
    return path.read_text(encoding="utf-8")


def test_simple_two_groups():
    links = parse_case_law(load("simple"))
    assert [(l.cited_raw.split(" [")[0], l.label) for l in links] == [
        ("Mohd. Ibrahim v. State of Bihar", "relied on"),
        ("Vijayasarathy and Anr. v. Sudha Seetharam and Anr.", "referred to"),
        ("M/s Neeharika Infrastructure Pvt. Ltd. v. State of Maharashtra and Ors.", "referred to"),
        ("Amit Kapoor v. Ramesh Chander and Anr.", "referred to"),
    ]
    assert all(l.page == 2 for l in links)
    assert links[0].evidence_text.endswith("– relied on.")
    # Line breaks inside a citation are joined.
    assert "[2009] 13 SCR 1254 : (2009) 8 SCC 751" in links[0].cited_raw


def test_page_break_and_overruled():
    links = parse_case_law(load("page_break_overruled"))
    assert len(links) == 31
    by_name = {l.cited_raw.split(" [")[0].split(",")[0]: l for l in links}
    # Citation split across pages 3/4 by the running header is rejoined, header text dropped.
    ap = by_name["A P Electrical Equipment Corporation v. Tahsildar"]
    assert "[2025] 2 SCR 1625" in ap.cited_raw
    assert "Supreme Court Reports" not in ap.cited_raw
    assert ap.page == 3 and ap.label == "referred to"
    overruled = [l for l in links if l.label == "overruled"]
    assert [l.cited_raw.split(",")[0] for l in overruled] == [
        "Prana Educational and Charitable Trust v. State of Kerala",
        "Dadasaheb Rawal Co-op. Bank of Dondaicha Ltd. v. Ramesh s/o Jawrilal Jain",
        "Mukund s/o Manohar Wazalwar v. Eknath s/o Bajirao Hatwar (Dead) through his L.R. Durwas Eknath Hatwar",
        "Bijaya Manjari Satpathy v. State of Orissa",
        "Abraham Memorial Educational Trust v. Suresh Babu",
    ]
    assert all(l.page == 4 for l in overruled)
    assert links[-1].cited_raw == "Salomon v. A Salomon and Co. Ltd. [1897] AC 22"


def test_capitalised_labels():
    links = parse_case_law(load("capitalised_labels"))
    assert [l.label for l in links] == ["relied on"] * 4 + ["distinguished"]
    assert [l.label_raw for l in links][-1] == "Distinguished"
    assert links[1].cited_raw.startswith("Bambhaniya Sagar Vasharambhai v. Union of India")
    assert "List of Acts" not in links[-1].evidence_text


def test_no_section():
    with pytest.raises(NoSection):
        parse_case_law("Headnotes\nSomething\nList of Acts\nPenal Code, 1860.")


# --- older print layout (2023 and earlier) -------------------------------------------
from stillstands.caselaw import parse_old_headnotes  # noqa: E402


def test_old_layout_uses_headnote_list_not_table():
    links = parse_old_headnotes(load("old_overruled_table_mismatch"))
    # The inline list names SH Medical Centre; the table row below it printed a different
    # citation ((2017) 14 SCC 533). We take the inline list.
    assert [(l.cited_raw, l.label, l.label_raw) for l in links] == [
        ("SH Medical Centre Hospital v. State of Kerala (2014) 11 SCC 381", "overruled", "Overruled")]
    assert links[0].page == 1


def test_old_layout_label_without_full_stop():
    links = parse_old_headnotes(load("old_no_full_stop"))
    assert [(l.cited_raw, l.label) for l in links] == [
        ("State of U.P. & Ors. v. Chandra Prakash Pandey & Ors (2001) 4 SCC 78 : [2001] 2 SCR 506", "relied on")]


def test_old_layout_ignores_headnote_prose():
    text = ("Penal Code, 1860 – s.420 – Quashing of FIR – Appeal allowed.\x1e\n"
            "Held: the dispute is civil – ss.468, 469.\x1e\n"
            "Amit Kapoor v. Ramesh Chander (2012) 9 SCC 460 – referred to.")
    links = parse_old_headnotes(text)
    assert [l.cited_raw for l in links] == ["Amit Kapoor v. Ramesh Chander (2012) 9 SCC 460"]


def test_label_with_qualifier_and_no_space_before_dash():
    text = ("Case Law Cited\nTika Ramji v. State of Uttar Pradesh [1956] 1 SCR 393 – held not good law "
            "(insofar as the requirement of a notified order).\nBharat Coking Coal Ltd. v. State of Bihar "
            "[1990] 3 SCR 744 : (1990) 4 SCC 557– relied on.\nList of Acts\n")
    links = parse_case_law(text)
    assert [(l.label, l.label_raw) for l in links] == [
        ("held not good law", "held not good law (insofar as the requirement of a notified order)"),
        ("relied on", "relied on")]


def test_unlabelled_list_is_kept_as_unlabelled():
    text = ("Case Law Cited\nAssociation for Democratic Reforms & Anr. v. Union of \nIndia & Ors. "
            "[2024] 2 SCR 420 : 2024 INSC 113\nList of Keywords\n")
    (link,) = parse_case_law(text)
    assert link.label == "unlabelled" and link.label_raw == ""
