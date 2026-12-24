"""Whose opinion is a passage from: the Court's (majority or unanimous), a dissent, or can't we tell?

Reports mark each judge's part: 'Per Ajay Rastogi, J. (dissenting)', 'Held [per B.R. Gavai, J. (for himself and for ...)]',
'In the judgment of Indu Malhotra, J.', and older reports print '[BHARUCHA, J.]' above each page of an opinion.
A judge is a dissenter only if the report says so. In a split bench with an opinion the report does not explain, the answer
is 'unclear', never a guess.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

COURT, DISSENT, UNCLEAR = "court", "dissent", "unclear"

_JUDGE = r"(?P<judge>[A-Z][^\n\[\](),;:]{2,60}?)"
# 'Per X, J.' / '[per X, CJI (for himself and Y, J.) (dissenting)]' / 'In the judgment of X, J.:'
_MARK = re.compile(
    r"(?:\b(?:per|PER|Per)\s+|\b(?:[Ii]n|IN|[Aa]s per)\s+(?:the|THE)\s+(?:[Jj]udge?ment|JUDGE?MENT|[Oo]pinion|OPINION)\s+(?:of|OF)\s+)"
    + _JUDGE + r"\s*,\s*(?:Hon'?ble\s+)?(?:C\.?\s?J\.?\s?I?\.?|JJ?\b\.?|Cul|CJl)(?=(?P<rest>[^\n]{0,60}(?:\n[^\n]{0,70}){0,3}))")
_GROUP = re.compile(r"\b[Pp]er\s+(?:the\s+)?(majority|minority|Majority|Minority|MAJORITY|MINORITY)\b")
_DISSENT = re.compile(r"^[\s.:;,)\]]*(?:[(\[][^()\[\]]{0,160}[)\]]?\s*){0,2}?[(\[]\s*(partly |partially )?dissent", re.I)
_CONCUR = re.compile(r"^[\s.:;,)\]]*(?:[(\[][^()\[\]]{0,160}[)\]]?\s*){0,2}?[(\[]\s*(?:partly |partially )?(?:concurring|supplementing|agreeing)", re.I)
_JOINED = re.compile(r"\bfor (?:himself|herself|themselves)\b(?P<who>[^)\]]{0,260})", re.I)
_HEAD = re.compile(r"\[\s*(?P<judge>[A-Z][A-Z .,'’]{3,60}?)\s*,?\s*(?:C\.?\s?J\.?\s?I?\.?|JJ?\.?)\s*\]")
_BODY_NAME = re.compile(r"^\s*(?P<judge>(?:Dr\.?\s+|DR\.?\s+|Mrs\.?\s+|Smt\.?\s+)?[A-Z][A-Za-z.’' ]{3,50}?),\s*(?:C\.?J\.?I?\.?|J\.?)\s*:?\s*$", re.M)


def surname(judge: str) -> str:
    ws = [w for w in re.findall(r"[a-z]+", judge.lower()) if len(w) > 2]
    return ws[-1] if ws else ""


@dataclass
class Bench:
    marks: list[tuple[int, int, str]] = field(default_factory=list)      # (page, offset, surname) of each headnote part
    dissent: set[str] = field(default_factory=set)
    partly: set[str] = field(default_factory=set)        # 'partly dissenting': which part is not ours to guess
    concur: set[str] = field(default_factory=set)
    joined: dict[str, int] = field(default_factory=dict)  # judges an opinion speaks for
    size: int = 0                                        # judges on the bench, 0 if unknown

    def judges(self) -> set[str]:
        return {j for _, _, j in self.marks if j not in ("majority", "minority")}

    def view(self, judge: str | None) -> tuple[str, str]:
        """(court | dissent | unclear, why)"""
        some = self.judges()
        if judge == "majority":
            return COURT, "the report marks it 'per majority'"
        if judge == "minority" or judge in self.dissent:
            return DISSENT, f"the report marks this opinion as dissenting ({judge})"
        if judge in self.partly:
            return UNCLEAR, f"the report calls this opinion partly dissenting ({judge})"
        if judge and self.size and self.joined.get(judge, 1) * 2 > self.size:
            return COURT, f"opinion for {self.joined.get(judge, 1)} of {self.size} judges ({judge})"
        if not self.dissent and not self.partly and "minority" not in {j for *_, j in self.marks}:
            if len(some) <= 1:
                return COURT, "one opinion, no dissent marked in the report"
            if self.concur and len(some - self.concur) <= 1:
                return COURT, "several opinions; every one after the main opinion is marked as concurring"
            return UNCLEAR, f"{len(some)} separate opinions ({', '.join(sorted(some))}); the report does not say who agreed with whom"
        if not judge:
            return UNCLEAR, "the bench was split and the report does not say whose opinion this is"
        if judge in self.concur or self.joined.get(judge, 1) > 1:
            return COURT, f"{'concurring' if judge in self.concur else 'joint'} opinion, not the dissent ({judge})"
        if len(some - self.dissent - self.partly) == 1:
            return COURT, f"the only opinion not marked as dissenting ({judge})"
        return UNCLEAR, f"the bench was split and the report does not say whether {judge} was in the majority"


def bench_of(pages: list[str], head_pages: int, size: int = 0) -> Bench:
    """Read the headnote part (the first `head_pages` pages) for who wrote what."""
    b = Bench(size=size or _bench_size(pages[:3]))
    for pno, text in enumerate(pages[:head_pages], start=1):
        for m in _GROUP.finditer(text):
            b.marks.append((pno, m.start(), m.group(1).lower()))
        for m in _MARK.finditer(text):
            j = surname(m.group("judge"))
            if not j:
                continue
            b.marks.append((pno, m.start(), j))
            rest = re.sub(r"\s+", " ", re.split(r"\n\s*[\[(]?(?:[Pp]er|PER|Held|In the)\b", m.group("rest"))[0])
            d = _DISSENT.search(rest)
            if d:
                (b.partly if d.group(1) else b.dissent).add(j)
            elif _CONCUR.search(rest):
                b.concur.add(j)
            w = _JOINED.search(rest)
            if w:
                n = 1 + _count(w.group("who"))
                b.joined[j] = max(b.joined.get(j, 1), n)
    b.partly -= b.dissent
    b.marks.sort()
    return b


def _count(names: str) -> int:
    """How many judges a printed list names. 'CJI', 'JJ.' and 'and for' are not names."""
    return sum(bool(re.search(r"(?!CJI?\b)[A-Za-z]{3,}", re.sub(r"\b(?:for|himself|herself|Hon.?ble|Justice)\b", "", x)))
               for x in re.split(r",|\band\b|\bAND\b", names))


def _bench_size(pages: list[str]) -> int:
    """'[K. M. JOSEPH, AJAY RASTOGI AND C. T. RAVIKUMAR, JJ.]' on the first page."""
    for t in pages:
        m = re.search(r"\[([^\[\]]{5,400}?),?\s*JJ\.?\s*\]", t)
        if m:
            return _count(m.group(1))
        if re.search(r"\[[^\[\]]{5,80}?,\s*J\.\s*\]", t):
            return 1
    return 0


def judge_at(b: Bench, pages: list[str], page: int, offset: int | None, head_pages: int) -> str | None:
    """Whose part a place in the report is in. In the judgment itself: the name printed above the page or the opinion."""
    if page <= head_pages:
        at = [j for p, o, j in b.marks if p < page or p == page and (offset is None or o < offset)]
        return at[-1] if at else None
    for p in range(page, max(head_pages, page - 3), -1):
        m = _HEAD.search("\n".join(pages[p - 1].splitlines()[:8]))
        if m:
            return surname(m.group("judge"))
    known = b.judges()
    for p in range(page, head_pages - 1, -1):
        text = pages[p - 1][: offset if p == page and offset is not None else None]
        names = [surname(m.group("judge")) for m in _BODY_NAME.finditer(text)]
        names = [n for n in names if n in known]
        if names:
            return names[-1]
    return None
