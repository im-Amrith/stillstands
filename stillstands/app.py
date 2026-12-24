"""The web app: FastAPI and one static page. Drafts are checked in memory; nothing is stored and no text is logged.

Run:  uvicorn stillstands.app:app --port 8000
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import queue
import re
import secrets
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
RUNS = threading.Semaphore(1)                # one check at a time: the free host has 512 MB
MAX_WAITING = 4
PER_CLIENT, WINDOW = 12, 600                 # checks of any kind per visitor in ten minutes
AI_PER_VISITOR = int(os.getenv("AI_CHECKS_PER_VISITOR") or 5)      # checks that use AI, per visitor in 24 hours
AI_PER_DAY = int(os.getenv("AI_CHECKS_PER_DAY") or 25)             # ... and for the whole site
_seen: dict[str, deque] = defaultdict(deque)
_ai: dict[str, deque] = defaultdict(deque)   # "" is the whole site
_waiting = 0
_lock = threading.Lock()
_salt = secrets.token_bytes(16)              # addresses are only kept as a hash that dies with the process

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


def _visitor(request: Request) -> str:
    """A hash of the visitor's address. Render's edge sets cf-connecting-ip itself; elsewhere we use the connection."""
    ip = (request.headers.get("cf-connecting-ip") if os.getenv("RENDER") else None) or (request.client.host if request.client else "?")
    try:
        a = ipaddress.ip_address(ip)
        if a.version == 6:                   # one home has a whole /64
            ip = str(ipaddress.ip_network(f"{a}/64", strict=False))
    except ValueError:
        pass
    return hashlib.sha256(_salt + ip.encode()).hexdigest()


def _ai_off(client: str) -> str:
    """'' if this check may use AI (and count it), else why not."""
    now = time.time()
    with _lock:
        for k in (client, ""):
            while _ai[k] and now - _ai[k][0] > 86400:
                _ai[k].popleft()
        if len(_ai[client]) >= AI_PER_VISITOR:
            return "visitor_limit"
        if len(_ai[""]) >= AI_PER_DAY:
            return "site_limit"
        _ai[client].append(now)
        _ai[""].append(now)
        return ""


LIMIT_TEXT = {
    "visitor_limit": f"You have used your {AI_PER_VISITOR} AI checks for today. This check uses the database and text matching only. "
                     "The saved samples still show full results.",
    "site_limit": "This free site has used its AI checks for today. This check uses the database and text matching only. "
                  "The saved samples still show full results.",
}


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


@app.api_route("/health", methods=["GET", "HEAD"])
def health():
    """For the host. Reads one row, so it also fails if the database is missing."""
    try:
        con = sqlite3.connect(f"file:{config.DB_PATH.as_posix()}?mode=ro", uri=True)
        ok = con.execute("SELECT 1 FROM cases LIMIT 1").fetchone()
        con.close()
    except sqlite3.Error:
        ok = None
    return JSONResponse({"status": "ok" if ok else "database missing"}, status_code=200 if ok else 503)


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
        global _waiting
        with RUNS:
            with _lock:
                _waiting -= 1
            try:
                for item in stream(draft, llm):
                    out.put(item if isinstance(item, dict) else {"report": item.model_dump(mode="json")})
            except Exception as e:           # never echo the message: it could hold draft text
                print(f"check failed: {type(e).__name__}")
                out.put({"error": "Something went wrong on our side and the check stopped. Try again."})
        out.put(None)

    def lines() -> Iterator[str]:
        yield json.dumps({"draft": draft, "limit": LIMIT_TEXT.get(llm.off)}) + "\n"
        while (item := out.get()) is not None:
            yield json.dumps(item, ensure_ascii=False) + "\n"

    threading.Thread(target=work, daemon=True).start()      # started here, so a visitor who leaves early still frees the queue
    return lines()


@app.post("/api/check")
def check(request: Request, text: str = Form(""), sample: str = Form(""), file: UploadFile | None = File(None)):
    global _waiting
    who = _visitor(request)
    if not _allowed(who):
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
    with _lock:
        if _waiting >= MAX_WAITING:
            return _error("Several checks are waiting already. Try again in a minute, or open a saved sample.", 503)
        _waiting += 1
    # A sample is run live on request, so it must not come from the cache.
    return StreamingResponse(_lines(draft, LLM(use_cache=not sample, off=_ai_off(who) if LLM().available else "")), media_type="application/x-ndjson",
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
