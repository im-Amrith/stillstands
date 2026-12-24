"""How many printed 'overruled' labels did the parser miss? Counts '- overruled' in the headnote pages of every covered PDF
(plain text search, separate from the parser) and compares with the rows we stored. Needs scripts/cache_text.py first.

Usage: python scripts/label_audit.py [DB ...]      (default data/law.db)
"""
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cache_text import load  # noqa: E402

LABEL = re.compile(r"(?:[–—―-]|\x96|:)\s*((?:held|partly|partially|impliedly|expressly|stands?|stood)?,?\s*overruled"
                   r"(?:\s+(?!and\b|by\b|in\b|the\b)[a-z]+){0,4})\s*(\([^)]{0,200}\))?\s*(?=[.;,\n\x1e]|$)", re.I)
STOP = re.compile(r"^\s*(?:[A-Z][A-Z .&/-]*JURISDICTION\b|The Judgments? of the Court|J\s?U\s?D\s?G\s?M\s?E\s?N\s?T\s*$|"
                  r"Judgment / Order of the Supreme Court)", re.M)


def year(y: int) -> list[tuple]:
    out = []
    for cid, d in load(y).items():
        pages = d["pages"] if d else []
        stop = next((i for i, p in enumerate(pages) if STOP.search(p)), len(pages))
        out += [(cid, i + 1, re.sub(r"\s+", " ", p[max(0, m.start() - 160): m.end()]))
                for i, p in enumerate(pages[: stop + 1]) for m in LABEL.finditer(p)]
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as pool:
        printed = [r for x in pool.map(year, range(2018, 2027)) for r in x]
    n = Counter(r[0] for r in printed)
    for db in sys.argv[1:] or ["data/law.db"]:
        rows = defaultdict(Counter)
        for c, e, raw in sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
                "SELECT citing_id, evidence_text, cited_raw FROM treatments WHERE evidence_type='case_law_cited' "
                "AND label LIKE '%overruled%' AND label NOT LIKE '%need not%'"):
            rows[c][e, raw] += 1
        got = {}                          # printed groups stored; the same list printed twice counts twice
        for c, k in rows.items():
            times: dict[str, int] = {}
            for (e, _), x in k.items():
                times[e] = max(times.get(e, 0), x)
            got[c] = sum(times.values())
        miss = {c: k - got.get(c, 0) for c, k in n.items() if k > got.get(c, 0)}
        print(f"{db}: {len(printed)} printed in {len(n)} PDFs, {sum(miss.values())} missed in {len(miss)} PDFs")
        for r in printed:
            if r[0] in miss:
                print("   ", r[0], "p.", r[1], "|", r[2][-150:])
