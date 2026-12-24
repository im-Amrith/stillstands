"""Time and peak memory for the samples and one fresh PDF upload, in a container limited like Render's free plan.

    docker build -f deploy/measure.Dockerfile -t stillstands-measure .
    python deploy/measure.py [--live]      --live also uses the LLM key from .env (up to 4 calls per model)
Each check gets a fresh container, so its peak is its own.
"""
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import requests

ROOT = Path(__file__).resolve().parents[1]
UPLOAD = """NOTE FOR THE PETITIONER

1. In Maneka Gandhi v. Union of India, (1978) 1 SCC 248, the Court held that a procedure under Article 21 must be fair, just and reasonable.

2. In Vishaka v. State of Rajasthan, (1997) 6 SCC 241, the Court laid down guidelines against sexual harassment at the workplace.

3. In Joseph Shine v. Union of India, (2019) 3 SCC 39, the Court struck down section 497 of the Indian Penal Code."""


def docker(*a):
    return subprocess.run(["docker", *a], capture_output=True, text=True, encoding="utf-8").stdout.strip()


def one(job):
    i, (name, live) = job
    c, port = f"ss-measure-{i}", 8300 + i
    docker("rm", "-f", c)
    env = ["--env-file", str(ROOT / ".env")] if live else ["-e", "LLM_API_KEY="]
    t0 = time.time()
    docker("run", "-d", "--name", c, "--memory", "512m", "--memory-swap", "512m", "--cpus", "0.1", *env,
           "-p", f"127.0.0.1:{port}:8000", "stillstands-measure")
    url = f"http://127.0.0.1:{port}"
    try:
        while True:
            try:
                if requests.get(url + "/health", timeout=5).ok:
                    break
            except requests.RequestException:
                if time.time() - t0 > 150:
                    return f"{name}: did not start"
                time.sleep(0.5)
        start, t1 = time.time() - t0, time.time()
        if name == "upload":
            d = pymupdf.open()
            d.new_page().insert_textbox((50, 50, 550, 780), UPLOAD, fontsize=11)
            r = requests.post(url + "/api/check", files={"file": ("note.pdf", d.tobytes(), "application/pdf")}, timeout=300)
        else:
            r = requests.post(url + "/api/check", data={"sample": name}, timeout=300)
        took = time.time() - t1
        last = json.loads(r.text.strip().splitlines()[-1])
        ok = last["report"]["counts"] if "report" in last else last
        notes = last.get("report", {}).get("notices")
        peak = docker("exec", c, "sh", "-c", "grep VmHWM /proc/1/status; cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory/memory.max_usage_in_bytes 2>/dev/null")
        oom = docker("inspect", "-f", "{{.State.OOMKilled}}", c)
        p = peak.split()
        return (f"{name:<18} live={live!s:<5} start {start:5.1f}s  check {took:5.1f}s  process peak {int(p[1]) / 1024:.0f} MB  "
                f"container peak incl. file cache {int(p[3]) / 2**20:.0f} MB  oom={oom}  {ok} {notes}")
    except Exception as e:
        return f"{name} live={live}: {type(e).__name__} {e}; oom={docker('inspect', '-f', '{{.State.OOMKilled}}', c)}"
    finally:
        docker("rm", "-f", c)


if __name__ == "__main__":
    names = [p.stem for p in sorted((ROOT / "samples").glob("*.txt"))] + ["upload"]
    live = "--live" in sys.argv
    with ThreadPoolExecutor(1 if live else 4) as pool:          # live runs go one by one: the LLM has a per-minute limit
        for line in pool.map(one, enumerate((n, live) for n in names)):
            print(line, flush=True)
