"""Reporter: a template. No LLM. Every fact comes from the findings and the database."""
from __future__ import annotations

import sqlite3

from .contracts import CitationCheck, Finding, Report
from .treatment import _years, years_text

ORDER = {"HIGH": 0, "CHECK": 1, "INFO": 2}
DISCLAIMER = ("StillStands is a checking aid, not legal advice. It covers Supreme Court cases reported in the Supreme Court "
              "Reports. Judgment data: Indian Supreme Court Judgments (Vanga / Dattam Labs, AWS Open Data), CC BY 4.0, changed by us.")


def coverage(con: sqlite3.Connection) -> dict[str, object]:
    years, partial = _years(con)
    lo, hi, n = con.execute("SELECT MIN(tar_year), MAX(tar_year), COUNT(*) FROM cases").fetchone()
    return {"cases_in_index": n, "index_years": f"{lo}-{hi}", "treatment_years": years_text(years, partial),
            "partial_years": partial, "scope": "Supreme Court judgments reported in the Supreme Court Reports only"}


def build(con: sqlite3.Connection, checks: list[CitationCheck], findings: list[Finding], notices: list[str],
          models: dict[str, str]) -> Report:
    fs = sorted((f for f in findings if f.challenge != "REJECTED"), key=lambda f: (ORDER[f.severity], f.start))
    counts = {"citations": len(checks), **{s: sum(c.match.status == s for c in checks)
                                           for s in ("MATCHED", "POSSIBLE", "NOT_FOUND")},
              **{s: sum(f.severity == s for f in fs) for s in ("HIGH", "CHECK", "INFO")}}
    return Report(counts=counts, citations=checks, findings=fs, coverage=coverage(con), models=models,
                  notices=list(dict.fromkeys(notices)))


def to_text(r: Report) -> str:
    c = r.counts
    L = [f"StillStands report: {r.status_text}", "",
         f"{c['citations']} citations: {c['MATCHED']} matched, {c['POSSIBLE']} to confirm, {c['NOT_FOUND']} not found. "
         f"Findings: {c['HIGH']} high, {c['CHECK']} to check, {c['INFO']} for information."]
    if r.notices:
        L += ["", "Please note:"] + [f"- {n}" for n in r.notices]
    for sev, head in (("HIGH", "HIGH"), ("CHECK", "TO CHECK"), ("INFO", "FOR INFORMATION")):
        fs = [f for f in r.findings if f.severity == sev]
        if fs:
            L += ["", f"== {head} =="]
        for f in fs:
            L += ["", f"[{f.agent}] {f.title}", f"  Draft: “{f.quote}”", f"  {f.reason}", f"  Source: {f.source}"]
            if f.source_text and sev != "INFO":
                L += [f"  Source text: “{line}”" for line in f.source_text.split("\n")]
            if f.source_url:
                L.append(f"  Link: {f.source_url}")
            L.append(f"  Challenger: {f.challenge.lower() if f.challenge else 'not reviewed'}"
                     + (f". {f.challenge_reason}" if f.challenge_reason else ""))
    v = r.coverage
    L += ["", f"Coverage: {v['cases_in_index']:,} cases, {v['index_years']}. Later treatment read from {v['treatment_years']}.",
          "Models: " + "; ".join(f"{k}: {m}" for k, m in r.models.items()), DISCLAIMER]
    return "\n".join(L)
