"""Party-name normalisation shared by the index builder and the case matcher."""
from __future__ import annotations

import re
import unicodedata

# Tokens that carry no identifying signal in a party name.
_STOP = {
    "the", "and", "of", "ors", "anr", "others", "another", "etc", "ltd", "limited",
    "pvt", "private", "co", "company", "corp", "corpn", "corporation", "inc", "m", "s", "ms",
    "dead", "by", "lrs", "lr", "thr", "through", "its", "a", "an", "&", "mr", "mrs",
    "smt", "shri", "sri", "dr", "u", "in", "re", "on", "for", "to",
}
# Common expansions so "U.P." and "Uttar Pradesh" compare equal-ish.
_ALIASES = {
    "up": "uttar pradesh", "mp": "madhya pradesh", "uoi": "union india",
    "govt": "government", "dist": "district", "commr": "commissioner",
    "addl": "additional", "asstt": "assistant", "asst": "assistant", "distt": "district", "assn": "association",
    "assocn": "association", "comm": "commissioner", "commnr": "commissioner", "dy": "deputy", "secy": "secretary",
    "supdt": "superintendent", "natl": "national", "intl": "international", "engg": "engineering", "mfg": "manufacturing",
    "elec": "electricity", "bros": "brothers", "univ": "university", "dept": "department", "deptt": "department",
}

def split_parties(title: str) -> tuple[str, str]:
    """Split 'A versus B' / 'A v. B' into (A, B). Missing side -> ''."""
    title = title or ""
    m = versus(title)
    return (title[: m.start()].strip(), title[m.end():].strip()) if m else (title.strip(), "")


def versus(text: str) -> re.Match | None:
    """The 'v.' between the parties. In 'P. V. Rao v. State' and 'Kumar V. Reddy v. State' the capital V. is an initial."""
    found = [m for m in re.finditer(r"\s+(?:v\.?|vs\.?|versus)(?=\s)\s*", text, re.I)]
    good = [m for m in found if m.group().strip() not in ("V", "V.")
            or re.search(r"[A-Za-z]{2}", text[: m.start()]) and not re.search(r"(?:^|\s)[A-Z]\.?$", text[: m.start()])]
    best = [m for m in good if m.group().strip() not in ("V", "V.")] if not text.isupper() or len(good) > 1 else good
    return (best or good or found or [None])[0]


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
