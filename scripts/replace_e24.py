"""Replace eval row e24 (its 'overruled' label came from a dissent) with a case the Court overruled. Run once, seed fixed.

Pool: cases whose overruling judgment says so in its own words, for the majority or a unanimous bench, not already in an eval
set, and with a known SCC citation (the style of the old row).
"""
import json
import random
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
con = sqlite3.connect(ROOT / "data" / "law.db")
path = ROOT / "eval" / "citations.jsonl"
rows = [json.loads(l) for l in open(path, encoding="utf-8")]
blind = (ROOT / "eval" / "blind20_results.json").read_text(encoding="utf-8")
used = {r["case_id"] for r in rows}
pool = []
for cid, title in con.execute("SELECT DISTINCT o.cited_id, c.title FROM overrulings o JOIN cases c ON c.id=o.cited_id JOIN treatments t ON "
                              "t.cited_id=o.cited_id AND t.citing_id=o.citing_id AND t.evidence_type='case_law_cited' AND t.label='overruled' "
                              "WHERE o.opinion='court' AND o.kind='SELF' ORDER BY o.cited_id"):
    scc = con.execute("SELECT key FROM aliases WHERE case_id=? AND kind='SCC' ORDER BY seen DESC", (cid,)).fetchone()
    if cid not in used and title not in blind and scc:
        pool.append((cid, title, scc[0]))
cid, title, scc = random.Random(20261225).choice(pool)
print(len(pool), cid, title, scc)
y, v, p = re.search(r"(\d{4})\D+(\d+)\D+(\d+)", scc).groups()
short = re.sub(r"\s*(?:&|and)\s*(?:ors|anr|others|another)\.?\s*$", "", re.sub(r"\s+", " ", title), flags=re.I)
short = re.sub(r"\s*(?:&|and)\s*(?:ors|anr|others|another)\.?(?=\s+versus)", "", short, flags=re.I).replace(" versus ", " v. ").title()
for r in rows:
    if r["id"] == "e24" and r["case_id"] == "2018_12_1085_1100":
        r.update(citation=f"{short}, ({y}) {v} SCC {p}", case_id=cid,
                 note="Replaced 25 Dec 2026: the old row (Hyundai Engineering) was marked overruled only in a dissent.")
        print(r)
path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
