"""Check one draft from the command line and print the report.
Usage: python scripts/check_draft.py FILE [--no-llm] [--no-cache] [--json OUT]
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands import config  # noqa: E402
from stillstands.contracts import Report  # noqa: E402
from stillstands.graph import stream  # noqa: E402
from stillstands.llm import LLM  # noqa: E402
from stillstands.reporter import to_text  # noqa: E402

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    if "--no-llm" in args:
        config.api_key = lambda: ""
    llm, t0 = LLM(use_cache="--no-cache" not in args), time.time()
    for item in stream(open(args[0], encoding="utf-8").read(), llm):
        if isinstance(item, Report):
            print("\n" + to_text(item))
            if "--json" in args:
                with open(args[args.index("--json") + 1], "w", encoding="utf-8", newline="\n") as f:
                    f.write(item.model_dump_json(indent=1))
        elif item["status"] != "started":
            print(f"{item['agent']:<11}{item['status']:<8}{item['seconds']:>6.2f}s  {item['detail']}")
    print(f"\n{time.time() - t0:.1f} seconds. LLM calls: "
          + (", ".join(f"{c['agent']} {c['model']} {c['status']} {c['seconds']}s "
                       f"{c.get('tokens_in', '-')}+{c.get('tokens_out', '-')} tokens" for c in llm.calls) or "none"))
