"""Write eval/overruled_audit.md: every case a printed label calls overruled, whose view it was, and the exact words.

Reads data/law.db (or LAW_DB). `--old DB` marks the cases that an earlier database did not flag.
"""
import os
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stillstands import labels as L  # noqa: E402
from stillstands.treatment import PDF_URL, get_treatment  # noqa: E402


def flagged(db: str) -> dict[str, list]:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    out = defaultdict(list)
    for cited, citing, raw, label, page in con.execute(
            "SELECT cited_id, citing_id, label_raw, label, page FROM treatments WHERE evidence_type='case_law_cited' "
            "AND cited_id IS NOT NULL AND cited_id != citing_id ORDER BY citing_id, page"):
        if L.category(raw or label) in (L.OVERRULED, L.PARTLY_OVERRULED) and (citing, raw, page) not in out[cited]:
            out[cited].append((citing, raw, page))
    return {k: v for k, v in out.items() if v}


db = os.getenv("LAW_DB", str(ROOT / "data" / "law.db"))
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
now = flagged(db)
old = set(flagged(sys.argv[sys.argv.index("--old") + 1])) if "--old" in sys.argv else set(now)
name = lambda i: "{} ({})".format(*[re.sub(r"\s+", " ", str(x)) for x in con.execute("SELECT title, year FROM cases WHERE id=?", (i,)).fetchone()])
groups: dict[str, list[str]] = {"Overruled by the Court": [], "Overruled in part by the Court": [], "Only a dissent": [], "Unclear": [], "Other": []}
for case in sorted(now, key=name):
    t = get_treatment(con, case)
    g = {"OVERRULED_NOTED": "Overruled by the Court", "PARTLY_OVERRULED_NOTED": "Overruled in part by the Court"}.get(
        t.status, "Only a dissent" if t.summary.startswith("A dissenting") else "Unclear" if "doesn't show whether" in t.summary else "Other")
    body = [f"### {name(case)}{'' if case in old else ' (new)'}", "", f"Tool says: {t.summary}", ""]
    for citing, raw, page in now[case]:
        o = con.execute("SELECT * FROM overrulings WHERE citing_id=? AND cited_id=?", (citing, case)).fetchone()
        year = con.execute("SELECT COALESCE(tar_year, year) FROM cases WHERE id=?", (citing,)).fetchone()[0]
        body.append(f'- [{name(citing)}, PDF p. {page}]({PDF_URL.format(y=year, id=citing, p=page)}): label "{raw}". '
                    f"Whose view: {o['opinion'] if o else 'unclear'} ({o['opinion_why'] if o else 'no record'}).")
        if o and o["sentence"]:
            body.append(f"  > p. {o['page']}: {re.sub(r'\s+', ' ', o['sentence'])}")
        elif o:
            body.append("  - No sentence with the word 'overrule' about this case found in the judgment: the label alone.")
    groups[g].append("\n".join(body))
lost = sorted(old - set(now))
out = ["# Audit of every case labelled overruled", "",
       "Written by `scripts/write_overruled_audit.py` from the printed reports of 2018 to 2026. No LLM. Not a legal opinion, and not yet checked by the owner.",
       "\"Court\" means the majority, a unanimous bench, or a report that prints one opinion and marks no dissent.",
       "Quotes are the reports' own words. Page numbers are PDF pages.", "", "| Result | Cases |", "|---|---|",
       *[f"| {k} | {len(v)} |" for k, v in groups.items() if v], f"| Total | {len(now)} ({len(set(now) - old)} new) |", ""]
if lost:
    out += ["No longer labelled: " + "; ".join(map(name, lost)), ""]
for k in ("Unclear", "Only a dissent", "Overruled in part by the Court", "Overruled by the Court", "Other"):
    if groups[k]:
        out += [f"## {k}", "", *[x + "\n" for x in groups[k]]]
(ROOT / "eval" / "overruled_audit.md").write_text("\n".join(out).rstrip() + "\n", encoding="utf-8", newline="\n")
print({k: len(v) for k, v in groups.items()}, "new", len(set(now) - old), "lost", lost)
