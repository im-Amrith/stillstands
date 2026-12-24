"""Build data/law.db: the cases table (existence index, 1950-2026) and its FTS5 index.

2026 is a partial year (still being published) and is marked so in the coverage table.

Usage: python scripts/build_index.py [metadata_dir] [db_path]
"""
from __future__ import annotations

import glob
import os
import sqlite3
import sys
from collections import Counter

import pyarrow.parquet as pq

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands.names import norm, split_parties  # noqa: E402
from stillstands.db import SCHEMA  # noqa: E402

FIRST, LAST = 1950, 2026
PARTIAL_YEARS = {2026}


def clean(v) -> str:
    v = "" if v is None else str(v).strip()
    return "" if v.lower() in {"nan", "none"} else v


def main(meta_dir: str = "data/raw/metadata", db_path: str = "data/law.db") -> None:
    con = sqlite3.connect(db_path)
    con.executescript("DROP TABLE IF EXISTS cases; DROP TABLE IF EXISTS cases_fts;")
    con.executescript(SCHEMA)
    seen: set[str] = set()
    rows = []
    files = sorted(glob.glob(os.path.join(meta_dir, "year=*", "metadata.parquet")))
    for f in files:
        tar_year = int(f.split("year=")[1][:4])
        if not FIRST <= tar_year <= LAST:
            continue
        cols = ["title", "petitioner", "respondent", "citation", "case_id", "judge",
                "decision_date", "disposal_nature", "path", "cnr"]
        for r in pq.read_table(f, columns=cols).to_pylist():
            path = clean(r["path"])
            if not path or path in seen:      # same judgment listed in two year partitions
                continue
            seen.add(path)
            title = clean(r["title"])
            pet, res = clean(r["petitioner"]), clean(r["respondent"])
            tp, tr = split_parties(title)
            dd = clean(r["decision_date"])     # DD-MM-YYYY in every row checked
            iso = f"{dd[6:10]}-{dd[3:5]}-{dd[0:2]}" if len(dd) == 10 else ""
            rows.append((
                path, clean(r["case_id"]), title, pet, res,
                norm(pet or tp), norm(res or tr),
                clean(r["citation"]), iso, int(iso[:4]) if iso else tar_year,
                clean(r["judge"]), clean(r["disposal_nature"]), clean(r["cnr"]), tar_year,
            ))
    con.executemany(
        "INSERT INTO cases(id, nc, title, petitioner, respondent, pet_norm, res_norm, citation,"
        " decision_date, year, judge, disposal, cnr, tar_year) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    con.execute("INSERT INTO cases_fts(cases_fts) VALUES ('rebuild')")
    for ty, n_ty in con.execute("SELECT tar_year, COUNT(*) FROM cases GROUP BY tar_year").fetchall():
        con.execute(
            "INSERT INTO coverage(year, cases, partial) VALUES (?,?,?) "
            "ON CONFLICT(year) DO UPDATE SET cases=excluded.cases, partial=excluded.partial",
            (ty, n_ty, int(ty in PARTIAL_YEARS)),
        )
    con.commit()

    n = con.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    print(f"cases: {n} (from {len(files)} partitions, duplicates across partitions dropped)")
    dec = Counter()
    for (y,) in con.execute("SELECT year FROM cases"):
        dec[y // 10 * 10] += 1
    for d in sorted(dec):
        print(f"  {d}s: {dec[d]}")
    q = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    print("empty petitioner field:", q("SELECT COUNT(*) FROM cases WHERE petitioner=''"))
    print("empty respondent field:", q("SELECT COUNT(*) FROM cases WHERE respondent=''"))
    print("both party fields empty:", q("SELECT COUNT(*) FROM cases WHERE petitioner='' AND respondent=''"))
    print("no usable name on a side even after title fallback:",
          q("SELECT COUNT(*) FROM cases WHERE pet_norm='' OR res_norm=''"))
    print("empty neutral citation (nc):", q("SELECT COUNT(*) FROM cases WHERE nc=''"))
    con.close()


if __name__ == "__main__":
    main(*sys.argv[1:])
