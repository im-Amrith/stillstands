"""Parse the "Case Law Cited" section of Digital Supreme Court Reports PDFs.

Written from the extracted text of the 2025 reports. What the text looks like:

    Case Law Cited
    Mohd. Ibrahim v. State of Bihar [2009] 13 SCR 1254 : (2009) 8
    SCC 751 – relied on.
    Vijayasarathy and Anr. v. Sudha Seetharam and Anr. [2019] 2
    SCR 185 : (2019) 16 SCC 739; Amit Kapoor v. ... (2012) 9 SCC 460 – referred to.
    List of Acts

* One or more groups. Each group is cases separated by ';' and ends in ' – <label>.'
  The dash is usually an en dash; labels are lower case ('relied on', 'partly overruled',
  'held not per incuriam', 'explained and relied on' ...).
* The section ends at the next heading ('List of Acts', 'List of Keywords',
  'Books and Periodicals Cited', ...).
* Sections run across pages. Running headers ('[2025] 11 S.C.R. 579', short title,
  'Supreme Court Reports') sit above y=88 pt; body text starts at y~90 pt, so headers are
  dropped by position in extract_text().
"""
from __future__ import annotations

import re
from dataclasses import dataclass

PAGE_BREAK = "\f"
HEADER_BOTTOM = 88.0  # pt; running-header blocks end above this, body starts below

_START = re.compile(r"^\s*Case Laws? Cited\s*$", re.M)
_END = re.compile(
    r"^\s*(List of [A-Z][a-z]+\b.*|(?:List of )?Books\s*(?:and|&)\s*Periodicals?\b.*|"
    r"Other References\b.*|Other Case Details\b.*|"
    r"Case Arising From|Appearances for Parties|Judgment / Order of the Supreme Court|"
    r"Headnotes\W*)\s*$",
    re.M,
)
# Sub-headings inside multi-opinion reports: 'In the judgement of Hrishikesh Roy, J.'
_SUBHEAD = re.compile(r"^\s*(?:In|As per) the (?:judge?ment|opinion) of\b[^\n]*$", re.M | re.I)
# ' – relied on.' / ' – Relied on.'  After an optional capital, the label is lower-case
# words only, so names like 'Ahmedabad - III' never end a group. At most 6 words.
_GROUP_END = re.compile(
    r"\s[–—-]\s*([A-Za-z][a-z]+(?:[ ,/&'()]+[a-z()]+){0,5}?)\s*\.(?=\s*$|\s+\S)"
)

LABEL_MAP = {
    "relied upon": "relied on",
    "referred": "referred to",
    "referred upon": "referred to",
    "overruled": "overruled",
}


@dataclass
class Link:
    cited_raw: str
    label: str        # normalised
    label_raw: str    # as printed
    page: int         # 1-based PDF page where this citation starts
    evidence_text: str  # the printed group this link came from


class NoSection(Exception):
    """The PDF text has no 'Case Law Cited' heading."""


class Unterminated(Exception):
    """Found the heading but could not find where the section ends."""


def extract_text(pdf_path: str, max_pages: int | None = 40) -> str:
    """Body text of the first pages, running headers removed, pages joined by '\\f'."""
    import pymupdf

    out = []
    with pymupdf.open(pdf_path) as doc:
        n = len(doc) if max_pages is None else min(max_pages, len(doc))
        for i in range(n):
            blocks = doc[i].get_text("blocks", sort=True)
            body = [b[4] for b in blocks if b[6] == 0 and b[1] >= HEADER_BOTTOM]
            out.append("".join(body))
    return PAGE_BREAK.join(out)


def _split_cases(group: str) -> list[str]:
    """Split on ';' that is not inside parentheses or brackets."""
    parts, depth, cur = [], 0, []
    for ch in group:
        if ch in "([":
            depth += 1
        elif ch in ")]" and depth:
            depth -= 1
        if ch == ";" and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    if depth:  # unbalanced bracket in a printed name: fall back to splitting on every ';'
        parts = group.split(";")
    return [p.strip(" ;,") for p in parts if p.strip(" ;,")]


def normalise_label(raw: str) -> str:
    raw = re.sub(r"\s+", " ", raw.strip().lower())
    return LABEL_MAP.get(raw, raw)


def parse_case_law(text: str) -> list[Link]:
    """Parse links from text produced by extract_text() (pages separated by '\\f')."""
    m = _START.search(text)
    if not m:
        raise NoSection()
    e = _END.search(text, m.end())
    if not e:
        raise Unterminated()
    raw = _SUBHEAD.sub("", text[m.end():e.start()])
    start_page = text.count(PAGE_BREAK, 0, m.end()) + 1

    # Flatten while remembering which page each flattened character came from.
    flat_chars: list[str] = []
    pages: list[int] = []
    page = start_page
    prev_space = True
    for ch in raw:
        if ch == PAGE_BREAK:
            page += 1
        if ch.isspace() or ch in "\x08\xa0\u2003\f":
            if not prev_space:
                flat_chars.append(" ")
                pages.append(page)
            prev_space = True
            continue
        flat_chars.append(ch)
        pages.append(page)
        prev_space = False
    flat = "".join(flat_chars)

    links: list[Link] = []
    pos = 0
    for g in _GROUP_END.finditer(flat):
        body = flat[pos:g.start()]
        evidence = flat[pos:g.end()].strip()
        label_raw = g.group(1).strip()
        offset = pos
        for case in _split_cases(body):
            i = flat.find(case, offset)
            pg = pages[i] if 0 <= i < len(pages) else start_page
            offset = max(offset, i + len(case)) if i >= 0 else offset
            links.append(Link(case, normalise_label(label_raw), label_raw, pg, evidence))
        pos = g.end()
    return links
