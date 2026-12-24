"""The DPDP duties we check, and a small retriever over a draft's paragraphs.

The retriever follows the shape of rag/retriever.py in Compliance Claw (one lazy store, search(query, k)), with SQLite
FTS5 in memory in place of a vector database. See REUSED.md.
"""
from __future__ import annotations

import re
import sqlite3
from functools import lru_cache
from typing import Literal

import yaml
from pydantic import BaseModel

from . import config

SOURCES = {
    "act": ("Digital Personal Data Protection Act, 2023",
            "https://indiacode.gov.in/server/api/core/bitstreams/52f9ecbb-b927-4ba6-ae6f-ca2fac50d4df/content"),
    "rules": ("Digital Personal Data Protection Rules, 2025",
              "https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf"),
}
STARTS = {"2025-11": "In force since November 2025", "2026-11": "In force since November 2026",
          "2027-05": "Not yet in force, prepare now (starts about May 2027)"}


class Rule(BaseModel):
    id: str
    topic: str
    section: str
    source: Literal["act", "rules"]
    page: int
    extract: str
    check: str
    gap: str
    kind: Literal["must_say", "duty"]
    starts: str
    words: list[str]

    @property
    def name(self) -> str:
        return f"{self.section}, {SOURCES[self.source][0]}, PDF p. {self.page}"

    @property
    def url(self) -> str:
        return f"{SOURCES[self.source][1]}#page={self.page}"

    def mentioned(self, text: str) -> bool:
        return bool(re.search("|".join(rf"\b(?:{w})" for w in self.words), text, re.I))


@lru_cache(maxsize=1)
def all_rules() -> tuple[Rule, ...]:
    data = yaml.safe_load((config.ROOT / "data" / "dpdp_rules.yaml").read_text(encoding="utf-8"))
    return tuple(Rule(**r) for r in data)


def paragraphs(draft: str) -> list[str]:
    """Paragraphs, with a short heading joined to the text under it. Every one is an exact piece of the draft."""
    out, start = [], None
    for m in re.finditer(r"\S[^\n]*(?:\n(?!\s*\n)[^\n]+)*", draft):
        a = start if start is not None else m.start()
        if m.end() - a < 60:
            start = a
            continue
        out.append(draft[a:m.end()])
        start = None
    if start is not None:
        out.append(draft[start:].rstrip())
    return out


class Store:
    """BM25 search over the paragraphs of one draft. Lives in memory only."""

    def __init__(self, draft: str):
        self.items = paragraphs(draft)
        self.con = sqlite3.connect(":memory:")
        self.con.execute("CREATE VIRTUAL TABLE p USING fts5(body, tokenize='porter unicode61')")
        self.con.executemany("INSERT INTO p(rowid, body) VALUES (?,?)", enumerate(self.items))

    def search(self, query: str, k: int = 3) -> list[int]:
        """Numbers of the k best paragraphs."""
        ws = {w for w in re.findall(r"[a-z]{4,}", query.lower()) if w not in _STOP}
        if not ws:
            return []
        q = " OR ".join(f'"{w}"' for w in sorted(ws))
        return [r[0] for r in self.con.execute("SELECT rowid FROM p WHERE p MATCH ? ORDER BY rank LIMIT ?", (q, k))]


_STOP = set("does policy that this with from they them than such shall which what when have been data personal principal "
            "fiduciary instead given gave their people answer".split())


def query_for(r: Rule) -> str:
    return f"{r.check} {r.extract} " + " ".join(re.sub(r"[^a-z ]", " ", w) for w in r.words)
