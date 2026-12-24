"""Add 'judgment_text' evidence: explicit overruling words in a citing judgment, near the
name of a case it cites.

For each parsed PDF that contains an 'overrule' word, look for the short names of every
matched case in its Case Law Cited list. A name fragment shared by two cited cases in the
same judgment is not used (it could not tell them apart). Negated uses ('need not be
overruled') are not stored. Holdings get label 'overruled'; other uses (arguments, history,
keywords) get 'overruling mentioned'. Each row keeps the passage verbatim.
Usage: python scripts/scan_overruling.py YEAR [YEAR ...]
"""
from __future__ import annotations

import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands.bodytext import scan, short_names  # noqa: E402
from stillstands.db import connect  # noqa: E402
from stillstands.match import case_name  # noqa: E402


def has_overrule_word(pdf: str) -> bool:
    import pymupdf

    with pymupdf.open(pdf) as d:
        return any("overrul" in p.get_text().lower() for p in d)


def main(years: list[int]) -> None:
    con = connect()
    stats = Counter()
    for year in years:
        citing = [r[0] for r in con.execute(
            "SELECT DISTINCT t.citing_id FROM treatments t JOIN cases c ON c.id=t.citing_id "
            "WHERE c.tar_year=? AND t.evidence_type='case_law_cited'", (year,))]
        con.execute(
            f"DELETE FROM treatments WHERE evidence_type='judgment_text' AND citing_id IN "
            f"({','.join('?' * len(citing))})", citing)
        for cid in citing:
            pdf = f"data/pdfs/{year}/{cid}_EN.pdf"
            if not os.path.exists(pdf) or not has_overrule_word(pdf):
                continue
            stats["pdfs_with_word"] += 1
            frag_to: dict[str, set[str]] = defaultdict(set)
            raw_of: dict[str, str] = {}
            for cited_id, raw in con.execute(
                    "SELECT cited_id, cited_raw FROM treatments WHERE citing_id=? AND "
                    "evidence_type='case_law_cited' AND cited_id IS NOT NULL", (cid,)):
                raw_of.setdefault(cited_id, raw)
                for f in short_names(raw, case_name(raw)):
                    frag_to[f].add(cited_id)
            usable = {f: next(iter(ids)) for f, ids in frag_to.items() if len(ids) == 1}
            if not usable:
                continue
            for h in scan(pdf, list(usable)):
                if h.negated:
                    stats["negated_skipped"] += 1
                    continue
                for cited_id in {usable[f] for f in h.names}:
                    label = "overruled" if h.holding else "overruling mentioned"
                    con.execute(
                        "INSERT INTO treatments(citing_id, cited_id, cited_raw, label, label_raw, page,"
                        " evidence_text, evidence_type) VALUES (?,?,?,?,?,?,?,'judgment_text')",
                        (cid, cited_id, raw_of[cited_id], label,
                         "judgment text: holding" if h.holding else "judgment text: mention",
                         h.page, h.text))
                    stats[label] += 1
        con.commit()
        print(f"{year}: done", dict(stats), flush=True)


if __name__ == "__main__":
    main([int(y) for y in sys.argv[1:]])
