"""Mechanical spot-check of parsed links: is the cited text on the stated PDF page, followed by
its label? This checks extraction fidelity, not meaning; it does not replace a hand check.
Usage: python scripts/spotcheck.py YEAR [YEAR ...]   (30 random links per year, seeded)
"""
from __future__ import annotations

import random
import re
import sqlite3
import sys

import pymupdf


def flat(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\x08", " ").replace("\xa0", " "))


def main(years: list[int], n: int = 30) -> None:
    con = sqlite3.connect("data/law.db")
    for y in years:
        rows = con.execute(
            "SELECT t.citing_id, t.cited_raw, t.label_raw, t.page FROM treatments t JOIN cases c ON c.id=t.citing_id "
            "WHERE c.tar_year=? AND t.evidence_type='case_law_cited' AND t.label != 'unlabelled'", (y,)).fetchall()
        sample = random.Random(y).sample(rows, min(n, len(rows)))
        ok = 0
        bad = []
        for cid, raw, lab, page in sample:
            d = pymupdf.open(f"data/pdfs/{y}/{cid}_EN.pdf")
            here = flat(d[page - 1].get_text())
            both = here + " " + (flat(d[page].get_text()) if page < len(d) else "")
            head = flat(raw)[:35]
            i = both.find(head)
            lab_core = re.escape(re.sub(r"\s*\(.*\)$", "", lab))
            good = head in here and i >= 0 and re.search(r"[–—-]\s*" + lab_core, both[i:i + 2500], re.I)
            ok += bool(good)
            if not good:
                bad.append((cid, page, lab, raw[:80]))
        print(f"{y}: {ok}/{len(sample)} pass")
        for b in bad:
            print("   ", b)


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]])
