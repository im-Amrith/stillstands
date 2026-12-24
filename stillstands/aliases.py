"""Learn parallel-citation aliases (SCC, AIR, SCC OnLine, INSC) from Case Law Cited entries."""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict

from .cites import extract
from .match import CONTRADICT, _pair_scores, case_name
from .names import split_parties, tokens


def learn_aliases(con: sqlite3.Connection, raws: list[str]):
    """When an entry's SCR (or INSC) citation resolves to exactly one case and the printed names
    do not contradict it, each other citation printed with it is an alias for that case.
    Keep an alias only if every observation points to the same one case.
    Writes the aliases table; returns (kept, kinds_kept, kinds_ambiguous, anchors_skipped)."""
    by_scr = dict(con.execute("SELECT citation, id FROM cases").fetchall())
    by_nc = dict(con.execute("SELECT nc, id FROM cases WHERE nc != ''").fetchall())
    names = {r[0]: (r[1].split(), r[2].split())
             for r in con.execute("SELECT id, pet_norm, res_norm FROM cases")}
    seen: dict[str, set[str]] = defaultdict(set)
    count: Counter = Counter()
    kind_of: dict[str, str] = {}
    skipped = 0
    for raw in raws:
        keys = extract(raw)
        anchors = {by_scr.get(k.key) for k in keys if k.kind == "SCR"} | \
                  {by_nc.get(k.key) for k in keys if k.kind == "INSC"}
        anchors.discard(None)
        if len(anchors) != 1:
            continue
        (cid,) = anchors
        pet, res = split_parties(case_name(raw))
        qp, qr = tokens(pet), tokens(res)
        if qp and qr:
            s1, s2 = _pair_scores(qp, qr, *names[cid])
            if s1 < CONTRADICT and s2 < CONTRADICT:
                skipped += 1
                continue
        for k in keys:
            if k.kind == "SCR" or (k.kind == "INSC" and k.key in by_nc):
                continue
            seen[k.key].add(cid)
            count[k.key] += 1
            kind_of[k.key] = k.kind
    kept = {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}
    con.execute("DELETE FROM aliases")
    con.executemany("INSERT INTO aliases(key, kind, case_id, seen) VALUES (?,?,?,?)",
                    [(k, kind_of[k], cid, count[k]) for k, cid in kept.items()])
    con.commit()
    kinds = Counter(kind_of[k] for k in kept)
    ambiguous = Counter(kind_of[k] for k, v in seen.items() if len(v) > 1)
    return kept, dict(kinds), dict(ambiguous), skipped
