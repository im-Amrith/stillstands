"""SQLite schema and helpers for data/law.db."""
from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id            TEXT PRIMARY KEY,   -- bucket 'path', e.g. 2024_7_813_822 (one PDF)
    nc            TEXT,               -- neutral citation, e.g. '2024 INSC 529'
    title         TEXT,
    petitioner    TEXT,
    respondent    TEXT,
    pet_norm      TEXT,               -- normalised (petitioner or title's left side)
    res_norm      TEXT,
    citation      TEXT,               -- e.g. '[2024] 7 S.C.R. 813'
    decision_date TEXT,               -- ISO yyyy-mm-dd
    year          INTEGER,            -- decision year
    judge         TEXT,
    disposal      TEXT,
    cnr           TEXT,
    tar_year      INTEGER             -- bucket year partition holding the PDF
);
CREATE INDEX IF NOT EXISTS cases_citation ON cases(citation);
CREATE INDEX IF NOT EXISTS cases_year ON cases(year);
CREATE VIRTUAL TABLE IF NOT EXISTS cases_fts USING fts5(
    pet_norm, res_norm, title, citation, nc,
    content='cases', content_rowid='rowid', tokenize='unicode61'
);
CREATE TABLE IF NOT EXISTS treatments (
    citing_id     TEXT NOT NULL,      -- cases.id of the judgment whose report lists the link
    cited_id      TEXT,               -- cases.id if the cited case matched our index, else NULL
    cited_raw     TEXT NOT NULL,      -- the citation exactly as printed
    label         TEXT NOT NULL,      -- normalised label, e.g. 'overruled', 'relied on'
    label_raw     TEXT,               -- label exactly as printed
    page          INTEGER,            -- 1-based PDF page of the source text
    evidence_text TEXT NOT NULL       -- the source line(s) it came from
);
CREATE INDEX IF NOT EXISTS treatments_cited ON treatments(cited_id);
CREATE INDEX IF NOT EXISTS treatments_citing ON treatments(citing_id);
CREATE TABLE IF NOT EXISTS coverage (
    year   INTEGER PRIMARY KEY,
    pdfs   INTEGER,
    parsed INTEGER,
    failed INTEGER
);
"""


def connect(path: str = "data/law.db") -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con
