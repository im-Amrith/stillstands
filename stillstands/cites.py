"""Find report citations in a printed case reference and normalise them to lookup keys.

Formats seen in 'Case Law Cited' entries:
    [2009] 13 SCR 1254      [2005] Supp. 3 SCR 371      2009 INSC 506
    (2009) 8 SCC 751        (1995) Supp. 3 SCC 462      [1988] 1 SCC 530 (bracket typo)
    AIR 1976 SC 2           2022 SCC OnLine SC 1598     2022 SCC Online SC 1454
'SCC (Cri) 290' / 'SCC (L&S) ...' are companion reporters with their own page numbers: ignored.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_SCR = re.compile(r"\[(\d{4})\]\s*(Suppl?\.?\s*)?(\d+)\s*(Suppl?\.?\s*)?S\.?\s?C\.?\s?R\.?\s*(\d+)", re.I)
_SCC = re.compile(r"[(\[](\d{4})[)\]]\s*(Suppl?\.?\s*)?(\d+)\s*SCC\s+(\d+)\b", re.I)
_AIR = re.compile(r"\bAIR\s*\(?(\d{4})\)?\s*S\.?\s?C\.?\s+(\d+)\b", re.I)
_ONLINE = re.compile(r"\(?\b(\d{4})\)?\s*SCC\s*On\s?line\s*SC\s*(\d+)\b", re.I)
_INSC = re.compile(r"\b(\d{4})\s*INSC\s*(\d+)\b", re.I)


@dataclass(frozen=True)
class Key:
    kind: str   # SCR | SCC | AIR | SCC_ONLINE | INSC
    key: str    # normalised text used for lookups


def _supp(s: str | None) -> str:
    return "Supp. " if s else ""


def extract(raw: str) -> list[Key]:
    keys: list[Key] = []
    for y, s, v, s2, p in _SCR.findall(raw):
        # Same spelling as the metadata 'citation' column. '[1997] 4 Suppl. SCR 56' is Supp. too.
        keys.append(Key("SCR", f"[{y}] {'SUPP. ' if s or s2 else ''}{int(v)} S.C.R. {int(p)}"))
    for y, s, v, p in _SCC.findall(raw):
        keys.append(Key("SCC", f"({y}) {_supp(s)}{int(v)} SCC {int(p)}"))
    for y, p in _AIR.findall(raw):
        keys.append(Key("AIR", f"AIR {y} SC {int(p)}"))
    for y, p in _ONLINE.findall(raw):
        keys.append(Key("SCC_ONLINE", f"{y} SCC OnLine SC {int(p)}"))
    for y, n in _INSC.findall(raw):
        keys.append(Key("INSC", f"{y} INSC {int(n)}"))
    seen: set[Key] = set()
    return [k for k in keys if not (k in seen or seen.add(k))]


def key_of(raw: str, kind: str) -> str | None:
    for k in extract(raw):
        if k.kind == kind:
            return k.key
    return None
