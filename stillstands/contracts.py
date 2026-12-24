"""Data contracts shared by every agent. FROZEN 24 Dec 2026: change only with the owner's OK.

Phase 2/3 branches may not edit this file.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

MatchStatus = Literal["MATCHED", "POSSIBLE", "NOT_FOUND"]
TreatmentStatus = Literal[
    "OVERRULED_NOTED",          # a later report labels it 'overruled'
    "PARTLY_OVERRULED_NOTED",   # 'partly overruled' / 'overruled to an extent'
    "DOUBTED",                  # 'doubted', 'requires to be reconsidered' ...
    "NEGATIVE_NOTED",           # 'per incuriam', 'held not correct law', 'not approved' ...: exact label shown
    "CAUTION_NOTED",            # 'reconsidered', 'held not binding' ...: limits it, does not say it is wrong
    "NONE_FOUND",               # no negative label in the years we cover. Never shown as 'good law'
    "NOT_COVERED",              # no parsed year after the case: we cannot say anything
]
Severity = Literal["HIGH", "CHECK", "INFO"]
Challenge = Literal["UPHELD", "WEAKENED", "REJECTED"]
EvidenceType = Literal["case_law_cited", "judgment_text"]
Basis = Literal["database", "text", "llm"]


class Citation(BaseModel):
    """A citation found in the draft. quote/start/end locate it: draft[start:end] == quote."""
    id: str
    quote: str
    start: int
    end: int
    parties: list[str] = Field(default_factory=list)   # [petitioner, respondent] as written
    year: int | None = None
    reporter_cite: str | None = None                   # e.g. '(2009) 8 SCC 751'
    claim: str | None = None                           # what the draft says the case holds
    quoted_passages: list[str] = Field(default_factory=list)   # text the draft puts in quotes from the case


class Match(BaseModel):
    status: MatchStatus
    case_id: str | None = None          # only when MATCHED
    candidates: list[str] = Field(default_factory=list)
    reason: str
    how: str = ""                       # 'scr', 'insc', 'alias:SCC', 'names', 'cited_elsewhere', ...
    cited_in: list[str] = Field(default_factory=list)   # for 'cited_elsewhere': citing case ids


class Evidence(BaseModel):
    citing_id: str
    citing_title: str
    citing_year: int
    label_raw: str                      # exactly as printed, e.g. 'held not correct law'
    category: str                       # stillstands.labels category
    evidence_type: EvidenceType
    page: int | None
    text: str                           # the printed source text, verbatim
    pdf_url: str


class Treatment(BaseModel):
    status: TreatmentStatus
    summary: str                        # wording per CLAUDE.md, e.g. 'Noted as overruled in X (2024)'
    overruling_case: str | None = None  # set only if that case's own text says it overrules
    evidence: list[Evidence] = Field(default_factory=list)
    years_covered: list[int] = Field(default_factory=list)
    partial_years: list[int] = Field(default_factory=list)


class Finding(BaseModel):
    id: str
    agent: str
    severity: Severity
    title: str
    quote: str                          # exact substring of the draft, or the finding is dropped
    start: int                          # draft[start:end] == quote
    end: int
    citation_id: str | None = None
    basis: Basis = "database"           # what the finding rests on. An LLM can never drop database/text findings
    source: str                         # where the fact came from (case id, PDF page, rule id)
    reason: str
    source_text: str | None = None      # verbatim source passage(s) behind the finding
    source_url: str | None = None
    challenge: Challenge | None = None
    challenge_reason: str | None = None


class CitationCheck(BaseModel):
    """One row of the report's citation table."""
    citation: Citation
    match: Match
    case_title: str | None = None
    treatment: Treatment | None = None  # only when MATCHED


class Report(BaseModel):
    citations: list[CitationCheck] = Field(default_factory=list)
    notices: list[str] = Field(default_factory=list)   # text cut, LLM unavailable, quotes not tied to a case ...
    counts: dict[str, int]
    findings: list[Finding]
    coverage: dict[str, object]
    models: dict[str, str]
    approved_by: str | None = None
    approved_at: datetime | None = None
    status_text: str = "Draft, needs review"
