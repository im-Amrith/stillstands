"""Resolve cited cases in treatments to the cases table, across every parsed year.

1. Learn aliases: when an entry's SCR (or INSC) citation resolves to exactly one case and the
   printed party names do not contradict it, every other citation printed next to it
   (SCC, AIR, SCC OnLine, INSC) is recorded as pointing to that case. An alias is kept only if
   every observation of it points to the same single case.
2. Resolve every link with stillstands.match.match_citation (now alias-aware).
3. Store links that still do not resolve in cited_elsewhere, so a later lookup can say
   "Not in our index, but cited in X (year)".
Usage: python scripts/resolve.py
"""
from __future__ import annotations

import os
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands.aliases import learn_aliases  # noqa: E402
from stillstands.cites import extract  # noqa: E402
from stillstands.db import connect  # noqa: E402
from stillstands.match import case_name, court_hint, match_citation  # noqa: E402
from stillstands.names import norm, split_parties, tokens  # noqa: E402


DB = os.getenv("LAW_DB", "data/law.db")


def _match(raws: list[str]) -> list[tuple[str, str | None, str]]:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    return [(r.status, r.case_id, r.how) for r in (match_citation(con, raw, trusted=True) for raw in raws)]


def main() -> None:
    con = connect(DB)
    # The normalised names follow names.py, so refresh them first.
    con.executemany("UPDATE cases SET pet_norm=?, res_norm=? WHERE id=?", [
        (norm(p or split_parties(t)[0]), norm(r or split_parties(t)[1]), i)
        for i, p, r, t in con.execute("SELECT id, petitioner, respondent, title FROM cases").fetchall()])
    con.execute("INSERT INTO cases_fts(cases_fts) VALUES ('rebuild')")
    con.execute("DELETE FROM aliases")
    con.execute("DELETE FROM cited_elsewhere")
    con.execute("UPDATE treatments SET cited_id = NULL WHERE evidence_type = 'case_law_cited'")
    rows = con.execute(
        "SELECT rowid, cited_raw FROM treatments WHERE evidence_type='case_law_cited'"
    ).fetchall()

    # 1. aliases
    kept, akinds, ambiguous, skipped_contradiction = learn_aliases(con, [raw for _, raw in rows])

    # 2. resolve, 3. cited_elsewhere
    how = Counter()
    sc_total = sc_matched = 0
    unresolved = []
    con.commit()
    different = sorted({raw for _, raw in rows})
    parts = [different[i:i + 200] for i in range(0, len(different), 200)]
    with ProcessPoolExecutor(10) as pool:
        found = {raw: r for part, got in zip(parts, pool.map(_match, parts)) for raw, r in zip(part, got)}
    for rid, raw in rows:
        status, case_id, by = found[raw]
        sc = court_hint(raw) == "SC"
        sc_total += sc
        if status == "MATCHED":
            con.execute("UPDATE treatments SET cited_id=? WHERE rowid=?", (case_id, rid))
            how[by] += 1
            sc_matched += sc
        else:
            how[status] += 1
            unresolved.append(rid)
    for rid in unresolved:
        citing, raw = con.execute(
            "SELECT citing_id, cited_raw FROM treatments WHERE rowid=?", (rid,)).fetchone()
        pet, res = split_parties(case_name(raw))
        con.execute(
            "INSERT INTO cited_elsewhere(pet_norm, res_norm, cites, cited_raw, citing_id) VALUES (?,?,?,?,?)",
            (" ".join(tokens(pet)), " ".join(tokens(res)),
             " | ".join(k.key for k in extract(raw)), raw, citing),
        )
    con.execute("INSERT INTO cited_elsewhere_fts(cited_elsewhere_fts) VALUES ('rebuild')")
    con.commit()

    total = len(rows)
    matched = total - len(unresolved)
    print(f"links: {total}; matched to cases: {matched} ({matched / total:.1%}); "
          f"SC-looking matched: {sc_matched}/{sc_total} ({sc_matched / max(sc_total, 1):.1%})")
    print("  by method:", dict(how.most_common()))
    print(f"aliases kept: {len(kept)} {dict(akinds)}; dropped as ambiguous: {dict(ambiguous)}; "
          f"anchor entries skipped for contradicting names: {skipped_contradiction}")
    print(f"cited_elsewhere rows: {len(unresolved)}")


if __name__ == "__main__":
    main()
