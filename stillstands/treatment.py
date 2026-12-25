"""Look up how later judgments treated a MATCHED case. Database only, no LLM.

Wording rules:
- Say what the source says: 'Noted as overruled in X (year)'.
- Name X as the overruling case only if X's own text says so, or a later judgment says X did it. Else 'noted as overruled in X'.
- An 'overruled' label counts only if it is the Court's. From a dissent, or if we cannot tell: a caution that says so.
- NONE_FOUND reads 'No negative treatment found in the years we cover (...)', never 'good law'.
- Negative labels other than 'overruled' are shown exactly as printed.
- If one report prints conflicting labels for a case, both are shown and the negative one sets the status.
- If the overruling passage limits itself ('on this aspect', 'to that extent'), the summary says so.
"""
from __future__ import annotations

import re
import sqlite3

from . import labels as L
from .contracts import Evidence, Treatment
from .judgment import split_sentences

PDF_URL = "https://indian-supreme-court-judgments.s3.amazonaws.com/data/pdf/year={y}/english/{id}_EN.pdf#page={p}"

_STATUS = {
    L.OVERRULED: "OVERRULED_NOTED", L.PARTLY_OVERRULED: "PARTLY_OVERRULED_NOTED",
    L.DOUBTED: "DOUBTED", L.NEGATIVE: "NEGATIVE_NOTED", L.CAUTION: "CAUTION_NOTED",
}


# 'We disagree with and overrule the judgment of the majority on this aspect.'
_ASPECT = re.compile(r"\b(on this (?:aspect|point))\b", re.I)


def _name(con: sqlite3.Connection, case_id: str) -> str:
    t, y = con.execute("SELECT title, year FROM cases WHERE id=?", (case_id,)).fetchone()
    return f"{t} ({y})"


def _overruled(con: sqlite3.Connection, e: Evidence, o: sqlite3.Row | None, partly: bool) -> tuple[str, str, str | None]:
    """(status, summary, the judgment that overruled it) for one printed 'overruled' label."""
    who = f"{e.citing_title} ({e.citing_year})"
    if o and o["opinion"] == "dissent":
        return ("CAUTION_NOTED", f"A dissenting judge would have overruled this, in {who}, p. {e.page}. "
                                 "A dissent is not the Court's decision.", None)
    if not o or o["opinion"] != "court":
        return ("CAUTION_NOTED", f"Marked overruled in {who}, p. {e.page}, but the report doesn't show whether this is the "
                                 "Court's view. Check that page.", None)
    said = split_sentences(o["sentence"])[-1] if o["sentence"] else ""
    if re.match(r"(?:The (?:same|said)|It|That|This|They)\b", said):
        said = o["sentence"]                     # needs the sentence before it to make sense
    quote = f' (p. {o["page"]}): "{said}"' if said else "."
    aspect = _ASPECT.search(said)
    limit = f" {aspect.group(1).lower()}" if aspect else " in part" if partly or o["partial"] else ""
    status = "PARTLY_OVERRULED_NOTED" if limit == " in part" else "OVERRULED_NOTED"
    if o["kind"] == "REPORTED" and o["by_id"]:
        return status, f"Overruled{limit} by {_name(con, o['by_id'])}, as {who} records{quote}", o["by_id"]
    if o["kind"] == "REPORTED" and said:
        by = f", which says {o['by_text']} overruled it" if o["by_text"] else ", which says it was overruled earlier"
        return status, f"Noted as overruled{limit} in {who}{by}{quote}", None
    if o["kind"] == "SELF" and said:
        return (status, f"Noted as overruled{limit} in {who}. The report of that judgment says it overrules it{quote}", e.citing_id)
    return status, f"Noted as overruled{limit} in {who}.", None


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
        "t.evidence_text, t.evidence_type, t.cited_raw FROM treatments t JOIN cases c ON c.id = t.citing_id "
        "WHERE t.cited_id = ? AND t.citing_id != ?", (case_id, case_id)).fetchall()
    # Reports that print a negative or caution label for this case: their positive labels are shown too.
    mixed = {r[0] for r in rows if r[8] == "case_law_cited"
             and L.category(r[5] or r[4]) in (*L.NEGATIVE_CATEGORIES, L.CAUTION)}
    ev: list[Evidence] = []
    for cid, title, cy, ty, label, label_raw, page, text, etype, _raw in rows:
        if etype == "judgment_text":
            cat = L.OVERRULED if label == "overruled" else L.NEUTRAL
        else:
            cat = L.category(label_raw or label)
        if cat in L.NEGATIVE_CATEGORIES or cat == L.CAUTION or etype == "judgment_text" \
                or (cat == L.POSITIVE and cid in mixed):
            ev.append(Evidence(citing_id=cid, citing_title=title, citing_year=cy,
                               label_raw=label_raw or label, category=cat, evidence_type=etype,
                               page=page, text=text, pdf_url=PDF_URL.format(y=ty, id=cid, p=page or 1)))
    ev.sort(key=lambda e: (L.SEVERITY[e.category], e.evidence_type != "case_law_cited", -e.citing_year))
    cover = years_text(years, partial)
    printed = [e for e in ev if e.evidence_type == "case_law_cited"]
    said = {r["citing_id"]: r for r in _rows(con, case_id)}
    if not printed:
        text = [r for r in said.values() if r["sentence"] and r["opinion"] != "dissent"]
        if text:
            # Words in a judgment, but no printed label backs them up: a person reads the sentence. The earliest is the source.
            r = min(text, key=lambda r: (r["kind"] != "SELF", con.execute("SELECT year FROM cases WHERE id=?", (r["citing_id"],)).fetchone()[0]))
            return Treatment(status="CAUTION_NOTED", evidence=ev, years_covered=years, partial_years=partial,
                             summary=f"The text of {_name(con, r['citing_id'])} says this case is overruled (p. {r['page']}), but its case "
                                     f"list does not mark it so. Check the passage: \"{r['sentence']}\"")
        if not any(y >= case_year for y in years):
            return Treatment(status="NOT_COVERED", years_covered=years, partial_years=partial,
                             summary=f"No later judgments in the years we cover ({cover}).")
        return Treatment(status="NONE_FOUND", years_covered=years, partial_years=partial, evidence=ev,
                         summary=f"No negative treatment found in the years we cover ({cover}).")
    # An 'overruled' label counts only if it is the Court's. Best first: the judgment that says it overrules the case,
    # then one that names the judgment that did, then a bare label; newest first.
    options = []
    for e in printed:
        if e.category not in (L.OVERRULED, L.PARTLY_OVERRULED):
            continue
        o = said.get(e.citing_id)
        status, summary, by = _overruled(con, e, o, e.category == L.PARTLY_OVERRULED)
        kind = {"SELF": 0, "REPORTED": 1 if o and o["by_id"] else 3}.get(o["kind"], 2) if o else 4
        options.append(((status == "CAUTION_NOTED", kind, L.SEVERITY[e.category], -e.citing_year), e, status, summary, by))
    options.sort(key=lambda x: x[0])
    others = [e for e in printed if e.category not in (L.OVERRULED, L.PARTLY_OVERRULED)]
    top, status, summary, overruling = None, None, "", None
    if options:
        _, top, status, summary, overruling = options[0]
        if status == "CAUTION_NOTED":
            # Its other labels ('not correct law') come from the same opinions, so they carry the same doubt.
            same = [e.label_raw for e in others if e.citing_id == top.citing_id and e.category in (L.DOUBTED, L.NEGATIVE)]
            if same:
                summary += " The same report also marks it " + ", ".join(f'"{x}"' for x in dict.fromkeys(same)) + "."
            others = [e for e in others if e.citing_id != top.citing_id]
    if others and (top is None or status == "CAUTION_NOTED" and others[0].category in (L.DOUBTED, L.NEGATIVE)):
        first = others[0]
        text = f'Marked "{first.label_raw}" in {first.citing_title} ({first.citing_year}).'
        summary, top, status, overruling = f"{text} {summary}".strip(), first, _STATUS[first.category], None
    also = list(dict.fromkeys(e.label_raw for e in printed
                              if e.citing_id == top.citing_id and e.category == L.POSITIVE))
    if also:
        summary += " The same report also marks it " + ", ".join(f'"{x}"' for x in also) + ": both are shown."
    ev.sort(key=lambda e: e is not top)          # the row behind the summary comes first
    return Treatment(status=status, summary=summary, overruling_case=overruling, evidence=ev,
                     years_covered=years, partial_years=partial)


def _rows(con: sqlite3.Connection, case_id: str) -> list[sqlite3.Row]:
    cur = con.cursor()
    cur.row_factory = sqlite3.Row
    return cur.execute("SELECT * FROM overrulings WHERE cited_id=? AND citing_id != ?", (case_id, case_id)).fetchall()
