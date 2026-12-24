"""Compare one party name in a draft with one party name in our index.

General rules only, no exceptions for single cases:
- Governments are compared as governments: 'State of U.P.', 'Govt. of Uttar Pradesh' and 'State of Uttar Pradesh thr. Secretary'
  are the same party; 'State of Gujarat' and 'State of Rajasthan' are not.
- Official tails ('through its Secretary ...', 'rep. by ...') may be missing on either side.
- Initials may be missing, but different initials are not ignored.
- 'CBI' and 'Central Bureau of Investigation' agree because one is the other's initials.
- Rare words count for more than common ones, so sharing 'Bank' or 'Kumar' is not enough.
"""
from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from .names import tokens

AGREE, UNSURE, DIFFERS = "AGREE", "UNSURE", "DIFFERS"
N_CASES = 40_000            # about the size of the index: a word in one case weighs log(40,000 / 2)
RARE = 60                   # a word in at most this many cases can identify a party when no report citation resolves

_TAIL = re.compile(r"[\s,(]+(?:thr\b\.?|through\b|rep\b\.?\s*by\b|represented by\b|by its\b|by l\.?\s?rs?\b|by legal\b|now known\b|formerly\b).*$",
                   re.I | re.S)
_STATES = {
    "andhra pradesh": "ap", "arunachal pradesh": "", "assam": "", "bihar": "", "chhattisgarh": "", "chattisgarh": "chhattisgarh",
    "delhi": "", "goa": "", "gujarat": "", "haryana": "", "himachal pradesh": "hp", "himachal": "himachal pradesh",
    "jammu kashmir": "jk", "jammu": "jammu kashmir", "jharkhand": "", "karnataka": "", "kerala": "", "madhya pradesh": "mp",
    "maharashtra": "", "manipur": "", "meghalaya": "", "mizoram": "", "nagaland": "", "odisha": "", "orissa": "odisha",
    "punjab": "", "rajasthan": "", "sikkim": "", "tamil nadu": "tn", "tamilnadu": "tamil nadu", "telangana": "", "tripura": "",
    "uttar pradesh": "up", "uttarakhand": "", "uttaranchal": "uttarakhand", "west bengal": "wb", "nct delhi": "delhi",
    "nct": "delhi", "national capital territory delhi": "delhi", "mysore": "karnataka", "madras": "tamil nadu", "bombay": "maharashtra",
}
_STATE_OF: dict[str, str] = {}
for _k, _v in _STATES.items():
    full = _v if _v in _STATES else _k
    _STATE_OF[_k] = full
    if _v and _v not in _STATES:
        _STATE_OF[_v] = full
# Words that describe an office or a kind of body. Sharing only these identifies nobody.
GENERIC = set("state union india indian government commissioner collector municipal municipality corporation board authority council "
              "director secretary officer bank central national general manager managing department ministry district deputy "
              "assistant additional chief registrar chairman income tax excise customs service services insurance development "
              "association society trust university college school industries industrial enterprises international electricity "
              "power steel road transport high court court land acquisition housing committee management workers employees "
              "union new united bureau investigation superintendent police inspector revenue sales commercial public "
              "commission administration administrator principal industry engineering construction trading".split())
GENERIC |= {w for k in _STATE_OF for w in k.split()}
GENERIC = {w.replace("l", "i") for w in GENERIC}                 # compared after _fold
_LINK = {"through", "thr", "represented", "rep", "its"}
_SMALL = {"of", "the", "and", "for", "in", "on", "to", "a", "an", "at"}


@dataclass(frozen=True)
class Side:
    toks: tuple[str, ...]        # without official tails and brackets
    full: tuple[str, ...]        # everything printed
    gov: str | None              # 'india', a State, '?' for a bare 'State', None if not a government
    initials: str                # of the main words: 'cbi', 'sebi'
    words: frozenset[str]        # all words, for a quick first look
    firsts: frozenset[str]       # first letters of the longer words


def _fold(t: str) -> str:
    """Scanned text mixes up l, 1 and i, and 0 and o: 'union lndia'."""
    return t if t.isdigit() else t.replace("l", "i").replace("1", "i").replace("0", "o")


def _gov(t: list[str]) -> str | None:
    if not t:
        return None
    t = [{"lndia": "india"}.get(x, x) for x in t]
    if t[0] == "union" and (len(t) == 1 or t[1] == "india") or t[:2] == ["government", "india"]:
        return "india"
    if t[0] not in ("state", "government"):
        return None
    if len(t) == 1:
        return "?"
    for n in (4, 3, 2, 1):
        name = _STATE_OF.get(" ".join(t[1:1 + n]))
        if name:
            return name
    return None


@lru_cache(maxsize=20_000)
def side(name: str) -> Side:
    head = _TAIL.sub("", name) if len(_TAIL.sub("", name).strip()) > 2 else name
    toks = tokens(head)
    full = tokens(re.sub(r"[()/]", " ", name))
    ws = [w for w in re.findall(r"[a-z]+", re.sub(r"\(.*?\)", " ", head.lower())) if w not in _SMALL]
    gov = _gov(toks)
    if gov == "?":                                # 'State (NCT of Delhi)'
        gov = _gov(tokens(re.sub(r"[()/]", " ", head))) or "?"
    toks, full = [_fold(t) for t in toks], [_fold(t) for t in full]
    return Side(tuple(toks), tuple(full), gov, _fold("".join(w[0] for w in ws)) if len(ws) > 2 else "",
                frozenset(toks + full), frozenset(t[0] for t in toks + full if len(t) >= 6))


@lru_cache(maxsize=50_000)
def _similar(a: str, b: str) -> bool:
    """Spelling variants of longer words: 'chinnaiah' / 'chinniah'. 'ramesh' / 'rakesh' stay apart."""
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.87


def _overlap(q: tuple[str, ...], c: tuple[str, ...], w: Callable[[str], float]) -> tuple[float, float, list[str], float, float]:
    """(share of the longer name, share of the shorter name, shared words, weight of q, weight of c). Words are folded."""
    qs, cs = dict.fromkeys(q), dict.fromkeys(c)
    shared = [t for t in qs if t in cs]
    left = [t for t in cs if t not in qs and len(t) >= 6]
    if left:
        for t in qs:
            if t not in cs and len(t) >= 6:
                hit = next((x for x in left if x[0] == t[0] and abs(len(x) - len(t)) < 3 and _similar(t, x)), None)
                if hit:
                    left.remove(hit)
                    shared.append(hit)
    if not shared:
        # 'tamilnadu' / 'tamil nadu': the same letters with other spaces
        return (1.0, 1.0, list(c), 1.0, 1.0) if q and "".join(q) == "".join(c) else (0.0, 0.0, [], 0.0, 0.0)
    s, wq, wc = sum(map(w, shared)), sum(map(w, qs)), sum(map(w, cs))
    return min(s / max(wq, wc), 1.0), min(s / min(wq, wc), 1.0), shared, wq, wc


def compare(draft: Side, case: Side, df: Callable[[str], int], by_name: bool = False) -> str:
    """AGREE, UNSURE or DIFFERS. `by_name`: no report citation resolved, so a partial name must hold a rare word."""
    if draft.gov and case.gov:
        if draft.gov == case.gov:
            return AGREE
        if draft.gov == "?":
            # A bare 'State' can be any State, unless the rest of what is printed names a place the case does not.
            other = [t for t in draft.full if len(t) > 3 and t not in GENERIC and t not in _LINK and t not in case.words]
            return UNSURE if other or case.gov == "india" else AGREE
        if case.gov != "?":
            return DIFFERS
        # The index only says 'State': with a citation that is fine, unless it also prints a place the draft does not.
        return UNSURE if by_name or [t for t in case.full if len(t) > 3 and t not in GENERIC and t not in _LINK
                                     and t not in draft.words] else AGREE

    def w(t: str) -> float:
        return 2.0 if len(t) <= 3 and t not in GENERIC else min(8.0, max(1.0, math.log(N_CASES / (df(t) + 1))))

    if draft.words.isdisjoint(case.words) and not (draft.initials or case.initials) and draft.firsts.isdisjoint(case.firsts):
        return DIFFERS
    for a, b in ((draft, case), (case, draft)):
        if any(len(t) >= 3 and (t == b.initials or len(b.initials) > 3 and b.initials[:-1] == t) for t in a.full):
            return AGREE
    best = DIFFERS
    for q in {draft.toks, draft.full}:
        for c in {case.toks, case.full}:
            sym, part, shared, wq, wc = _overlap(q, c, w)
            if bool(draft.gov) != bool(case.gov) and sym < 0.9:
                part = min(part, 0.5)                 # 'State of Punjab' is not 'Punjab State Electricity Board'
            own = [t for t in shared if t not in GENERIC and len(t) > 2]
            anchor = any(df(t) <= RARE for t in own) if by_name else bool(own)
            # By name alone the draft may leave words out ('Keshavdas Bharati'), but not add a surname the index lacks.
            if by_name and wq > wc:
                anchor = False
            # ... and with a citation, most of what the draft says must still be in the index.
            if sym < 0.5 and wq > wc:
                anchor = False
            if sym >= 0.75 or part >= 0.8 and anchor:
                return AGREE
            if part >= 0.34:
                best = UNSURE
    return best


def compare_pair(q: tuple[Side, Side], c: tuple[Side, Side], df: Callable[[str], int], by_name: bool = False) -> tuple[str, str]:
    """Both sides, in the better order: cross-appeals print the parties swapped."""
    rank = {AGREE: 2, UNSURE: 1, DIFFERS: 0}
    straight = compare(q[0], c[0], df, by_name), compare(q[1], c[1], df, by_name)
    if straight == (AGREE, AGREE):
        return straight
    swapped = compare(q[0], c[1], df, by_name), compare(q[1], c[0], df, by_name)
    return max(straight, swapped, key=lambda t: (min(rank[x] for x in t), sum(rank[x] for x in t)))


_df: dict[str, Callable[[str], int]] = {}


def word_counts(con: sqlite3.Connection) -> Callable[[str], int]:
    """How many cases in the index use a word (folded, see _fold). One pass over the names, about 0.2 seconds, then kept."""
    where = con.execute("PRAGMA database_list").fetchone()[2]
    if where and where in _df:
        return _df[where]
    n: Counter = Counter()
    for p, r in con.execute("SELECT pet_norm, res_norm FROM cases"):
        n.update({_fold(t) for t in f"{p} {r}".split()})
    get = dict(n).get

    def df(t: str) -> int:
        return get(t, 0)
    if where:
        _df[where] = df
    return df
