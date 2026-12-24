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

from .labels import LABEL_STEMS, canonical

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
# The en/em dash may have no space before it ('(1990) 4 SCC 557– relied on.'); a plain
# hyphen needs one. A label may carry a qualifier: '– held not good law (insofar as ...).'
_GROUP_END = re.compile(
    r"(?:\s[–—-]|\s?[–—])\s*([A-Za-z][a-z]+(?:[ ,/&']+[a-z]+){0,5}?)\s*(\([^()]{0,300}\))?\s*\.(?=\s*$|\s+\S)"
)

# Older reports (2018-19) may end a list without the full stop: '– relied on' then the next block.
_GROUP_END_OLD = re.compile(
    r"(?:\s[–—-]|\s?[–—])\s*([A-Za-z][a-z]+(?:[ ,/&']+[a-z]+){0,5}?)\s*(\([^()]{0,300}\))?\s*(?:\.(?=\s*$|\s+\S)|$)"
)
_PARTY_YEAR = re.compile(r"\s(?:v\.?|vs\.?|versus)\s.*\b(?:18|19|20)\d{2}\b", re.I)

UNLABELLED = "unlabelled"
_CITE_LIKE = re.compile(r"[\[(]\d{4}[\])]|\b\d{4}\s+(?:INSC|SCC)\b|\bAIR\s*\d{4}")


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
    return canonical(raw)


def _flatten(raw: str, start_page: int) -> tuple[str, list[int]]:
    """Collapse whitespace, remembering which page each output character came from."""
    flat_chars: list[str] = []
    pages: list[int] = []
    page = start_page
    prev_space = True
    for ch in raw:
        if ch == PAGE_BREAK:
            page += 1
        if ch.isspace() or ch in "\x08\xa0\u2003\f\x1e":
            if not prev_space:
                flat_chars.append(" ")
                pages.append(page)
            prev_space = True
            continue
        flat_chars.append(ch)
        pages.append(page)
        prev_space = False
    return "".join(flat_chars), pages


def _groups(flat: str, pages: list[int], start_page: int, known_only: bool = False,
            keep_tail: bool = True, pattern: re.Pattern = _GROUP_END) -> list[Link]:
    links: list[Link] = []
    pos = 0

    def emit(body: str, label: str, label_raw: str, evidence: str, from_pos: int) -> None:
        offset = from_pos
        for case in _split_cases(body):
            i = flat.find(case, offset)
            pg = pages[i] if 0 <= i < len(pages) else start_page
            offset = max(offset, i + len(case)) if i >= 0 else offset
            links.append(Link(case, label, label_raw, pg, evidence))

    for g in pattern.finditer(flat):
        label_raw = g.group(1).strip()
        if known_only and not LABEL_STEMS.match(label_raw):
            continue
        qualifier = (g.group(2) or "").strip()
        emit(flat[pos:g.start()], normalise_label(label_raw), f"{label_raw} {qualifier}".strip(),
             flat[pos:g.end()].strip(), pos)
        pos = g.end()
    # Some 2024 reports print the list with no label at all. Keep those as 'unlabelled'.
    tail = flat[pos:].strip()
    if keep_tail and tail and _CITE_LIKE.search(tail):
        emit(tail.rstrip("."), UNLABELLED, "", tail, pos)
    return links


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
    flat, pages = _flatten(raw, start_page)
    return _groups(flat, pages, start_page)


# ---------------------------------------------------------------------------------------
# Older print layout (2023 and earlier). Seen in the 2023 reports:
#
#   Bail– Appellant was on interim bail ... – Penal Code, 1860 – ss.468, 469, 471,
#   194, 211, 218 and 120B.                                   <- headnote prose block
#       Zakia Ahsan Jafri v. State of Gujarat and another 2022
#       (9) SCALE 385; Niranjan Singh and Another v. ...      <- indented case-list block
#       559 : [1980] 3 SCR 15 – referred to.
#   Case Law Reference                                        <- table: citation / label / para
#   2022 (9) SCALE 385   referred to   Para 5                    (not used: we found a row whose
#   CRIMINAL APPELLATE JURISDICTION: ...                          citation was the wrong case)
#
# Margin letters A-H and running headers are separate blocks. There is no heading before
# the case lists, so a block counts as a list only if it carries a citation and ends in
# ' – <label>.' with a label from the known vocabulary.
# ---------------------------------------------------------------------------------------
BLOCK_SEP = "\x1e"
_OLD_STOP = re.compile(
    r"^\s*(?:[A-Z][A-Z .&/-]*JURISDICTION\b|Case Law Reference\s*$|The Judgment of the Court|"
    r"JUDGMENT\s*$|The following Judgments?|ORDER\s*$)",
    re.I,
)
_MARGIN = re.compile(r"^\s*[A-H]\s*$")
_HEADERISH = re.compile(r"^\s*(?:\d{1,4}\s*)?(?:SUPREME COURT REPORTS|\[\d{4}\][^\n]*S\.C\.R\.)", re.I)


def extract_old_headnotes(pdf_path: str, max_pages: int = 20) -> str:
    """Headnote blocks of an old-layout report: blocks joined by '\\x1e\\n', pages by '\\f'.
    Stops at the jurisdiction line / Case Law Reference table."""
    import pymupdf

    pages_out = []
    with pymupdf.open(pdf_path) as doc:
        for i in range(min(max_pages, len(doc))):
            keep, stop = [], False
            for b in doc[i].get_text("blocks", sort=True):
                if b[6] != 0:
                    continue
                t = b[4]
                if _OLD_STOP.match(t):
                    stop = True
                    break
                if _MARGIN.match(t) or _HEADERISH.match(t) or re.fullmatch(r"\s*\d{1,4}\s*", t):
                    continue
                keep.append(t.strip())
            pages_out.append((BLOCK_SEP + "\n").join(keep))
            if stop:
                break
    return PAGE_BREAK.join(pages_out)


def _ends_with_label(flat: str) -> bool:
    m = None
    for m in _GROUP_END_OLD.finditer(flat):
        pass
    return bool(m and m.end() >= len(flat.rstrip()) - 1 and LABEL_STEMS.match(m.group(1)))


def parse_old_headnotes(text: str) -> list[Link]:
    """Parse case lists from extract_old_headnotes() text."""
    blocks: list[tuple[int, str]] = []
    for pno, page in enumerate(text.split(PAGE_BREAK), start=1):
        for b in page.split(BLOCK_SEP):
            if b.strip():
                blocks.append((pno, b))
    if not blocks:
        raise NoSection()
    links: list[Link] = []
    i = 0
    while i < len(blocks):
        pno, b = blocks[i]
        flat, pages = _flatten(b, pno)
        listy = (_CITE_LIKE.search(flat) or _PARTY_YEAR.search(flat)) and "Held:" not in flat
        # A list that runs onto the next page: join with the next block if that one ends it.
        if listy and not _ends_with_label(flat) and i + 1 < len(blocks):
            npno, nb = blocks[i + 1]
            nflat, npages = _flatten(nb, npno)
            if npno > pno and "Held:" not in nflat and _ends_with_label(nflat):
                flat, pages = f"{flat} {nflat}", pages + [npno] + npages
                i += 1
        if listy and _ends_with_label(flat):
            links += _groups(flat, pages, pno, known_only=True, keep_tail=False, pattern=_GROUP_END_OLD)
        i += 1
    if not links:
        raise NoSection()
    return links
