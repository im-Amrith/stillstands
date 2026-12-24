"""Look up how later judgments treated a MATCHED case. Database only, no LLM.

Wording rules (CLAUDE.md):
- Say what the source says: 'Noted as overruled in X (year)'.
- Name X as the overruling case only if X's own text holds that it overrules (judgment_text holding).
- NONE_FOUND reads 'No negative treatment found in the years we cover (...)', never 'good law'.
- Negative labels other than 'overruled' are shown exactly as printed.
"""
from __future__ import annotations

import sqlite3

from . import labels as L
from .contracts import Evidence, Treatment

PDF_URL = "https://indian-supreme-court-judgments.s3.amazonaws.com/data/pdf/year={y}/english/{id}_EN.pdf#page={p}"

_STATUS = {
    L.OVERRULED: "OVERRULED_NOTED", L.PARTLY_OVERRULED: "PARTLY_OVERRULED_NOTED",
    L.DOUBTED: "DOUBTED", L.NEGATIVE: "NEGATIVE_NOTED", L.CAUTION: "CAUTION_NOTED",
}


def _years(con: sqlite3.Connection) -> tuple[list[int], list[int]]:
    rows = con.execute("SELECT year, partial FROM coverage WHERE parsed IS NOT NULL AND parsed > 0 "
                       "ORDER BY year").fetchall()
    return [r[0] for r in rows], [r[0] for r in rows if r[1]]


def years_text(years: list[int], partial: list[int]) -> str:
    if not years:
        return "none"
    spans, start, prev = [], years[0], years[0]
    for y in years[1:] + [None]:
        if y is not None and y == prev + 1:
            prev = y
            continue
        spans.append(f"{start}" if start == prev else f"{start}-{prev}")
        if y is not None:
            start = prev = y
    note = f"; {', '.join(map(str, partial))} partial" if partial else ""
    return ", ".join(spans) + note


def get_treatment(con: sqlite3.Connection, case_id: str) -> Treatment:
    years, partial = _years(con)
    case_year = con.execute("SELECT year FROM cases WHERE id=?", (case_id,)).fetchone()[0]
    rows = con.execute(
        "SELECT t.citing_id, c.title, c.year, c.tar_year, t.label, t.label_raw, t.page, "
        "t.evidence_text, t.evidence_type FROM treatments t JOIN cases c ON c.id = t.citing_id "
        "WHERE t.cited_id = ? AND t.citing_id != ?", (case_id, case_id)).fetchall()
    ev: list[Evidence] = []
    for cid, title, cy, ty, label, label_raw, page, text, etype in rows:
        if etype == "judgment_text":
            cat = L.OVERRULED if label == "overruled" else L.NEUTRAL
        else:
            cat = L.category(label_raw or label)
        if cat in L.NEGATIVE_CATEGORIES or cat == L.CAUTION or etype == "judgment_text":
            ev.append(Evidence(citing_id=cid, citing_title=title, citing_year=cy,
                               label_raw=label_raw or label, category=cat, evidence_type=etype,
                               page=page, text=text, pdf_url=PDF_URL.format(y=ty, id=cid, p=page or 1)))
    ev.sort(key=lambda e: (L.SEVERITY[e.category], e.evidence_type != "case_law_cited", -e.citing_year))
    cover = years_text(years, partial)
    printed = [e for e in ev if e.evidence_type == "case_law_cited"]
    holdings = [e for e in ev if e.evidence_type == "judgment_text" and e.category == L.OVERRULED]
    if not printed and holdings:
        # Text-only hits are not enough to call a case overruled: in a sample they mixed real
        # overrulings with quotes of older judgments, history ('stands overruled by Z') and
        # the wrong case. A person reads the passage.
        h = holdings[0]
        return Treatment(status="CAUTION_NOTED", evidence=ev, years_covered=years, partial_years=partial,
                         summary=f"The text of {h.citing_title} ({h.citing_year}) uses overruling words "
                                 f"near this case (p. {h.page}); its case list does not label it. "
                                 f"Check the passage.")
    if not printed:
        if not any(y >= case_year for y in years):
            return Treatment(status="NOT_COVERED", years_covered=years, partial_years=partial,
                             summary=f"No later judgments in the years we cover ({cover}).")
        return Treatment(status="NONE_FOUND", years_covered=years, partial_years=partial, evidence=ev,
                         summary=f"No negative treatment found in the years we cover ({cover}).")
    top = printed[0]
    status = _STATUS[top.category]
    who = f"{top.citing_title} ({top.citing_year})"
    if top.category == L.OVERRULED:
        summary = f"Noted as overruled in {who}."
    elif top.category == L.PARTLY_OVERRULED:
        summary = f"Noted as partly overruled in {who}."
    else:
        summary = f'Marked "{top.label_raw}" in {who}.'
    overruling = None
    holding = [e for e in ev if e.evidence_type == "judgment_text" and e.category == L.OVERRULED
               and e.citing_id == top.citing_id]
    if top.category in (L.OVERRULED, L.PARTLY_OVERRULED) and holding:
        overruling = top.citing_id
        page = max(h.page or 0 for h in holding)   # the operative holding, not the headnote
        summary += f" That judgment's own text says it overrules it (p. {page})."
    return Treatment(status=status, summary=summary, overruling_case=overruling, evidence=ev,
                     years_covered=years, partial_years=partial)
