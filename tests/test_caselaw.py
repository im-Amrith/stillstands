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
