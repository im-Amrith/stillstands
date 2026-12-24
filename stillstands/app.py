"""The web app: FastAPI and one static page. Drafts are checked in memory; nothing is stored and no text is logged.

Run:  uvicorn stillstands.app:app --port 8000
"""
from __future__ import annotations

import json
import queue
import re
import sqlite3
import threading
import time
from collections import defaultdict, deque
from collections.abc import Iterator
from datetime import datetime, timezone

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, load, reporter
from .graph import stream
from .llm import LLM

STATIC, SAMPLES = config.ROOT / "static", config.ROOT / "samples"
SAMPLE_INFO = {
    "1_overruled": ("Court note, bribery case", "Relies on a well-known case that a later judgment overruled in part."),
    "2_mixed": ("Property note, three things wrong", "One real case, one we cannot find, and one quote with a word missing."),
    "3_privacy_policy": ("Privacy policy, made-up company", "A short policy with gaps against India's data protection law."),
}
RUNS = threading.Semaphore(3)                # checks at the same time
PER_CLIENT, WINDOW = 12, 600                 # checks per address in ten minutes
_seen: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()

app = FastAPI(title="StillStands", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    size = request.headers.get("content-length", "")
    if request.method == "POST" and (not size.isdigit() or int(size) > load.MAX_BYTES + 200_000):
        return _error("This file is over 5 MB.", 413)
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
                                            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r


def _error(text: str, code: int = 400) -> JSONResponse:
    return JSONResponse({"error": text}, status_code=code)


def _allowed(client: str) -> bool:
    now = time.time()
    with _lock:
        q = _seen[client]
        while q and now - q[0] > WINDOW:
            q.popleft()
        if len(q) >= PER_CLIENT:
            return False
        q.append(now)
        if len(_seen) > 5000:
            for k in [k for k, v in _seen.items() if not v or now - v[-1] > WINDOW]:
                del _seen[k]
        return True


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/start")
def start() -> dict:
    """What the first screen needs: samples and what the database covers."""
    con = sqlite3.connect(config.DB_PATH)
    cov = reporter.coverage(con)
    con.close()
    return {"samples": [{"id": i, "title": t, "about": a} for i, (t, a) in SAMPLE_INFO.items()], "coverage": cov,
            "live": LLM().available}


def _sample_text(sample: str) -> str | None:
    if sample not in SAMPLE_INFO:
        return None
    return load.clean((SAMPLES / f"{sample}.txt").read_text(encoding="utf-8"))


@app.get("/api/samples/{sample}")
def saved(sample: str):
    text, p = _sample_text(sample), SAMPLES / f"{sample}.report.json"
    if text is None or not p.exists():
        return _error("We don't have that sample.", 404)
    return {"draft": text, **json.loads(p.read_text(encoding="utf-8"))}


def _lines(draft: str, llm: LLM) -> Iterator[str]:
    """One JSON object per line: the draft as we read it, progress events, then the report."""
    out: queue.Queue = queue.Queue()

    def work() -> None:
        with RUNS:
            try:
                for item in stream(draft, llm):
                    out.put(item if isinstance(item, dict) else {"report": item.model_dump(mode="json")})
            except Exception as e:           # never echo the message: it could hold draft text
                print(f"check failed: {type(e).__name__}")
                out.put({"error": "Something went wrong on our side and the check stopped. Try again."})
        out.put(None)

    yield json.dumps({"draft": draft}) + "\n"
    threading.Thread(target=work, daemon=True).start()
    while (item := out.get()) is not None:
        yield json.dumps(item, ensure_ascii=False) + "\n"


@app.post("/api/check")
def check(request: Request, text: str = Form(""), sample: str = Form(""), file: UploadFile | None = File(None)):
    if not _allowed(request.client.host if request.client else "?"):
        return _error("You have run many checks in a short time. Wait ten minutes, or open a saved sample.", 429)
    try:
        if sample:
            draft = _sample_text(sample)
            if draft is None:
                return _error("We don't have that sample.", 404)
        elif file is not None and file.filename:
            draft = load.load_upload(file.filename, file.file.read(load.MAX_BYTES + 1))
        else:
            draft = load.check_text(text)
    except load.BadUpload as e:
        return _error(str(e))
    # A sample is run live on request, so it must not come from the cache.
    return StreamingResponse(_lines(draft, LLM(use_cache=not sample)), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no"})


class Approval(BaseModel):
    name: str


@app.post("/api/approve")
def approve(a: Approval):
    """Gives the time and wording for an approval. We keep no record: it lives on the page and in the printed report."""
    name = re.sub(r"\s+", " ", "".join(c for c in a.name if c.isprintable())).strip()
    if sum(c.isalpha() for c in name) < 2 or len(name) > 80:
        return _error("Type your full name to approve the report.")
    now = datetime.now(timezone.utc)
    return {"approved_by": name, "approved_at": now.isoformat(timespec="seconds"), "status_text": f"Reviewed and approved by {name}"}


app.mount("/static", StaticFiles(directory=STATIC), name="static")
