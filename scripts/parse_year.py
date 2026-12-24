"""Parse every judgment PDF of one year's partition into the treatments table.

Stores links with cited_id NULL; run scripts/resolve.py afterwards to match cited cases
(aliases are learned from all parsed years, so resolution is a separate pass).
Usage: python scripts/parse_year.py YEAR [YEAR ...]
"""
from __future__ import annotations

import glob
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands.caselaw import (NoSection, Unterminated, body_text, extract_old_headnotes, extract_text,  # noqa: E402
                                 old_headnotes, parse_case_law, parse_old_headnotes)
from stillstands.db import connect  # noqa: E402
from cache_text import OUT, load  # noqa: E402


def parse_year(con, year: int, pdf_dir: str | None = None) -> None:
    pdf_dir = pdf_dir or f"data/pdfs/{year}"
    files = sorted(glob.glob(os.path.join(pdf_dir, "*.pdf")))
    if not files:
        sys.exit(f"no PDFs in {pdf_dir}")
    ids = [os.path.basename(f).removesuffix("_EN.pdf") for f in files]
    con.execute(
        f"DELETE FROM treatments WHERE evidence_type='case_law_cited' AND citing_id IN "
        f"({','.join('?' * len(ids))})", ids,
    )
    texts = load(year) if (OUT / f"{year}.pkl").exists() else {}      # scripts/cache_text.py, much faster
    stats = Counter()
    labels = Counter()
    fails: list[tuple[str, str]] = []
    for f, cid in zip(files, ids):
        stats["pdfs"] += 1
        if not con.execute("SELECT 1 FROM cases WHERE id=?", (cid,)).fetchone():
            stats["citing_not_in_index"] += 1
        try:
            d = texts.get(cid)
            try:
                links = parse_case_law(body_text(d["blocks"][:60]) if d else extract_text(f))
                stats["layout_new"] += 1
            except NoSection:
                # Older print layout: case lists at the end of headnote paragraphs.
                links = parse_old_headnotes(old_headnotes(d["blocks"]) if d else extract_old_headnotes(f))
                stats["layout_old"] += 1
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
        con.executemany(
            "INSERT INTO treatments(citing_id, cited_raw, label, label_raw, page, evidence_text,"
            " evidence_type) VALUES (?,?,?,?,?,?,'case_law_cited')",
            [(cid, l.cited_raw, l.label, l.label_raw, l.page, l.evidence_text) for l in links],
        )
        labels.update(l.label for l in links)
    con.execute(
        "INSERT INTO coverage(year, pdfs, parsed, no_section, failed) VALUES (?,?,?,?,?) "
        "ON CONFLICT(year) DO UPDATE SET pdfs=excluded.pdfs, parsed=excluded.parsed, "
        "no_section=excluded.no_section, failed=excluded.failed",
        (year, stats["pdfs"], stats["parsed"], stats["no_section"], len(fails)),
    )
    con.commit()
    print(f"year {year}: PDFs {stats['pdfs']}, parsed {stats['parsed']}, no section "
          f"{stats['no_section']}, failed {len(fails)}, links {sum(labels.values())}, "
          f"citing PDFs not in index {stats['citing_not_in_index']} "
          f"(layout: new {stats['layout_new']}, old {stats['layout_old']})", flush=True)
    for cid, why in fails:
        print(f"  FAILED {cid}: {why}")


if __name__ == "__main__":
    con = connect(os.getenv("LAW_DB", "data/law.db"))
    for y in sys.argv[1:]:
        parse_year(con, int(y))
