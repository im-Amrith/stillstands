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
    evidence_text TEXT NOT NULL,      -- the source line(s) it came from
    evidence_type TEXT NOT NULL DEFAULT 'case_law_cited'
                                      -- 'case_law_cited': label printed in the report's Case Law Cited list
                                      -- 'judgment_text': explicit overruling words in the judgment body
);
-- One row per (later judgment, cited case) the later report labels 'overruled' or its text overrules. Built by
-- scripts/audit_overruling.py. No row for a printed 'overruled' label means: we could not tell whose view it was.
CREATE TABLE IF NOT EXISTS overrulings (
    citing_id   TEXT NOT NULL,
    cited_id    TEXT NOT NULL,
    opinion     TEXT NOT NULL,        -- 'court' (majority or unanimous) | 'dissent' | 'unclear'
    opinion_why TEXT,
    kind        TEXT NOT NULL,        -- 'SELF': its own text overrules | 'REPORTED': says another case did | 'NOTED': label only
    partial     INTEGER NOT NULL DEFAULT 0,
    sentence    TEXT,                 -- whole sentence(s), verbatim
    page        INTEGER,
    by_id       TEXT,                 -- REPORTED: the judgment that overruled it, if it is in our index
    by_text     TEXT,                 -- REPORTED: its name as printed
    PRIMARY KEY (citing_id, cited_id)
);
CREATE INDEX IF NOT EXISTS overrulings_cited ON overrulings(cited_id);
CREATE INDEX IF NOT EXISTS treatments_cited ON treatments(cited_id);
CREATE INDEX IF NOT EXISTS treatments_citing ON treatments(citing_id);
CREATE TABLE IF NOT EXISTS coverage (
    year    INTEGER PRIMARY KEY,      -- bucket year partition
    cases   INTEGER,                  -- rows in the cases table from this partition
    pdfs    INTEGER,                  -- NULL until the year's PDFs are parsed
    parsed  INTEGER,
    no_section INTEGER,
    failed  INTEGER,
    partial INTEGER NOT NULL DEFAULT 0  -- 1 = year still being published (2026)
);
-- Parallel citations seen next to an SCR/INSC citation that resolved to one case.
CREATE TABLE IF NOT EXISTS aliases (
    key     TEXT PRIMARY KEY,         -- normalised, e.g. '(2009) 8 SCC 751', 'AIR 1976 SC 2'
    kind    TEXT NOT NULL,            -- 'SCC' | 'AIR' | 'INSC' | 'SCC_ONLINE'
    case_id TEXT NOT NULL,
    seen    INTEGER NOT NULL          -- how many Case Law Cited entries showed this pairing
);
-- Cited cases that did not resolve to our index, kept so we can say "cited in X".
CREATE TABLE IF NOT EXISTS cited_elsewhere (
    pet_norm  TEXT,
    res_norm  TEXT,
    cites     TEXT,                   -- normalised citation keys, ' | ' separated
    cited_raw TEXT NOT NULL,
    citing_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS cited_elsewhere_citing ON cited_elsewhere(citing_id);
CREATE VIRTUAL TABLE IF NOT EXISTS cited_elsewhere_fts USING fts5(
    pet_norm, res_norm, cites, content='cited_elsewhere', content_rowid='rowid', tokenize='unicode61'
);
"""


def connect(path: str = "data/law.db") -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con
