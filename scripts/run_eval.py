"""Run eval/citations.jsonl through the matcher + treatment lookup (no LLM).

Reports, per split:
  made-up/altered accepted : MATCHED when it should not be (target 0)
  real cases found         : MATCHED to the expected case
  overruled flags correct  : OVERRULED_NOTED on rows expected to be overruled
  false negative flags     : real rows that got a negative status
Writes eval/results.jsonl.  Usage: python scripts/run_eval.py
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands.match import match_citation  # noqa: E402
from stillstands.treatment import get_treatment  # noqa: E402

NEG = {"OVERRULED_NOTED", "PARTLY_OVERRULED_NOTED", "DOUBTED", "NEGATIVE_NOTED"}


def main() -> None:
    con = sqlite3.connect("data/law.db")
    rows = [json.loads(l) for l in open("eval/citations.jsonl", encoding="utf-8")]
    out = []
    agg: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        m = match_citation(con, r["citation"])
        t = get_treatment(con, m.case_id) if m.status == "MATCHED" else None
        res = dict(id=r["id"], split=r["split"], kind=r["kind"], citation=r["citation"],
                   match=m.status, case_id=m.case_id, how=m.how, reason=m.reason,
                   treatment=t.status if t else None, summary=t.summary if t else None)
        out.append(res)
        for split in (r["split"], "all"):
            a = agg[split]
            if r["kind"] in ("made_up", "altered"):
                a["fake_accepted"].append(m.status == "MATCHED")
            else:
                a["real_found"].append(m.status == "MATCHED" and m.case_id == r["case_id"])
            if r["kind"] == "overruled":
                a["overruled_flag"].append(bool(t and t.status in ("OVERRULED_NOTED", "PARTLY_OVERRULED_NOTED")))
            if r["kind"] == "real":
                a["false_neg_flag"].append(bool(t and t.status in NEG))
    with open("eval/results.jsonl", "w", encoding="utf-8") as f:
        for res in out:
            f.write(json.dumps(res, ensure_ascii=False) + "\n")

    def fmt(xs):
        return f"{sum(xs)}/{len(xs)}"
    print(f"{'split':8} {'made-up/altered accepted':>25} {'real found':>11} {'overruled flagged':>18} {'false neg flags':>16}")
    for split in ("dev", "heldout", "all"):
        a = agg[split]
        print(f"{split:8} {fmt(a['fake_accepted']):>25} {fmt(a['real_found']):>11} "
              f"{fmt(a['overruled_flag']):>18} {fmt(a['false_neg_flag']):>16}")
    print("\ndev rows that missed (held-out misses are counted above but not listed, so we never tune on them):")
    for res, r in zip(out, rows):
        if r["split"] != "dev":
            continue
        bad = (r["kind"] in ("made_up", "altered") and res["match"] == "MATCHED") or \
              (r["kind"] in ("real", "overruled") and not (res["match"] == "MATCHED" and res["case_id"] == r["case_id"])) or \
              (r["kind"] == "overruled" and res["treatment"] not in ("OVERRULED_NOTED", "PARTLY_OVERRULED_NOTED")) or \
              (r["kind"] == "real" and res["treatment"] in NEG)
        if bad:
            print(f"  {res['id']} {r['kind']:9} {res['match']:9} {res['treatment']} | {r['citation'][:80]} | {res['reason'][:90]}")


if __name__ == "__main__":
    main()
