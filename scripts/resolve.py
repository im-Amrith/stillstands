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
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands.aliases import learn_aliases  # noqa: E402
from stillstands.cites import extract  # noqa: E402
from stillstands.db import connect  # noqa: E402
from stillstands.match import case_name, court_hint, match_citation  # noqa: E402
from stillstands.names import split_parties, tokens  # noqa: E402


def main() -> None:
    con = connect()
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
    for rid, raw in rows:
        r = match_citation(con, raw)
        sc = court_hint(raw) == "SC"
        sc_total += sc
        if r.status == "MATCHED":
            con.execute("UPDATE treatments SET cited_id=? WHERE rowid=?", (r.case_id, rid))
            how[r.how] += 1
            sc_matched += sc
        else:
            how[r.status] += 1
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
