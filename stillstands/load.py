"""Turn an upload into text, in memory. Nothing is written to disk and nothing is logged.

load_pdf is adapted from rag/ingest.py in Compliance Claw (pypdf first, then PyMuPDF). See REUSED.md.
"""
from __future__ import annotations

import io
import re

MAX_BYTES, MAX_PAGES, MAX_CHARS = 5 * 1024 * 1024, 20, 100_000


class BadUpload(Exception):
    """The message is shown to the user."""


def _readable(pages: list[str]) -> bool:
    text = "".join(pages)
    return len(text.strip()) > 50 * max(1, len(pages)) and sum(c.isalpha() for c in text) > len(text) * 0.4


def load_pdf(data: bytes) -> list[str]:
    """Text of each page. pypdf first; PyMuPDF if pypdf fails or finds little text."""
    from pypdf import PdfReader
    import pymupdf

    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise BadUpload("This PDF is password-protected. Remove the password and try again.")
            if len(doc) > MAX_PAGES:
                raise BadUpload(f"This PDF has {len(doc)} pages. The limit is {MAX_PAGES}.")
    except BadUpload:
        raise
    except Exception:
        raise BadUpload("We could not open this file as a PDF. Paste the text instead.") from None
    try:
        pages = [p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages]
        if _readable(pages):
            return pages
    except Exception:
        pass
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = [p.get_text() for p in doc]
    if not _readable(pages):
        raise BadUpload("We found no readable text in this PDF. It may be a scan. Paste the text instead.")
    return pages


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = "".join(c for c in text if c in "\n\t" or c.isprintable())
    return re.sub(r"\n{4,}", "\n\n\n", text).strip()


def load_upload(name: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise BadUpload("This file is over 5 MB.")
    if data.startswith(b"%PDF"):
        text = "\n\n".join(load_pdf(data))
    elif name.lower().endswith((".txt", ".md")):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    else:
        raise BadUpload("Upload a PDF or a .txt file, or paste the text.")
    return check_text(text)


def check_text(text: str) -> str:
    text = clean(text)
    if len(text) < 20:
        raise BadUpload("There is no text to check yet. Paste a draft or upload a file.")
    if len(text) > MAX_CHARS:
        raise BadUpload(f"This text has {len(text):,} characters. The limit is {MAX_CHARS:,}.")
    return text
