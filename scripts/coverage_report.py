"""Print coverage by year, link counts and law.db size. Usage: python scripts/coverage_report.py"""
from __future__ import annotations

import os
import sqlite3

con = sqlite3.connect("data/law.db")
print(f"{'year':>6} {'cases':>6} {'pdfs':>5} {'parsed':>6} {'no list':>7} {'failed':>6} {'links':>6} {'matched':>7}  note")
for y, cases, pdfs, parsed, nos, failed, partial in con.execute(
        "SELECT year, cases, pdfs, parsed, no_section, failed, partial FROM coverage "
        "WHERE pdfs IS NOT NULL ORDER BY year DESC"):
    links, matched = con.execute(
        "SELECT COUNT(*), COUNT(t.cited_id) FROM treatments t JOIN cases c ON c.id=t.citing_id "
        "WHERE c.tar_year=? AND t.evidence_type='case_law_cited'", (y,)).fetchone()
    print(f"{y:>6} {cases:>6} {pdfs:>5} {parsed:>6} {nos:>7} {failed:>6} {links:>6} {matched:>7}  "
          f"{'partial year' if partial else ''}")
tot = con.execute("SELECT COUNT(*), COUNT(cited_id) FROM treatments WHERE evidence_type='case_law_cited'").fetchone()
jt = con.execute("SELECT label, COUNT(*) FROM treatments WHERE evidence_type='judgment_text' GROUP BY label").fetchall()
print(f"case_law_cited links: {tot[0]}, matched {tot[1]} ({tot[1] / tot[0]:.1%}); judgment_text rows: {dict(jt)}")
print(f"cases in index: {con.execute('SELECT COUNT(*) FROM cases').fetchone()[0]}; "
      f"aliases: {dict(con.execute('SELECT kind, COUNT(*) FROM aliases GROUP BY kind').fetchall())}")
con.close()
print(f"law.db size: {os.path.getsize('data/law.db') / 1024**2:.1f} MB")
