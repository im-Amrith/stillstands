"""Run the samples live and save their reports for the page ("saved result").

    python scripts/save_samples.py            all three
    python scripts/save_samples.py 2_mixed    one

A run where an agent had to do without its AI step is not saved.
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stillstands.app import SAMPLE_INFO, SAMPLES, _sample_text  # noqa: E402
from stillstands.graph import stream  # noqa: E402
from stillstands.llm import LLM  # noqa: E402

bad = 0
for s in sys.argv[1:] or SAMPLE_INFO:
    t0, events, report = time.time(), [], None
    for item in stream(_sample_text(s), LLM(use_cache=False)):
        if isinstance(item, dict):
            events.append(item)
        else:
            report = item
    secs = round(time.time() - t0, 1)
    limited = [e["agent"] for e in events if e["status"] == "limited"]
    if limited:
        bad = 1
        print(f"{s}: NOT saved, no AI step for {', '.join(limited)}")
        continue
    out = {"saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seconds": secs,
           "events": [e for e in events if e["status"] != "started"], "report": report.model_dump(mode="json")}
    (SAMPLES / f"{s}.report.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{s}: saved, {secs} s, {report.counts}")
sys.exit(bad)
