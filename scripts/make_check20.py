"""Write data/check20.csv: 20 parsed links for hand-checking against the PDFs.

Every 'overruled' / 'partly overruled' link (up to 10) is included, then the other
negative labels, then a seeded random sample of the rest.
Usage: python scripts/make_check20.py [db_path] [out_csv]
"""
from __future__ import annotations

import csv
import random
import sqlite3
import sys

BUCKET = "https://indian-supreme-court-judgments.s3.amazonaws.com/data/pdf"
NEGATIVE = ("doubted", "per incuriam", "held per incuriam", "held not correct law", "not approved",
            "disapproved", "requires to be reconsidered")


def main(db_path: str = "data/law.db", out: str = "data/check20.csv", n: int = 20) -> None:
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT t.rowid AS rid, t.*, c.title AS citing_title, c.citation AS citing_cite, c.tar_year "
        "FROM treatments t JOIN cases c ON c.id = t.citing_id ORDER BY t.rowid"
    ).fetchall()
    over = [r for r in rows if "overruled" in r["label"]][:10]
    picked = {r["rid"] for r in over}
    neg = [r for r in rows if r["label"] in NEGATIVE and r["rid"] not in picked]
    random.Random(7).shuffle(neg)
    chosen = over + neg[: max(0, min(4, n - len(over)))]
    picked |= {r["rid"] for r in chosen}
    rest = [r for r in rows if r["rid"] not in picked]
    random.Random(7).shuffle(rest)
    chosen += rest[: n - len(chosen)]

    with open(out, "w", newline="", encoding="utf-8-sig") as f:   # BOM so Excel reads UTF-8
        w = csv.writer(f)
        w.writerow(["citing case", "cited case", "label", "page", "source text", "PDF link", "correct?"])
        for r in chosen:
            link = f"{BUCKET}/year={r['tar_year']}/english/{r['citing_id']}_EN.pdf#page={r['page']}"
            w.writerow([f"{r['citing_title']} {r['citing_cite']}", r["cited_raw"], r["label_raw"],
                        r["page"], r["evidence_text"], link, ""])
    print(f"wrote {len(chosen)} rows to {out}: {len(over)} overruled, "
          f"{min(4, len(neg))} other negative, {len(chosen) - len(over) - min(4, len(neg))} random")


if __name__ == "__main__":
    main(*sys.argv[1:])
