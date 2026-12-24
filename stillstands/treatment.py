"""Look up how later judgments treated a MATCHED case. Database only, no LLM.

Wording rules (CLAUDE.md):
- Say what the source says: 'Noted as overruled in X (year)'.
- Name X as the overruling case only if X's own text holds that it overrules (judgment_text holding).
- NONE_FOUND reads 'No negative treatment found in the years we cover (...)', never 'good law'.
- Negative labels other than 'overruled' are shown exactly as printed.
- If one report prints conflicting labels for a case, both are shown and the negative one sets the status.
- If the overruling passage limits itself ('on this aspect', 'to that extent'), the summary says so.
"""
from __future__ import annotations

import re
import sqlite3

from . import labels as L
from .bodytext import _name_re, short_names
from .contracts import Evidence, Treatment
from .match import case_name

PDF_URL = "https://indian-supreme-court-judgments.s3.amazonaws.com/data/pdf/year={y}/english/{id}_EN.pdf#page={p}"

_STATUS = {
    L.OVERRULED: "OVERRULED_NOTED", L.PARTLY_OVERRULED: "PARTLY_OVERRULED_NOTED",
    L.DOUBTED: "DOUBTED", L.NEGATIVE: "NEGATIVE_NOTED", L.CAUTION: "CAUTION_NOTED",
}


# 'We disagree with and overrule the judgment of the majority on this aspect.'
_SCOPE = re.compile(r"overrul\w*[^.;]{0,160}?\b(?:(on this (?:aspect|point))|"
                    r"(to (?:this|that|the|such|an) extent|in ?so ?far as))", re.I)


def _cap(s: str, n: int = 420) -> str:
    """Keep the end of a very long sentence: that is where the overruling words are."""
    return s if len(s) <= n else "… " + s[-n:].split(" ", 1)[-1]


# Sentence breaks: not after initials ('K.S. Puttaswamy') or 'v.'. The reports often drop the space.
_BREAK = re.compile(r"(?<=[a-z0-9)\]”\"])(?<!\bv)(?<!\bvs)[.;?!]+(?=\s*[A-Z(“\"]|\s*$|\s+\d)")

# Operative forms only: 'is/are/stand (hereby) overruled', 'we ... overrule'. Not 'X overruled Y' (history).
_OPERATIVE = re.compile(r"\b(?:is|are|stands?|hereby|thus|accordingly|partly|partially)\s+(?:\w+\s+)?overruled\b|"
                        r"\bwe\b[^.;]{0,80}\boverrule\b", re.I)
_ARGUED = re.compile(r"\b(?:ought to|should|whether|why|submit\w*|contend\w*|argu\w*|urged|not (?:be )?overruled|overruled (?:in|by) (?!us\b|this\b))\b", re.I)


def holding_sentence(text: str, names: list[str]) -> str | None:
    """The sentence in which this passage overrules THIS case, verbatim, or None.

    The sentence must name the case, or follow a sentence that names it while naming no other case.
    A passage that is merely near the name can be about a different case ('SMS Tea stands overruled'
    in a paragraph that also cites Garware)."""
    cuts = [0] + [m.end() for m in _BREAK.finditer(text)] + [len(text)]
    sents = [text[a:b].strip() for a, b in zip(cuts, cuts[1:]) if text[a:b].strip()]
    pats = [_name_re(n) for n in names]
    for k in range(len(sents) - 1, -1, -1):
        s = sents[k]
        if not _OPERATIVE.search(s) or _ARGUED.search(s):
            continue
        if any(p.search(s) for p in pats):
            return _cap(s)
        other_case = re.search(r"\(supra\)|\bv\.|\bversus\b", s)
        if not other_case and k and any(p.search(sents[k - 1]) for p in pats):
            return _cap(s)
    return None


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
    names = list({n for r in rows if r[0] == top.citing_id for n in short_names(r[9], case_name(r[9]))})
    said = [(e, s) for e in holding if (s := holding_sentence(e.text, names))]
    if top.category in (L.OVERRULED, L.PARTLY_OVERRULED) and said:
        overruling = top.citing_id
        op, sentence = max(said, key=lambda x: x[0].page or 0)   # the operative holding, not the headnote
        scope = _SCOPE.search(sentence)
        if scope and top.category == L.OVERRULED:
            limit = scope.group(1).lower() if scope.group(1) else "to a stated extent"
            summary = summary.replace(" overruled in ", f" overruled {limit} in ", 1)
        summary += f' The report of that judgment says it overrules it (p. {op.page}): "{sentence}"'
    also = list(dict.fromkeys(e.label_raw for e in printed
                              if e.citing_id == top.citing_id and e.category == L.POSITIVE))
    if also:
        summary += " The same report also marks it " + ", ".join(f'"{x}"' for x in also) + ": both are shown."
    return Treatment(status=status, summary=summary, overruling_case=overruling, evidence=ev,
                     years_covered=years, partial_years=partial)
