"""Short name fragments of a cited case, to find it in running text."""
from __future__ import annotations

import re

from .names import split_parties, tokens

# Party tokens too common to identify a case by themselves.
_GENERIC = {"state", "union", "india", "government", "commissioner", "collector", "municipal",
            "corporation", "board", "authority", "council", "director", "secretary", "officer",
            "pradesh", "uttar", "madhya", "andhra", "kerala", "bihar", "punjab", "haryana",
            "gujarat", "maharashtra", "karnataka", "tamil", "nadu", "rajasthan", "bengal", "west",
            "delhi", "goa", "assam", "orissa", "odisha", "bank", "central", "investigation",
            "bureau", "cbi", "income", "tax", "excise", "customs", "chemicals", "others", "ors"}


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
