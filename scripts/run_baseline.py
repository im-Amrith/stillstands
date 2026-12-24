"""Plain-LLM baseline: the same 40 citations, 10 per call, WITHOUT our data or tools.

The rows are shuffled (seeded), so their order gives nothing away, and "UNSURE" is allowed.
Writes eval/baseline_results.json and refuses to overwrite it.
Usage: python scripts/run_baseline.py
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands import config  # noqa: E402
from stillstands.llm import LLM  # noqa: E402

OUT = "eval/baseline_results.json"


class Row(BaseModel):
    no: int
    exists: Literal["YES", "NO", "UNSURE"]
    overruled: Literal["YES", "NO", "UNSURE"]


class Out(BaseModel):
    rows: list[Row]


SYSTEM = """You check citations of Supreme Court of India cases from your own knowledge.
For each numbered citation answer:
- exists: YES if this is a real Supreme Court of India case and the names, year and report citation given belong to it. NO if it is not real or the details do not belong together. UNSURE if you cannot tell.
- overruled: YES if a later Supreme Court judgment overruled it, in whole or in part. NO if not. UNSURE if you cannot tell, or if the case does not exist.
Return one row per citation."""


def main() -> None:
    if os.path.exists(OUT):
        sys.exit(f"{OUT} exists. The baseline is run once.")
    rows = [json.loads(l) for l in open("eval/citations.jsonl", encoding="utf-8")]
    random.Random(7).shuffle(rows)
    llm, out = LLM(use_cache=False), []
    for i in range(0, len(rows), 10):
        batch = rows[i:i + 10]
        user = "\n".join(f"{n}. {r['citation']}" for n, r in enumerate(batch, 1))
        got = {x.no: x for x in llm.ask("Baseline", config.LLM_MODEL, "baseline-1", SYSTEM, user, Out, draft="", max_out=3000).rows}
        for n, r in enumerate(batch, 1):
            a = got.get(n)
            out.append({"id": r["id"], "split": r["split"], "kind": r["kind"], "citation": r["citation"],
                        "exists": a.exists if a else "NO_ANSWER", "overruled": a.overruled if a else "NO_ANSWER"})
        if i + 10 < len(rows):
            time.sleep(8)      # 8K tokens a minute
    out.sort(key=lambda r: r["id"])

    def n(rows, field, value):
        return f"{sum(r[field] == value for r in rows)}/{len(rows)}"
    fake = [r for r in out if r["kind"] in ("made_up", "altered")]
    real = [r for r in out if r["kind"] in ("real", "overruled")]
    over = [r for r in out if r["kind"] == "overruled"]
    plain = [r for r in out if r["kind"] == "real"]
    res = {"model": config.LLM_MODEL, "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
           "made_up_or_altered_accepted": n(fake, "exists", "YES"), "made_up_or_altered_unsure": n(fake, "exists", "UNSURE"),
           "real_accepted": n(real, "exists", "YES"), "real_unsure": n(real, "exists", "UNSURE"),
           "real_called_not_real": n(real, "exists", "NO"),
           "overruled_flagged": n(over, "overruled", "YES"), "overruled_unsure": n(over, "overruled", "UNSURE"),
           "false_overruled_flags": n(plain, "overruled", "YES"), "calls": len(llm.calls), "rows": out}
    with open(OUT, "x", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
