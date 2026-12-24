"""Stress test of the matcher, fixed random seed. No LLM.

200 real cases from our index, each written four ways:
  swapped   one party replaced by another case's party. Half keep the real report citation, half give only the year.
            A swapped pair that is itself a real case, or the same party under another name, is skipped. Target: 0 MATCHED.
  unchanged the names as printed, with the citation (half) or the year (half).
  messy     the same, with abbreviations, '& Ors' added or dropped, and initials missing.
Usage: python scripts/stress_test.py [--seed N] [--db PATH] [--show]     Writes eval/stress_results.json (default seed only).
"""
from __future__ import annotations

import json
import random
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stillstands.match import match_citation  # noqa: E402
from stillstands.names import tokens  # noqa: E402

SEED, N = 20261225, 200
SHORT = [(r"\bLIMITED\b", "Ltd."), (r"\bPRIVATE\b", "Pvt."), (r"\bGOVERNMENT\b", "Govt."), (r"\bCOMMISSIONER\b", "Commr."),
         (r"\bUTTAR PRADESH\b", "U.P."), (r"\bMADHYA PRADESH\b", "M.P."), (r"\bUNION OF INDIA\b", "UOI"), (r"\bCOMPANY\b", "Co."),
         (r"\bAND\b", "&"), (r"\bCORPORATION\b", "Corpn."), (r"\bDISTRICT\b", "Distt."), (r"\bASSOCIATION\b", "Assn.")]


def messy(name: str, rng: random.Random) -> str:
    s = name
    for a, b in SHORT:
        s = re.sub(a, b, s, flags=re.I)
    s = re.sub(r"\s*(?:&|AND)\s*(?:ORS|ANR|OTHERS|ANOTHER)\b\.?", "", s, flags=re.I) if rng.random() < 0.5 else s
    if not re.search(r"ors|anr|others|another", s, re.I):
        s += rng.choice([" & Ors.", " and Anr.", ""])
    # Missing initials: 'S.K. SHARMA' -> 'SHARMA', only if a name of 4+ letters is left.
    cut = re.sub(r"^(?:[A-Z]\.\s?){1,3}(?=[A-Z][A-Za-z]{3})", "", s)
    return cut.title() if rng.random() < 0.5 else cut


def same_party(a: str, b: str) -> bool:
    x, y = set(tokens(a)), set(tokens(b))
    return not x or not y or x <= y or y <= x


def build(con: sqlite3.Connection, seed: int) -> list[dict]:
    rng = random.Random(seed)
    # A draft can only name both parties if our source does.
    rows = con.execute("SELECT id, petitioner, respondent, citation, year FROM cases WHERE petitioner != '' AND respondent != '' "
                       "AND citation != '' AND pet_norm != '' AND res_norm != '' ORDER BY id").fetchall()
    # Official tails do not make another party: 'Lok Prahari through its General Secretary' is Lok Prahari.
    norm = lambda s: " ".join(tokens(re.split(r"(?i)[\s,]+(?:through|thr|rep\.? ?by|represented by)\b", s)[0]))  # noqa: E731
    real = {(norm(p), norm(r)) for _, p, r, *_ in rows}
    out: list[dict] = []
    picks = rng.sample(rows, N * 3)
    skipped = 0
    for cid, p, r, cite, year in picks:
        if len(out) == N:
            break
        o = rng.choice(rows)
        left = rng.random() < 0.5
        sp, sr = (o[1], r) if left else (p, o[2])
        if same_party(*((o[1], p) if left else (o[2], r))) or (norm(sp), norm(sr)) in real or (norm(sr), norm(sp)) in real:
            skipped += 1
            continue
        tail = cite.replace("S.C.R.", "SCR") if len(out) % 2 == 0 else f"({year})"
        out.append({"case_id": cid, "with_citation": len(out) % 2 == 0,
                    "swapped": f"{sp} v. {sr} {tail}", "unchanged": f"{p} v. {r} {tail}",
                    "messy": f"{messy(p, rng)} v. {messy(r, rng)} {tail}"})
    print(f"seed {seed}: {len(out)} cases, {skipped} swaps skipped (same party, or a real pair)")
    return out


def main() -> None:
    a = sys.argv
    seed = int(a[a.index("--seed") + 1]) if "--seed" in a else SEED
    db = a[a.index("--db") + 1] if "--db" in a else str(ROOT / "data" / "law.db")
    con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    rows = build(con, seed)
    res: dict[str, Counter] = {}
    bad = []
    for kind in ("swapped", "unchanged", "messy"):
        for with_c in (True, False):
            c = res.setdefault(f"{kind}, {'real citation' if with_c else 'names and year only'}", Counter())
            for r in rows:
                if r["with_citation"] != with_c:
                    continue
                m = match_citation(con, r[kind])
                wrong = m.status == "MATCHED" and (kind == "swapped" or m.case_id != r["case_id"])
                c["WRONG CASE MATCHED" if wrong else m.status] += 1
                if wrong or kind != "swapped" and m.status != "MATCHED":
                    bad.append({"kind": kind, "text": r[kind], "status": m.status, "matched": m.case_id, "expected": r["case_id"],
                                "reason": m.reason[:200]})
    for k, c in res.items():
        print(f"{k:34} of {sum(c.values()):3}: {dict(c.most_common())}")
    if "--show" in a:
        for b in bad:
            print(b["kind"], b["status"], b["matched"] or "", b["expected"], "|", b["text"][:170], "|", b["reason"][:110])
    if seed == SEED and "--db" not in a:
        (ROOT / "eval" / "stress_results.json").write_text(json.dumps(
            {"seed": seed, "cases": len(rows), "results": {k: dict(v) for k, v in res.items()}, "not_as_expected": bad},
            indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
