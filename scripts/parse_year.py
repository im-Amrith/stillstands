"""Parse every judgment PDF of one year into the treatments table.

Usage: python scripts/parse_year.py YEAR [pdf_dir] [db_path]
"""
from __future__ import annotations

import glob
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands.caselaw import NoSection, Unterminated, extract_text, parse_case_law  # noqa: E402
from stillstands.db import connect  # noqa: E402
from stillstands.match import court_hint, match_citation  # noqa: E402


def main(year: str, pdf_dir: str | None = None, db_path: str = "data/law.db") -> None:
    year_i = int(year)
    pdf_dir = pdf_dir or f"data/pdfs/{year}"
    con = connect(db_path)
    files = sorted(glob.glob(os.path.join(pdf_dir, "*.pdf")))
    ids = [os.path.basename(f).removesuffix("_EN.pdf") for f in files]
    con.execute(
        f"DELETE FROM treatments WHERE citing_id IN ({','.join('?' * len(ids))})", ids
    )
    stats = Counter()
    labels = Counter()
    match_how = Counter()
    status_by_court = Counter()
    fails: list[tuple[str, str]] = []
    for f, cid in zip(files, ids):
        stats["pdfs"] += 1
        if not con.execute("SELECT 1 FROM cases WHERE id=?", (cid,)).fetchone():
            stats["citing_not_in_index"] += 1
        try:
            links = parse_case_law(extract_text(f))
        except NoSection:
            stats["no_section"] += 1
            continue
        except Unterminated:
            fails.append((cid, "section end not found"))
            continue
        except Exception as e:  # corrupt PDF etc.
            fails.append((cid, f"{type(e).__name__}: {e}"))
            continue
        if not links:
            fails.append((cid, "section found but no links parsed"))
            continue
        stats["parsed"] += 1
        for link in links:
            r = match_citation(con, link.cited_raw)
            hint = court_hint(link.cited_raw)
            labels[link.label] += 1
            match_how[r.how if r.status == "MATCHED" else r.status] += 1
            status_by_court[(hint or "unknown", r.status)] += 1
            con.execute(
                "INSERT INTO treatments(citing_id, cited_id, cited_raw, label, label_raw, page,"
                " evidence_text) VALUES (?,?,?,?,?,?,?)",
                (cid, r.case_id if r.status == "MATCHED" else None, link.cited_raw,
                 link.label, link.label_raw, link.page, link.evidence_text),
            )
    con.execute(
        "INSERT OR REPLACE INTO coverage(year, pdfs, parsed, failed) VALUES (?,?,?,?)",
        (year_i, stats["pdfs"], stats["parsed"], len(fails)),
    )
    con.commit()

    n_links = sum(labels.values())
    print(f"year {year}: PDFs {stats['pdfs']}, parsed {stats['parsed']}, "
          f"no 'Case Law Cited' section {stats['no_section']}, failed {len(fails)}")
    print(f"citing PDFs missing from cases table: {stats['citing_not_in_index']}")
    for cid, why in fails:
        print(f"  FAILED {cid}: {why}")
    print(f"links: {n_links}")
    for lab, n in labels.most_common():
        print(f"  {n:6}  {lab}")
    print("cited-case match:", dict(match_how))
    print("by court hint x status:")
    for (h, s), n in sorted(status_by_court.items()):
        print(f"  {h:8} {s:10} {n}")


if __name__ == "__main__":
    main(*sys.argv[1:])
