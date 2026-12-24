"""Match a citation to a row in the cases table.

Phase 0 version: exact report keys first (SCR, INSC), then both party names + year.
Never returns a nearest match as if it were the case: name matches need both sides to agree.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

from .names import split_parties, tokens

_SCR = re.compile(r"\[(\d{4})\]\s*(Supp\.?\s*)?(\d+)\s*S\.?\s?C\.?\s?R\.?\s*(\d+)", re.I)
_INSC = re.compile(r"\b(\d{4})\s*INSC\s*(\d+)\b")
_YEAR = re.compile(r"[\[(](\d{4})[\])]|\b(\d{4})\s+(?:INSC|SCC)\b")
# Where the case name stops and the report citations begin.
_NAME_END = re.compile(
    r"[\s,]+(?=\[\d{4}\]|\(\d{4}\)|\d{4}\s+(?:INSC|SCC|\(\d+\))|AIR\b|ILR\b|"
    r"(?:Civil|Criminal) Appeal|SLP\b|W\.?P\.?\b|\d{4}\s*\(\d+\)|\d{4}\b)"
)
_SC_HINT = re.compile(r"\bSCR\b|\bINSC\b|\(\d{4}\)\s*(?:Supp\.?\s*)?\d*\s*SCC\b|AIR\s*\d{4}\s*SC\b|SCC OnLine SC\b", re.I)
_OTHER_COURT = re.compile(
    r"SCC OnLine (?!SC\b)[A-Z][a-z]+|AIR\s*\d{4}\s*(?!SC\b)[A-Z][a-z]+|\bILR\b|\b(?:AC|QB|KB|Ch|WLR|All ER|US|F\.\d?d)\b"
)

STRONG = 0.8


@dataclass
class Result:
    status: str                    # MATCHED | POSSIBLE | NOT_FOUND
    case_id: str | None = None
    how: str = ""                  # 'scr', 'insc', 'names'
    candidates: list[str] = field(default_factory=list)
    reason: str = ""


def case_name(raw: str) -> str:
    m = _NAME_END.search(raw)
    return (raw[: m.start()] if m else raw).strip(" ,;:")


def scr_key(raw: str) -> str | None:
    m = _SCR.search(raw)
    if not m:
        return None
    y, supp, vol, page = m.groups()
    return f"[{y}] {'SUPP. ' if supp else ''}{int(vol)} S.C.R. {int(page)}"


def insc_key(raw: str) -> str | None:
    m = _INSC.search(raw)
    return f"{m.group(1)} INSC {int(m.group(2))}" if m else None


def court_hint(raw: str) -> str:
    """'SC' if the citation looks like a Supreme Court report, 'OTHER' if it names another
    court or reporter, '' if it gives no signal."""
    if _SC_HINT.search(raw):
        return "SC"
    if _OTHER_COURT.search(raw):
        return "OTHER"
    return ""


def years_in(raw: str) -> set[int]:
    return {int(a or b) for a, b in _YEAR.findall(raw)}


def _side_score(q: list[str], c: list[str]) -> float:
    if not q or not c:
        return 0.0
    cs = set(c)
    return sum(t in cs for t in q) / len(q)


def match_names(con: sqlite3.Connection, pet: str, res: str, years: set[int] | None = None) -> Result:
    qp, qr = tokens(pet), tokens(res)
    if not qp or not qr:
        return Result("NOT_FOUND", reason="need both party names")
    terms = sorted(set(qp + qr), key=len, reverse=True)[:8]
    fts = " OR ".join(f'"{t}"' for t in terms)
    rows = con.execute(
        "SELECT c.id, c.pet_norm, c.res_norm, c.year, c.tar_year FROM cases_fts f "
        "JOIN cases c ON c.rowid = f.rowid WHERE cases_fts MATCH ? LIMIT 400",
        (f"{{pet_norm res_norm}} : ({fts})",),
    ).fetchall()
    strong, partial = [], []
    for cid, cp, cr, y, ty in rows:
        cp_t, cr_t = cp.split(), cr.split()
        s1 = min(_side_score(qp, cp_t), _side_score(cp_t, qp))
        s2 = min(_side_score(qr, cr_t), _side_score(cr_t, qr))
        year_ok = not years or any(abs(yy - y) <= 1 or yy == ty for yy in years)
        if s1 >= STRONG and s2 >= STRONG and year_ok:
            strong.append(cid)
        elif max(s1, s2) >= STRONG:
            partial.append(cid)
    if len(strong) == 1:
        return Result("MATCHED", strong[0], "names", reason="both parties and year agree")
    if strong:
        return Result("POSSIBLE", candidates=strong[:5], reason="several cases share these names")
    if partial:
        return Result("POSSIBLE", candidates=partial[:5], reason="only one side matches")
    return Result("NOT_FOUND", reason="Not found in our index. Check manually.")


def match_citation(con: sqlite3.Connection, raw: str) -> Result:
    for key, col, how in ((scr_key(raw), "citation", "scr"), (insc_key(raw), "nc", "insc")):
        if key:
            row = con.execute(f"SELECT id FROM cases WHERE {col} = ?", (key,)).fetchone()
            if row:
                return Result("MATCHED", row[0], how, reason=f"{how.upper()} citation {key}")
    pet, res = split_parties(case_name(raw))
    return match_names(con, pet, res, years_in(raw) or None)
