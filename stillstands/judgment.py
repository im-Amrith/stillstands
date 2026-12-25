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
                     r"\[[A-Z., ]+JJ?\.?,?\]|[A-Z][A-Z .,&()/'-]+\sv\.?\s[A-Z][A-Z .,&()/'-]+)\s*$")


def _running_head(line: str) -> bool:
    """'P.V. NARASIMHA RAO v. STATE (CBl/SPEl [BHARUCHA, J.]': mostly capitals, with a 'v.' or a judge's name."""
    letters = [c for c in line if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.7 \
        and bool(re.search(r"\sv\.?\s|J\.?\s*\]", line))


@lru_cache(maxsize=8)
def pages_of(path: str) -> tuple[str, ...]:
    """Page texts without running headers and margin letters."""
    import pymupdf

    with pymupdf.open(path) as d:
        out = clean_pages([page.get_text() for page in d])
    if sum(map(len, out)) < 500:
        raise NoText("the judgment PDF has no readable text")
    return out


def clean_pages(texts: list[str]) -> tuple[str, ...]:
    out = []
    for text in texts:
        lines = [l for l in text.splitlines() if len(l.strip()) > 1]      # blank lines and margin letters (A-H)
        def edge(i: int) -> bool:
            return i < 6 or i > len(lines) - 6
        keep = [l for i, l in enumerate(lines)
                if not (_HEADER.match(l) and edge(i) or edge(i) and _running_head(l))]
        out.append("\n".join(keep))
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
            if "".join(dq) == "".join(dj) or digits(" ".join(dq)) == digits(" ".join(dj)):
                continue                             # only the spacing or a misread digit differs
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


# --- whole sentences, and whose voice they are --------------------------------------------------
_ABBREV = (r"(?<!\bv)(?<!\bvs)(?<!\bNo)(?<!\bNos)(?<!\bOrs)(?<!\bAnr)(?<!\bDr)(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bSh)(?<!\bSmt)"
           r"(?<!\bs)(?<!\bss)(?<!\bArt)(?<!\bArts)(?<!\bpara)(?<!\bparas)(?<!\bp)(?<!\bpp)(?<!\bSec)(?<!\bcl)(?<!\bLtd)(?<!\bCo)"
           r"(?<!\bCorpn)(?<!\bCorp)(?<!\bGovt)(?<!\bCommr)(?<!\bCommnr)(?<!\bAssn)(?<!\bBros)(?<!\bDistt)(?<!\bDist)(?<!\bInc)(?<!\bEngg)"
           r"(?<!\bMfg)(?<!\bRly)(?<!\bAsstt)(?<!\bAddl)(?<!\bAdmn)(?<!\bBd)(?<!\bMcpl)(?<!\bMun)(?<!\bElec)(?<!\bUniv)(?<!\bDeptt)(?<!\bHon)"
           r"(?<!\bPvt)(?<!\bSt)(?<!\bviz)(?<!\bi\.e)(?<!\be\.g)(?<!\bAnd)(?<!\bed)(?<!\bVol)(?<!\bSupp)(?<!\bAIR)(?<!\b[A-Z])")
_SENT = re.compile(_ABBREV + r"(?:[.?!][”\"’)\]]*\s+(?=[A-Z“\"‘(\[]|\d{1,3}(?:\.\d{1,2})*\.?\s+[A-Z“(])|(?<=[a-z]{4})\.(?=[A-Z][a-z]+\s[a-z]))")
_NUMBER_ONLY = re.compile(r"^\(?(?:\d{1,3}(?:\.\d{1,2})*|[ivxlc]+|[a-z])[.)]*$", re.I)


@dataclass
class Sentence:
    page: int
    text: str


@dataclass
class Passage:
    page: int
    text: str                    # whole sentences
    sents: list[Sentence]
    role: str                    # answer | conclusion | reasoning | headnote | argument | other_case
    view: str | None = None      # split decisions: 'majority' | 'minority' per the headnote, else 'separate opinion'


def split_sentences(text: str) -> list[str]:
    cuts = [0] + [m.end() for m in _SENT.finditer(text)] + [len(text)]
    out: list[str] = []
    for a, b in zip(cuts, cuts[1:]):
        t = text[a:b].strip()
        if not t:
            continue
        if out and _NUMBER_ONLY.match(out[-1]):
            out[-1] += " " + t               # keep '9.' with the paragraph it numbers
        else:
            out.append(t)
    return out


def _dehyphenate(text: str) -> str:
    """Join words split across lines. 'ef-/fect' becomes 'effect'; 'two-/judge' keeps its hyphen."""
    seen = set(re.findall(r"[a-z]+", text.lower()))

    def fix(m: re.Match) -> str:
        a, b = m.group(1), m.group(2)
        if (a + b).lower() not in seen and a.lower() in seen and b.lower() in seen and len(a) > 2 and len(b) > 2:
            return f"{a}-{b}"
        return a + b
    return re.sub(r"\b([A-Za-z]+)[-\u00ad]\s*\n\s*([a-z]+)", fix, text)


@lru_cache(maxsize=8)
def sentences_of(path: str) -> tuple[Sentence, ...]:
    """The judgment as sentences. One that runs onto the next page belongs to the page it starts on."""
    return sentences_in(pages_of(path))


def sentences_in(pages: tuple[str, ...]) -> tuple[Sentence, ...]:
    mark = "\uE000"
    full = _dehyphenate("\n".join(f"{t.strip()}\n{mark}" for t in pages).replace(f"-\n{mark}\n", f"-{mark}\n"))
    full = re.sub(rf"([a-z]+)-{mark}\n\s*([a-z]+)", rf"\1\2 {mark}", full)      # a word split across pages
    full = re.sub(r"\s+", " ", full)
    out, page, pos = [], 1, 0
    clean = []
    starts = []                              # (offset in clean text, page)
    for part in full.split(mark):
        starts.append((pos, page))
        part = part.strip()
        clean.append(part)
        pos += len(part) + 1
        page += 1
    text = " ".join(clean)
    at = 0
    k = 0
    for s in split_sentences(text):
        a = text.find(s, at)
        at = a + len(s) if a >= 0 else at
        while k + 1 < len(starts) and starts[k + 1][0] <= max(a, 0):
            k += 1
        out.append(Sentence(min(starts[k][1], len(pages)), s))
    return tuple(out)


_VOICE = re.compile(r"\bper[\s,]+(?:the\s+)?(majority|minority)\b|\b(dissenting|minority) (?:opinion|judgment|view)\b", re.I)
_ARGUES = re.compile(r"\b(?:submi(?:t|ts|tted|ssion)|contend(?:s|ed)|contentions?|argue[sd]?|arguments?|urged|urging|learned (?:senior )?counsel|senior counsel|"
                     r"learned (?:solicitor|additional|attorney|advocate)|question raised|relied upon by the)\b", re.I)
# The part where the Court answers: 'we answer the reference as under', 'we arrive at the following conclusion'.
_ANSWER = re.compile(r"\bwe (?:answer|sum up|summari[sz]e|conclude)\b|\bfollowing c[ou]nclusions?\b|\bour conclusions (?:are|may be)\b|"
                     r"\banswer the reference\b|\breference is answered\b", re.I)
ANSWER_RUN = 14                              # sentences after such a line that belong to the answer
# 'In Danamma (supra), this Court held ...', 'In Prakash v. Phulavati, it was observed ...', 'the High Court held'
_OTHER = re.compile(r"(?:\b[A-Z][\w.&' -]{2,90}(?:\(supra\)|\(Supra\)|\sv\.?s?\.?\s[A-Z])[^.;]{0,220}|\bHigh Court\s+(?:has\s+|had\s+)?)"
                    r"\b(?:held|observed|opined|ruled|laid down|took the view|considered|dealt|noted|stated)\b")
_DECIDES = re.compile(r"\b(?:we hold|we conclude|we answer|we are of the (?:view|opinion)|in our (?:view|opinion)|we find|"
                      r"we disagree|we overrule|resultantly|our conclusions?)\b", re.I)
_QUOTED = re.compile(r"“[^”]*(?:”|$)")          # 'we hold' inside a quotation is another court speaking
_BODY = re.compile(r"\b(?:J\s?U\s?D\s?G\s?M\s?E\s?N\s?T\b|(?:Judgment|Judgments|Order) of the Court (?:was|were) delivered)|"
                   r"\bAPPELLATE JURISDICTION\b|\bORIGINAL JURISDICTION\b")

_COMMON = set("the a an of to in and or for is are was be been by on that this it as with from not at which such any "
              "court case held v state union india supreme judgment shall may has have had he she they his her its only "
              "where who when".split())


def _stem(w: str) -> str:
    """Crude: 'bribe', 'bribed', 'bribery' and 'immune', 'immunity' should meet."""
    return w[:5]


@lru_cache(maxsize=8)
def _body_start(path: str) -> int:
    """First page after the reporter's headnote (1 if we cannot tell)."""
    pages = pages_of(path)
    for i, t in enumerate(pages[: max(3, len(pages) // 3)], 1):
        if _BODY.search(t):
            return i
    return 1


def passages_for(path: str, claim: str, k: int = 2, size: int = 800, skip: str = "") -> list[Passage]:
    """The k passages that best match the claim, as whole sentences.

    The Court's own reasoning and conclusions come first: the best passage of the closing pages gets a slot, and
    passages that report arguments, retell another case, or come from the headnote count for much less.
    `skip`: the citation itself. Its party names say nothing about the claim."""
    ignore = set(words(skip))
    q = {_stem(w) for w in words(claim) if w not in _COMMON and w not in ignore and len(w) > 2 and not w.isdigit()}
    sents = sentences_of(path)
    if not q or not sents:
        return []
    n, body = len(pages_of(path)), _body_start(path)
    close = n - max(2, n // 10)
    chunks: list[tuple[int, int]] = []       # sentence index ranges
    a = 0
    while a < len(sents):
        b, length = a, 0
        while b < len(sents) and (b == a or length + len(sents[b].text) <= size):
            length += len(sents[b].text) + 1
            b += 1
        chunks.append((a, b))
        if b >= len(sents):
            break
        a = max(a + 1, a + (b - a + 1) // 2)

    view, views = None, []                   # the headnote's 'Per Majority' / 'Per Minority' markers
    for s in sents:
        m = _VOICE.search(s.text) if s.page <= body else None
        if m:
            view = "majority" if (m.group(1) or "").lower() == "majority" else "minority"
        views.append(view if s.page <= body else None)

    # Judges disagreed: the last conclusion in the PDF may be the minority's, so the closing pages get no preference
    # and the headnote's 'majority' part is the safest guide.
    split = "majority" in views and "minority" in views
    answer: set[int] = set()
    for i, s in enumerate(sents):
        if not split and s.page > max(body, n * 0.8) and _ANSWER.search(s.text) and not _ARGUES.search(s.text):
            answer.update(range(i, i + ANSWER_RUN))

    def role(a: int, b: int) -> str:
        text = " ".join(s.text for s in sents[a:b])
        if sum(i in answer for i in range(a, b)) * 2 > b - a:
            return "answer"
        if _ARGUES.search(text) and not _DECIDES.search(_QUOTED.sub(" ", text)):
            return "argument"
        if any(_OTHER.search(s.text) for s in sents[a:b]) and not _DECIDES.search(_QUOTED.sub(" ", text)):
            return "other_case"
        if sents[a].page < body:
            return "headnote"
        return "conclusion" if sents[a].page > close and not split or _DECIDES.search(_QUOTED.sub(" ", text)) else "reasoning"

    weight = {"answer": 2.2, "conclusion": 1.5, "reasoning": 1.0, "headnote": 0.7, "argument": 0.3, "other_case": 0.3}
    if split:
        weight["conclusion"] = 1.0           # 'in our opinion' may be a dissenter speaking
    sets = [{_stem(w) for s in sents[a:b] for w in words(s.text)} for a, b in chunks]
    df = Counter(w for s in sets for w in s & q)
    roles = [role(a, b) for a, b in chunks]
    score = [sum(math.log(1 + len(chunks) / df[w]) for w in st & q) * weight[r] * {"minority": 0.3, "majority": 2.2}.get(views[a], 1)
             for st, r, (a, _) in zip(sets, roles, chunks)]
    ranked = sorted((i for i in range(len(chunks)) if score[i] > 0), key=lambda i: -score[i])
    first = next((i for i in ranked if roles[i] == "answer" or split and views[chunks[i][0]] == "majority" and roles[i] == "headnote"),
                 next((i for i in ranked if sents[chunks[i][0]].page > close and roles[i] == "conclusion"), None))
    lead = [first] if first is not None else []
    if split:                                # the headnote's account of the majority takes the first two slots
        lead += [i for i in ranked if views[chunks[i][0]] == "majority" and roles[i] == "headnote"][1:]
        lead = [i for n, i in enumerate(lead) if all(chunks[i][0] >= chunks[u][1] or chunks[i][1] <= chunks[u][0] for u in lead[:n])][:2]
    used: list[int] = []
    for i in lead + ranked:
        if len(used) == k:
            break
        if all(chunks[i][1] <= chunks[u][0] or chunks[i][0] >= chunks[u][1] for u in used):
            used.append(i)
    out = []
    for i in used:
        a, b = chunks[i]
        part = list(sents[a:b])
        text = " ".join(s.text for s in part)
        if len(text) > size * 1.6:           # one very long sentence
            text = text[: int(size * 1.6)].rsplit(" ", 1)[0] + " …"
        out.append(Passage(part[0].page, text, part, roles[i], views[a] or ("separate opinion" if split else None)))
    return out


def flat(ws: list[str]) -> str:
    """Words as one string, without the margin letters (A-H) of older reports."""
    return " " + digits(" ".join(w for w in ws if w not in "abcdefgh")) + " "


def digits(s: str) -> str:
    """Scans read 1 as I or l, and 0 as O: 'Article I 05', 'l989', '3O2'. Only next to real digits: 'Schedule I' stays."""
    s = re.sub(r"\b[il] (?=0\d+\b)", "1", s)              # no number starts with a zero, so the I before it is its first digit
    return re.sub(r"\b(?=[ilo]*\d)[\dilo]{2,}\b|\b\d[\dilo]+\b", lambda m: m.group().translate(_DIGIT), s)


_DIGIT = str.maketrans("ilo", "110")


def own_words(p: Passage, supporting: list[str]) -> tuple[int, str] | None:
    """(page, whole sentences) around the words an answer relies on, or None if they are not the Court's own voice.

    `supporting` are normalised words. They are in another voice if their sentence, or an earlier one in the
    passage, introduces another case or an argument ('In Danamma (supra), this Court held ... The daughters were given')."""
    need = flat(supporting)
    for width in range(1, 5):                # the fewest sentences that hold the words
        for a in range(len(p.sents) - width + 1):
            b = a + width
            if need in flat(words(" ".join(s.text for s in p.sents[a:b]))):
                if p.view == "minority" or p.role != "answer" and any(_OTHER.search(s.text) or _ARGUES.search(s.text) for s in p.sents[:b]) \
                        and not any(_DECIDES.search(_QUOTED.sub(" ", s.text)) for s in p.sents[a:b]):
                    return None
                lo = a - 1 if a and len(p.sents[a - 1].text) < 260 else a
                return p.sents[a].page, " ".join(s.text for s in p.sents[lo:b])
    return None
