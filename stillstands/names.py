"""Party-name normalisation shared by the index builder and the case matcher."""
from __future__ import annotations

import re
import unicodedata

# Tokens that carry no identifying signal in a party name.
_STOP = {
    "the", "and", "of", "ors", "anr", "others", "another", "etc", "ltd", "limited",
    "pvt", "private", "co", "company", "corp", "corporation", "inc", "m", "s", "ms",
    "dead", "by", "lrs", "lr", "thr", "through", "its", "a", "an", "&", "mr", "mrs",
    "smt", "shri", "sri", "dr", "u", "in", "re", "on", "for", "to",
}
# Common expansions so "U.P." and "Uttar Pradesh" compare equal-ish.
_ALIASES = {
    "up": "uttar pradesh", "mp": "madhya pradesh", "uoi": "union india",
    "govt": "government", "dist": "district", "commr": "commissioner",
    "addl": "additional", "asstt": "assistant", "asst": "assistant",
}

_VS = re.compile(r"\s+(?:v\.?|vs\.?|versus)\s+", re.I)


def split_parties(title: str) -> tuple[str, str]:
    """Split 'A versus B' / 'A v. B' into (A, B). Missing side -> ''."""
    parts = _VS.split(title or "", maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return (title or "").strip(), ""


def tokens(name: str) -> list[str]:
    """Lower-case, strip accents/punctuation, expand aliases, drop stop words.

    Dotted initials like "U.P." or "K.M." collapse to "up"/"km" before alias lookup.
    """
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    s = s.lower()
    s = re.sub(r"\(.*?\)", " ", s)                      # (dead), (d) by lrs, ...
    s = re.sub(r"[^a-z0-9]+", " ", s)
    # Merge runs of initials so 'K.K. Ahuja', 'K K Ahuja' and 'KK Ahuja' all give 'kk ahuja'.
    merged: list[str] = []
    run = ""
    for t in s.split():
        if len(t) == 1 and t.isalpha():
            run += t
            continue
        if run:
            merged.append(run)
            run = ""
        merged.append(t)
    if run:
        merged.append(run)
    out: list[str] = []
    for t in merged:
        t = _ALIASES.get(t, t)
        for u in t.split():
            if u not in _STOP and len(u) > 1:
                out.append(u)
    return out


def norm(name: str) -> str:
    return " ".join(tokens(name))
