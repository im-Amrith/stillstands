"""Judgment PDFs: fetch one on demand, read its text, find a quoted passage or the passages near a claim."""
from __future__ import annotations

import difflib
import math
import re
import sqlite3
import threading
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import requests

from . import config

URL = "https://indian-supreme-court-judgments.s3.amazonaws.com/data/pdf/year={y}/english/{id}_EN.pdf"
MAX_BYTES = 40_000_000


class NoText(Exception):
    """The judgment PDF could not be fetched or has no readable text."""


def prefetch(con: sqlite3.Connection, case_ids: list[str], seconds: float = 15) -> None:
    """Download the PDFs we are about to need, four at a time. Whatever misses the deadline is skipped later."""
    years = [con.execute("SELECT tar_year FROM cases WHERE id=?", (i,)).fetchone()[0] for i in case_ids]
    pool = ThreadPoolExecutor(4)
    wait([pool.submit(_get, i, y) for i, y in zip(case_ids, years)], timeout=seconds)
    pool.shutdown(wait=False, cancel_futures=True)


def pdf_path(con: sqlite3.Connection, case_id: str, download: bool = True) -> tuple[Path, str]:
    """(local path, public URL). Raises NoText."""
    return _get(case_id, con.execute("SELECT tar_year FROM cases WHERE id=?", (case_id,)).fetchone()[0], download)


def _get(case_id: str, year: int, download: bool = True) -> tuple[Path, str]:
    if not re.fullmatch(r"[A-Za-z0-9_]+", case_id):
        raise NoText("bad case id")
    url = URL.format(y=year, id=case_id)
    for d in config.PDF_DIRS:
        p = d / str(year) / f"{case_id}_EN.pdf"
        if p.exists():
            return p, url
    if not download:
        raise NoText("the judgment PDF did not arrive in time")
    p = config.PDF_DIRS[-1] / str(year) / f"{case_id}_EN.pdf"
    try:
        with requests.get(url, timeout=(5, 20), stream=True) as r:
            r.raise_for_status()
            data = b""
            for chunk in r.iter_content(1 << 18):
                data += chunk
                if len(data) > MAX_BYTES:
                    raise NoText("the judgment PDF is too large")
    except requests.RequestException as e:
        raise NoText(f"the judgment PDF could not be downloaded ({type(e).__name__})")
    if not data.startswith(b"%PDF"):
        raise NoText("the download was not a PDF")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{threading.get_ident()}.part")
    tmp.write_bytes(data)
    tmp.replace(p)
    return p, url


_HEADER = re.compile(r"^\s*(?:[A-H]|\d{1,4}|.*S\.\s?C\.\s?R\..*|.*SUPREME COURT REPORTS.*|Digital Supreme Court Reports|"
                     r"\[[A-Z. ]+J\.?\]|[A-Z][A-Z .,&()/'-]+\sv\.?\s[A-Z][A-Z .,&()/'-]+)\s*$")


@lru_cache(maxsize=8)
def pages_of(path: str) -> tuple[str, ...]:
    """Page texts without running headers and margin letters."""
    import pymupdf

    out = []
    with pymupdf.open(path) as d:
        for page in d:
            lines = page.get_text().splitlines()
            keep = [l for i, l in enumerate(lines)
                    if not (_HEADER.match(l) and (i < 6 or i > len(lines) - 4 or len(l.strip()) == 1))]
            out.append("\n".join(keep))
    if sum(map(len, out)) < 500:
        raise NoText("the judgment PDF has no readable text")
    return tuple(out)


_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> list[str]:
    s = unicodedata.normalize("NFKC", text).lower()
    s = re.sub(r"[’‘'`]", "", s)
    s = re.sub(r"(?<=[a-z])[-\u00ad]\s*\n\s*(?=[a-z])", "", s)      # word split across lines
    return _WORD.findall(s)


def _say(draft: str, judgment: str) -> str:
    if not draft:
        return f"the judgment has “{judgment}”, which the draft leaves out"
    if not judgment:
        return f"the draft adds “{draft}”"
    return f"the draft has “{draft}” where the judgment has “{judgment}”"


@dataclass
class QuoteHit:
    status: str                  # EXACT | SCAN_NOISE | ALTERED | NOT_FOUND
    page: int | None = None
    passage: str = ""            # the judgment's own words
    changes: list[str] = field(default_factory=list)


@lru_cache(maxsize=8)
def _index(path: str) -> tuple[list[str], list[int], dict, Counter]:
    toks, page_of = [], []
    for i, t in enumerate(pages_of(path), 1):
        w = words(t)
        toks += w
        page_of += [i] * len(w)
    pos: dict[tuple, list[int]] = {}
    for i in range(len(toks) - 1):
        pos.setdefault((toks[i], toks[i + 1]), []).append(i)
    return toks, page_of, pos, Counter(toks)


def _find_part(q: list[str], path: str) -> tuple[float, int, int, list[str], bool]:
    """Best place for the words q: (share of words found, start, end, changes, only scan noise)."""
    toks, _, pos, freq = _index(path)
    votes: Counter = Counter()
    for i in range(len(q) - 1):
        hits = pos.get((q[i], q[i + 1]), ())
        if len(hits) <= 400:
            for p in hits:
                votes[(p - i) // 4] += 1
    best = (0.0, 0, 0, [], False)
    cands = sorted({b * 4 + d for b, _ in votes.most_common(6) for d in (0,)})
    for at in cands:
        a, b = max(0, at - 6), min(len(toks), at + len(q) + 12)
        win = toks[a:b]
        ops = difflib.SequenceMatcher(None, q, win, autojunk=False).get_opcodes()
        eq = [o for o in ops if o[0] == "equal"]
        if not eq:
            continue
        share = sum(o[2] - o[1] for o in eq) / len(q)
        lo, hi = eq[0][3], eq[-1][4]
        changes, noise = [], True
        for tag, i1, i2, j1, j2 in ops:
            if tag == "equal":
                continue
            inside = j1 >= lo and j2 <= hi
            if tag == "insert" and not inside:
                continue
            dq, dj = q[i1:i2], win[j1:j2]
            if tag == "replace" and not inside:      # unmatched words at either edge of the quote
                dj = dj[:len(dq)] if i1 else dj[-len(dq):]
            if "".join(dq) == "".join(dj):
                continue                             # only the spacing differs
            if tag == "insert" and all(len(w) == 1 or w.isdigit() for w in dj):
                continue                             # margin letters, page and footnote numbers
            changes.append(_say(" ".join(dq), " ".join(dj)))
            # Scan noise: one garbled word for one word, not a number, and not a word the judgment uses elsewhere.
            if not (tag == "replace" and len(dq) == len(dj) and all(
                    difflib.SequenceMatcher(None, x, y).ratio() >= 0.6 and freq[y] <= 1 and freq[x] >= 1
                    and not (x.isdigit() or y.isdigit()) for x, y in zip(dq, dj))):
                noise = False
        # On a tie the later place wins: the court's own text rather than the reporter's headnote.
        if (share, -len(changes)) >= (best[0], -len(best[3])):
            best = (share, a + lo, a + hi, changes, noise)
    return best


def _passage(path: str, a: int, b: int) -> tuple[int, str]:
    """The judgment's own text for words a..b (within one page; a passage may run onto the next)."""
    toks, page_of, _, _ = _index(path)
    page = page_of[a]
    text = re.sub(r"\s+", " ", " ".join(pages_of(path)[page - 1: page_of[max(a, b - 1)]]))
    first = page_of.index(page)
    n, start, end = first, 0, len(text)
    flat = re.sub(r"[’‘'`]", "\u0001", text.lower())
    for m in re.finditer(r"[a-z0-9\u0001]+", flat):
        w = m.group().replace("\u0001", "")
        if not w:
            continue
        if n == a:
            start = m.start()
        if n == b - 1:
            end = m.end()
            break
        n += 1
    return page, text[start:end]


def find_quote(path: str, quote: str) -> QuoteHit:
    """Look for a quoted passage. Omissions ('...') split it; words in [brackets] are the drafter's and are skipped."""
    parts = [p for p in (words(re.sub(r"\[[^\]]*\]", " ", x)) for x in re.split(r"\.\s?\.\s?\.+|…|\*\s?\*\s?\*?", quote))
             if len(p) >= 3]
    if not parts:
        return QuoteHit("NOT_FOUND")
    toks, page_of, _, _ = _index(path)
    res = [_find_part(p, path) for p in parts]
    worst = min(r[0] for r in res)
    first = res[0]
    if worst < 0.6 or first[2] <= first[1]:
        return QuoteHit("NOT_FOUND")
    page, _ = _passage(path, first[1], first[2])
    passage = " … ".join(_passage(path, r[1], r[2])[1] for r in res)
    changes = [c for r in res for c in r[3]]
    if not changes:
        return QuoteHit("EXACT", page, passage)
    return QuoteHit("SCAN_NOISE" if all(r[4] or not r[3] for r in res) else "ALTERED", page, passage, changes)


_VOICE = re.compile(r"\bper[\s,]+(?:the\s+)?(majority|minority)\b|\b(dissenting|minority) (?:opinion|judgment|view)\b", re.I)


def voice(path: str, page: int, passage: str) -> str | None:
    """'majority' or 'minority' if the headnote says whose view this passage is, else None. Front pages only."""
    if page > min(10, len(pages_of(path)) // 6 + 2):
        return None
    before = " ".join(re.sub(r"\s+", " ", t).strip() for t in pages_of(path)[:page])
    at = before.rfind(passage[:200])
    marks = [m for m in _VOICE.finditer(before, 0, max(at, 0))]
    if not marks:
        return None
    return "majority" if (marks[-1].group(1) or "").lower() == "majority" else "minority"


_COMMON = set("the a an of to in and or for is are was be been by on that this it as with from not at which such any "
              "court case held v state union india supreme judgment shall may has have had he she they his her its".split())


_DECIDES = re.compile(r"\b(?:held|we hold|hold that|we conclude|conclusions?|we answer|answered|in our opinion|we are of the view)\b", re.I)
_ARGUES = re.compile(r"\b(?:submitted|contended|argued|urged|learned counsel|learned senior counsel)\b", re.I)


def _stem(w: str) -> str:
    """Crude: 'bribe', 'bribed', 'bribery' and 'immune', 'immunity' should meet."""
    return w[:5]


def passages_for(path: str, claim: str, k: int = 2, size: int = 850, skip: str = "") -> list[tuple[int, str]]:
    """The k passages that share the most distinctive words with the claim: (page, text).

    `skip`: the citation itself. Its party names appear on every page header and say nothing about the claim.
    One slot goes to the headnote and one to the closing pages. Passages that decide count a little more, passages that report an argument a little less."""
    ignore = set(words(skip))
    q = {_stem(w) for w in words(claim) if w not in _COMMON and w not in ignore and len(w) > 2 and not w.isdigit()}
    if not q:
        return []
    chunks: list[tuple[int, str]] = []
    for i, t in enumerate(pages_of(path), 1):
        t = re.sub(r"\s+", " ", t).strip()
        for a in range(0, max(1, len(t) - size // 3), size * 2 // 3):
            chunks.append((i, t[a: a + size]))
    sets = [{_stem(w) for w in words(c)} for _, c in chunks]
    df = Counter(w for s in sets for w in s & q)
    score = [sum(math.log(1 + len(chunks) / df[w]) for w in s & q)
             * (1.2 if _DECIDES.search(c) else 1) * (0.8 if _ARGUES.search(c) else 1) for s, (_, c) in zip(sets, chunks)]
    # The answer is usually in the headnote or the closing pages, so each gets the first pick of a slot.
    n = len(pages_of(path))
    front, close = min(8, n // 8 + 2), n - max(2, n // 10)
    ranked = sorted((i for i in range(len(chunks)) if score[i] > 0), key=lambda i: -score[i])
    first = [next((i for i in ranked if chunks[i][0] <= front), None),
             next((i for i in ranked if chunks[i][0] > close), None)]
    used: list[int] = []
    for i in [i for i in first if i is not None] + ranked:
        if len(used) == k:
            break
        if all(abs(i - u) > 1 for u in used):
            used.append(i)
    return [chunks[i] for i in sorted(used)]
