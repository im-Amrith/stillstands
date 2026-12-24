"""Match a printed citation to a row in the cases table.

Order:
 1. Exact report keys: SCR (cases.citation), INSC (cases.nc), then SCC / AIR / SCC OnLine / INSC
    via the aliases table (parallel citations learned from Case Law Cited lists).
    If a key resolves but the party names given clearly disagree, it is POSSIBLE, not MATCHED.
 2. Both party names (+ year if given). One side only -> POSSIBLE. Never a nearest match.
 3. Not in our index but printed in some judgment's Case Law Cited list -> POSSIBLE,
    "Not in our index, but cited in X (year)".
 4. Otherwise NOT_FOUND.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

from .cites import extract
from .names import split_parties, tokens

NOT_FOUND_TEXT = ("Not found in our index of Supreme Court Reports. It may still be real. "
                  "Check manually.")
NEED_NAME_TEXT = "Add the case name to check this: we could not resolve this report citation alone."

_YEAR = re.compile(r"[\[(](\d{4})[\])]|\b(\d{4})\s+(?:INSC|SCC)\b|\bAIR\s*(\d{4})\b")
# Where the case name stops and the report citations begin.
_NAME_END = re.compile(
    r"[\s,]+(?=\[\d{4}\]|\(\d{4}\)|\d{4}\s+(?:INSC|SCC|\(\d+\))|AIR\b|ILR\b|"
    r"(?:Civil|Criminal) Appeal|SLP\b|W\.?P\.?\b|\d{4}\s*\(\d+\)|\d{4}\b)"
)
_SC_HINT = re.compile(r"\bSCR\b|\bINSC\b|\(\d{4}\)\s*(?:Supp\.?\s*)?\d*\s*SCC\b|AIR\s*\d{4}\s*SC\b|SCC OnLine SC\b", re.I)
_OTHER_COURT = re.compile(
    r"SCC OnLine (?!SC\b)[A-Z][a-z]+|AIR\s*\d{4}\s*(?!SC\b)[A-Z][a-z]+|\bILR\b|\b(?:AC|QB|KB|Ch|WLR|All ER|US|F\.\d?d)\b"
)
_HAS_PARTIES = re.compile(r"\s(?:v\.?|vs\.?|versus)\s", re.I)

STRONG = 0.8
CONTRADICT = 0.34   # below this on both sides, the names do not describe the cited case


@dataclass
class Result:
    status: str                    # MATCHED | POSSIBLE | NOT_FOUND
    case_id: str | None = None
    how: str = ""                  # 'scr', 'insc', 'alias:SCC', 'names', 'cited_elsewhere'
    candidates: list[str] = field(default_factory=list)
    reason: str = ""
    cited_in: list[str] = field(default_factory=list)   # citing case ids, for 'cited_elsewhere'


def case_name(raw: str) -> str:
    m = _NAME_END.search(raw)
    return (raw[: m.start()] if m else raw).strip(" ,;:")


def court_hint(raw: str) -> str:
    """'SC' if it looks like a Supreme Court report, 'OTHER' if it names another court or
    reporter, '' if no signal."""
    if _SC_HINT.search(raw):
        return "SC"
    if _OTHER_COURT.search(raw):
        return "OTHER"
    return ""


_ANY_YEAR = re.compile(r"(?<![\d/.-])(19[3-9]\d|20[0-2]\d)(?![\d/.-])")


def years_in(raw: str) -> set[int]:
    """Years printed in the citation part: '[2009]', '(2009)', '2009 INSC', 'AIR 1957', and
    regional formats such as '2014 (8) ADJ 525'."""
    ys = {int(a or b or c) for a, b, c in _YEAR.findall(raw)}
    m = _NAME_END.search(raw)
    if m:
        ys |= {int(y) for y in _ANY_YEAR.findall(raw[m.start():])}
    return ys


def _side_score(q: list[str], c: list[str]) -> float:
    if not q or not c:
        return 0.0
    cs = set(c)
    return sum(t in cs for t in q) / len(q)


def _pair_scores(qp, qr, cp, cr) -> tuple[float, float]:
    """Per-side agreement, trying both orders: cross-appeals print the parties swapped
    ('Synthetics & Chemicals v. State of UP' for 'State of U.P. v. Synthetics & Chemicals')."""
    def score(a, b, c, d):
        return (min(_side_score(a, c), _side_score(c, a)), min(_side_score(b, d), _side_score(d, b)))
    straight, swapped = score(qp, qr, cp, cr), score(qp, qr, cr, cp)
    return max(straight, swapped, key=lambda t: (min(t), sum(t)))


def _lookup_key(con: sqlite3.Connection, kind: str, key: str) -> str | None:
    if kind == "SCR":
        row = con.execute("SELECT id FROM cases WHERE citation = ?", (key,)).fetchone()
    else:
        row = None
        if kind == "INSC":
            row = con.execute("SELECT id FROM cases WHERE nc = ?", (key,)).fetchone()
        if not row:
            row = con.execute("SELECT case_id FROM aliases WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def _fts_terms(qp: list[str], qr: list[str]) -> str:
    terms = sorted(set(qp + qr), key=len, reverse=True)[:8]
    return " OR ".join(f'"{t}"' for t in terms)


def match_names(con: sqlite3.Connection, pet: str, res: str, years: set[int] | None = None) -> Result:
    qp, qr = tokens(pet), tokens(res)
    if not qp or not qr:
        return Result("NOT_FOUND", reason=NOT_FOUND_TEXT + " (Both party names are needed to match by name.)")
    rows = con.execute(
        "SELECT c.id, c.pet_norm, c.res_norm, c.year, c.tar_year FROM cases_fts f "
        "JOIN cases c ON c.rowid = f.rowid WHERE cases_fts MATCH ? ORDER BY f.rank LIMIT 400",
        (f"{{pet_norm res_norm}} : ({_fts_terms(qp, qr)})",),
    ).fetchall()
    strong, wrong_year, partial = [], [], []
    for cid, cp, cr, y, ty in rows:
        s1, s2 = _pair_scores(qp, qr, cp.split(), cr.split())
        year_ok = not years or any(abs(yy - y) <= 1 or yy == ty for yy in years)
        if s1 >= STRONG and s2 >= STRONG:
            (strong if year_ok else wrong_year).append(cid)
        elif max(s1, s2) >= STRONG:
            partial.append(cid)
    if len(strong) == 1:
        return Result("MATCHED", strong[0], "names", reason="both parties and year agree")
    if strong:
        return Result("POSSIBLE", candidates=strong[:5], how="names",
                      reason="several cases in our index share these party names")
    if wrong_year:
        return Result("POSSIBLE", candidates=wrong_year[:5], how="names",
                      reason="the party names match a case in our index, but not the year given")
    if partial:
        return Result("POSSIBLE", candidates=partial[:5], how="names",
                      reason="only one party name matches a case in our index")
    return Result("NOT_FOUND", reason=NOT_FOUND_TEXT)


def _cited_elsewhere(con: sqlite3.Connection, raw: str, keys, qp, qr) -> Result | None:
    hits: list[str] = []
    for k in keys:
        hits += [r[0] for r in con.execute(
            "SELECT citing_id FROM cited_elsewhere_fts f JOIN cited_elsewhere c ON c.rowid=f.rowid "
            "WHERE cited_elsewhere_fts MATCH ? AND instr(c.cites, ?) > 0 LIMIT 50",
            (f'cites : "{k.key}"', k.key),
        )]
    if not hits and qp and qr:
        for citing, cp, cr in con.execute(
            "SELECT c.citing_id, c.pet_norm, c.res_norm FROM cited_elsewhere_fts f "
            "JOIN cited_elsewhere c ON c.rowid=f.rowid WHERE cited_elsewhere_fts MATCH ? ORDER BY f.rank LIMIT 400",
            (f"{{pet_norm res_norm}} : ({_fts_terms(qp, qr)})",),
        ):
            s1, s2 = _pair_scores(qp, qr, cp.split(), cr.split())
            if s1 >= STRONG and s2 >= STRONG:
                hits.append(citing)
    if not hits:
        return None
    hits = list(dict.fromkeys(hits))
    rows = con.execute(
        f"SELECT id, title, year FROM cases WHERE id IN ({','.join('?' * len(hits))}) ORDER BY year",
        hits,
    ).fetchall()
    if not rows:
        return None
    first = rows[0]
    more = f" and {len(rows) - 1} other judgment(s)" if len(rows) > 1 else ""
    return Result("POSSIBLE", how="cited_elsewhere", cited_in=[r[0] for r in rows],
                  reason=f"Not in our index, but cited in {first[1]} ({first[2]}){more}.")


def match_citation(con: sqlite3.Connection, raw: str) -> Result:
    keys = extract(raw)
    name = case_name(raw)
    has_parties = bool(_HAS_PARTIES.search(f" {name} "))
    pet, res = split_parties(name) if has_parties else ("", "")
    qp, qr = tokens(pet), tokens(res)

    found: dict[str, str] = {}
    for k in keys:
        cid = _lookup_key(con, k.kind, k.key)
        if cid:
            found.setdefault(cid, k.kind)
    if len(found) > 1:
        return Result("POSSIBLE", candidates=list(found), how="keys",
                      reason="the report citations given point to different cases")
    if found:
        (cid, kind), = found.items()
        how = kind.lower() if kind in ("SCR", "INSC") else f"alias:{kind}"
        if qp and qr:
            cp, cr = con.execute("SELECT pet_norm, res_norm FROM cases WHERE id=?", (cid,)).fetchone()
            s1, s2 = _pair_scores(qp, qr, cp.split(), cr.split())
            if s1 < CONTRADICT and s2 < CONTRADICT:
                return Result("POSSIBLE", candidates=[cid], how=how,
                              reason="the report citation points to a case in our index, "
                                     "but the party names given do not match it")
        return Result("MATCHED", cid, how, reason=f"report citation ({kind})")

    if has_parties:
        r = match_names(con, pet, res, years_in(raw) or None)
        if r.status == "MATCHED":
            return r
        if r.status == "POSSIBLE" and r.reason.startswith("several"):
            return r
    else:
        r = Result("NOT_FOUND", reason=NEED_NAME_TEXT if keys else NOT_FOUND_TEXT)

    elsewhere = _cited_elsewhere(con, raw, keys, qp, qr)
    if elsewhere and r.status == "NOT_FOUND":
        return elsewhere
    if elsewhere:  # partial name match in index, plus a fuller match in someone's citation list
        elsewhere.candidates = r.candidates
        return elsewhere
    return r
