"""Look for explicit overruling words in a judgment's own text, near a cited case's name.

Evidence type 'judgment_text'. It is what lets us say "X overruled Y" rather than only
"noted as overruled in X": CLAUDE.md allows naming X as the overruling case only if X's own
text says so. A person still reads the sentence: we keep the window verbatim.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .names import split_parties, tokens

_OVERRULE = re.compile(r"\boverrul(?:e|ed|es|ing)\b", re.I)
# Negation that governs the overrule word itself: 'need not be overruled', 'not overruled',
# 'cannot be overruled'. ('not concurred with and overruled' is not negated.)
_NEGATED = re.compile(r"\b(?:not|no need to|cannot|never)\s+(?:\w+\s+)?(?:be\s+|been\s+)?$", re.I)
# A holding, not an argument or a mention: 'is overruled', 'stands overruled', 'and overruled',
# 'we disagree with and overrule', 'overrule the judgment'.
_HOLDING = re.compile(
    r"(?:\b(?:is|are|stands?|hereby|accordingly|thus|therefore|and)\s+(?:\w+\s+)?$)|"
    r"(?:\bwe\s+(?:[a-z]+\s+){0,5}$)", re.I)   # 'We disagree with and overrule', no commas between
_HOLDING_AFTER = re.compile(r"^\w*\s+(?:the\s+)?(?:judgment|decision|view|holding)\b", re.I)
_SENT = re.compile(r"(?<=[.;?!])\s+(?=[A-Z(“\"‘])")
# Party tokens too common to identify a case by themselves.
_GENERIC = {"state", "union", "india", "government", "commissioner", "collector", "municipal",
            "corporation", "board", "authority", "council", "director", "secretary", "officer",
            "pradesh", "uttar", "madhya", "andhra", "kerala", "bihar", "punjab", "haryana",
            "gujarat", "maharashtra", "karnataka", "tamil", "nadu", "rajasthan", "bengal", "west",
            "delhi", "goa", "assam", "orissa", "odisha", "bank", "central", "investigation",
            "bureau", "cbi", "income", "tax", "excise", "customs", "chemicals", "others", "ors"}


@dataclass
class Hit:
    page: int
    text: str        # the passage, verbatim apart from whitespace
    negated: bool    # 'need not be overruled', 'not overruled' ...
    holding: bool    # reads as the court's own holding ('is overruled', 'we ... overrule')
    names: list[str]  # the fragments found near it


def short_names(cited_raw: str, case_name: str) -> list[str]:
    """Distinctive name fragments to look for, e.g. ['asian resurfacing'], ['chinnaiah']."""
    pet, res = split_parties(case_name)
    out = []
    for side in (pet, res):
        toks = [t for t in tokens(side) if t not in _GENERIC and len(t) > 2 and not t.isdigit()]
        if toks:
            out.append(" ".join(toks[:2]))
            out.append(toks[0]) if len(toks[0]) >= 6 else None
    return list(dict.fromkeys(out))


def _name_re(fragment: str) -> re.Pattern:
    parts = [re.escape(p) for p in fragment.split()]
    return re.compile(r"\b" + r"[\W_]*(?:\w\.?\s*){0,2}".join(parts) + r"\b", re.I)


def scan(pdf_path: str, fragments: list[str], before: int = 300, after: int = 150,
         holding_before: int = 1500) -> list[Hit]:
    """Every 'overrule' word with one of the name fragments near it: within `before` chars
    before / `after` chars after, or within `holding_before` chars before for a holding.
    Labels in the Case Law Cited list ('– overruled.') are skipped: those are already
    'case_law_cited' evidence."""
    import pymupdf

    with pymupdf.open(pdf_path) as doc:
        pages = [p.get_text() for p in doc]
    return scan_pages(pages, fragments, before, after, holding_before)


def scan_pages(pages: list[str], fragments: list[str], before: int = 300, after: int = 150,
               holding_before: int = 1500) -> list[Hit]:
    """scan() on already-extracted page texts (page 1 first)."""
    pats = {f: _name_re(f) for f in fragments}
    hits: list[Hit] = []
    for pno, page in enumerate(pages, start=1):
        text = re.sub(r"\s+", " ", page)
        for m in _OVERRULE.finditer(text):
            pre = text[max(0, m.start() - 120): m.start()]
            if re.search(r"[–—-]\s*(?:partly |held |partially )?$", pre[-15:]):
                continue
            holding = bool(_HOLDING.search(pre) or _HOLDING_AFTER.match(text[m.end(): m.end() + 30]))
            negated = bool(_NEGATED.search(pre))
            lo = max(0, m.start() - (holding_before if holding else before))
            hi = min(len(text), m.end() + after)
            found = [f for f, p in pats.items() if p.search(text, lo, hi)]
            if not found:
                continue
            # Show from the sentence holding the nearest name mention to the end of this sentence.
            starts = [mm.start() for f, p in pats.items() if f in found for mm in p.finditer(text, lo, hi)]
            before_word = [x for x in starts if x <= m.start()]
            first = max(before_word) if before_word else min(starts)   # nearest mention before the word
            a = text.rfind(". ", 0, first)
            a = a + 2 if a >= lo - 200 and a >= 0 else first
            b = text.find(". ", m.end())
            shown = text[a: (b + 1) if 0 <= b < m.end() + 400 else hi].strip()
            if len(shown) > 1200:
                shown = shown[:400] + " … " + shown[-700:]
            hits.append(Hit(pno, shown, negated, holding and not negated, found))
    seen: set[str] = set()
    return [h for h in hits if not (h.text in seen or seen.add(h.text))]
