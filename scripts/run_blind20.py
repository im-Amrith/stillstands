"""Score eval/blind20.jsonl ONCE and freeze the result. No LLM.

--check validates the format without running the matcher, so nobody learns anything from it.
Usage: python scripts/run_blind20.py [--check | --after-fixes]
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
ROWS, OUT, AFTER = "eval/blind20.jsonl", "eval/blind20_results.json", "eval/blind20_after_fixes.json"
CODE = ["match.py", "names.py", "cites.py", "aliases.py", "treatment.py", "labels.py"]
NEG = {"OVERRULED_NOTED", "PARTLY_OVERRULED_NOTED"}


def load(path: str = ROWS) -> list[dict]:
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    problems = []
    for i, r in enumerate(rows, 1):
        if not str(r.get("id", "")).strip() or not str(r.get("citation", "")).strip():
            problems.append(f"line {i}: needs id and citation")
        if r.get("truth") not in ("real", "made_up", "altered"):
            problems.append(f"line {i}: truth must be real, made_up or altered")
        if r.get("truth") == "real" and not isinstance(r.get("overruled"), bool):
            problems.append(f"line {i}: real rows need overruled true or false")
    if len({r.get("id") for r in rows}) != len(rows):
        problems.append("ids repeat")
    if len(rows) != 20:
        problems.append(f"expected 20 rows, found {len(rows)}")
    if problems:
        sys.exit("\n".join(problems))
    return rows


def sha(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read().replace(b"\r\n", b"\n")).hexdigest()


def score(con, rows: list[dict]) -> dict:
    from stillstands.match import match_citation
    from stillstands.treatment import get_treatment

    out = []
    for r in rows:
        m = match_citation(con, r["citation"])
        t = get_treatment(con, m.case_id) if m.status == "MATCHED" else None
        title = con.execute("SELECT title FROM cases WHERE id=?", (m.case_id,)).fetchone()[0] if m.case_id else None
        out.append({**r, "match": m.status, "matched_title": title, "reason": m.reason,
                    "treatment": t.status if t else None, "summary": t.summary if t else None})
    fake = [r for r in out if r["truth"] != "real"]
    real = [r for r in out if r["truth"] == "real"]
    over = [r for r in real if r["overruled"]]

    def frac(xs, test):
        return f"{sum(map(test, xs))}/{len(xs)}"
    return {"made_up_or_altered_accepted": frac(fake, lambda r: r["match"] == "MATCHED"),
            "real_matched": frac(real, lambda r: r["match"] == "MATCHED"),
            "overruled_flagged": frac(over, lambda r: r["treatment"] in NEG),
            "false_overruled_flags": frac([r for r in real if not r["overruled"]], lambda r: r["treatment"] in NEG),
            "note": "real_matched counts a match to any case: check matched_title by hand.", "rows": out}


def main() -> None:
    if not os.path.exists(ROWS):
        sys.exit(f"{ROWS} not written yet. Format: eval/blind20.example.jsonl")
    rows = load()
    if "--check" in sys.argv:
        print("format OK, 20 rows. Not scored.")
        return
    if "--after-fixes" in sys.argv:
        # The rows have been seen by now: this is a regression check, never "the blind result".
        import sqlite3

        r = {"label": "Blind 20, after fixes, not blind", "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
             **score(sqlite3.connect("file:data/law.db?mode=ro", uri=True), rows)}
        json.dump(r, open(AFTER, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
        print(json.dumps({k: v for k, v in r.items() if k != "rows"}, indent=1))
        for x in r["rows"]:
            print(x["id"], x["truth"], x["match"], x["treatment"], "|", x["citation"][:70], "|", (x["summary"] or x["reason"] or "")[:150])
        return
    if os.path.exists(OUT):
        sys.exit(f"{OUT} exists: the blind set has already been run once. Report that result as it is.")
    import sqlite3

    def git(*a):
        return subprocess.run(["git", *a], capture_output=True, text=True).stdout.strip()
    res = {"run_at": datetime.now().astimezone().isoformat(timespec="seconds"), "commit": git("rev-parse", "HEAD"),
           "uncommitted_code": bool(git("status", "--porcelain", "stillstands")), "rows_sha256": sha(ROWS),
           "code_sha256": {f: sha(f"stillstands/{f}") for f in CODE},
           **score(sqlite3.connect("data/law.db"), rows)}
    with open(OUT, "x", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
