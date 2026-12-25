"""Authority: does the case exist in our index, and how did later judgments treat it?  Database only, no LLM."""
from __future__ import annotations

import re
import sqlite3

from .contracts import Citation, CitationCheck, Finding, Match
from .match import match_citation
from .names import norm
from .treatment import get_treatment

SEVERITY = {"OVERRULED_NOTED": "HIGH", "PARTLY_OVERRULED_NOTED": "HIGH", "NEGATIVE_NOTED": "HIGH",
            "DOUBTED": "CHECK", "CAUTION_NOTED": "CHECK", "NONE_FOUND": "INFO", "NOT_COVERED": "INFO"}
TITLE = {"OVERRULED_NOTED": "Noted as overruled", "PARTLY_OVERRULED_NOTED": "Noted as partly overruled",
         "NEGATIVE_NOTED": "Marked negatively by a later judgment", "DOUBTED": "Doubted by a later judgment",
         "CAUTION_NOTED": "A later judgment limits or reopens this case",
         "NONE_FOUND": "No negative treatment found in the years we cover",
         "NOT_COVERED": "Treatment not covered"}


def case_title(con: sqlite3.Connection, case_id: str | None) -> str | None:
    if not case_id:
        return None
    t, c = con.execute("SELECT title, citation FROM cases WHERE id=?", (case_id,)).fetchone()
    return f"{t} {c}"


def check(con: sqlite3.Connection, c: Citation) -> CitationCheck:
    r = match_citation(con, c.quote)
    m = Match(status=r.status, case_id=r.case_id, candidates=r.candidates, reason=r.reason, how=r.how,
              cited_in=r.cited_in)
    return CitationCheck(citation=c, match=m, case_title=case_title(con, r.case_id),
                         treatment=get_treatment(con, r.case_id) if r.status == "MATCHED" else None)


def findings(con: sqlite3.Connection, checks: list[CitationCheck]) -> list[Finding]:
    out: list[Finding] = []
    seen: set[str] = set()
    for ck in checks:
        c, m, t = ck.citation, ck.match, ck.treatment
        # The same case cited twice gives one finding, at its first mention.
        key = m.case_id or f"{m.status}:{norm(' '.join(c.parties)) or c.quote}"
        if key in seen:
            continue
        seen.add(key)
        base = dict(agent="Authority", quote=c.quote, start=c.start, end=c.end, citation_id=c.id, basis="database")
        if m.status == "NOT_FOUND":
            out.append(Finding(id=f"{c.id}-exists", severity="HIGH", title="Case not found in our index",
                               source="Index of Supreme Court Reports, 1950-2026 (2026 partial)",
                               reason=m.reason, **base))
        elif m.status == "POSSIBLE":
            cands = [case_title(con, i) for i in m.candidates[:3]]
            if m.how == "cited_elsewhere":
                title = "Not in our index, but another judgment cites it"
            elif m.reason.startswith("This citation belongs to"):
                title = "The citation belongs to a different case"
            else:
                title = "Could not confirm this case"
            reason = m.reason[0].upper() + m.reason[1:].rstrip(".") + "."
            out.append(Finding(
                id=f"{c.id}-exists", severity="HIGH" if m.reason.startswith("This citation belongs to") else "CHECK", title=title,
                source="Index of Supreme Court Reports, 1950-2026 (2026 partial)",
                reason=reason + (" We have not picked one for you: check which case is meant." if cands and m.how != "cited_elsewhere" and not m.reason.startswith("This citation belongs to") else ""),
                source_text="In our index: " + "; ".join(cands) if cands else None, **base))
        else:
            ev = [e for e in t.evidence if e.evidence_type == "case_law_cited" or e.category == "OVERRULED"]
            top = ev[0] if ev else None
            # Prefer the overruling passage itself, then the printed label.
            said = [e for e in t.evidence if t.overruling_case and e.citing_id == t.overruling_case
                    and e.evidence_type == "judgment_text" and f"(p. {e.page})" in t.summary]
            show = (said or [top])[0]
            title = TITLE[t.status]
            if t.status == "OVERRULED_NOTED" and " overruled on this " in t.summary.split(" in ")[0]:
                title = "Noted as overruled on this aspect"
            elif t.status == "PARTLY_OVERRULED_NOTED" and re.match(r"(?:Noted as o|O)verruled in part\b", t.summary):
                title = "Noted as overruled in part"
            elif t.status == "CAUTION_NOTED" and t.summary.startswith("A dissenting judge"):
                title = "A dissenting judge would have overruled this"
            elif t.status == "CAUTION_NOTED" and "doesn't show whether" in t.summary:
                title = "Marked overruled, but we can't tell if it's the Court's view"
            elif t.status == "CAUTION_NOTED" and t.summary.startswith("The text of"):
                title = "A later judgment's text says this is overruled"
            out.append(Finding(
                id=f"{c.id}-treatment", severity=SEVERITY[t.status], title=title,
                source=(f"{show.citing_title} ({show.citing_year}), PDF p. {show.page}" if show
                        else "Case lists of the years we cover"),
                source_text="\n".join(dict.fromkeys(x.text for x in ([show] + ([top] if top is not show else []))))
                if show else None,
                source_url=show.pdf_url if show else None,
                reason=f"Matched to {ck.case_title}. {t.summary}", **base))
    return out
