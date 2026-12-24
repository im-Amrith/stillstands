"""English text of the DPDP Rules with the corrigendum applied, plus the start dates.

Reads data/sources/*.pdf, writes:
  data/sources/dpdp_rules_2025_corrected.txt   English pages 24-41, G.S.R. 892(E) applied
  data/dpdp_commencement.json                  start group of each section (G.S.R. 843(E)) and rule (rule 1)
Every correction must match the printed page and line exactly once, or the script stops.
Usage: python scripts/build_dpdp_text.py
"""
from __future__ import annotations

import json
import re

import pymupdf

SRC = "data/sources/"
# (item, page, old, new) as printed in G.S.R. 892(E). Old text includes enough context to be unique on the page.
FIXES = [
    ("(i)(a)", 24, "one year after the date of publication of this Gazette",
     "one year after the date of publication in the Official Gazette"),
    ("(i)(b)", 24, "eighteen months after the date of publication \nof this Gazette",
     "eighteen months after the date of publication \nin the Official Gazette"),
    ("(ii)", 29, "other Ministries or Department of", "other Ministries or Departments of"),
    ("(iii)", 32, "as may be given in such.", "as may be given in such order."),
    ("(iv)(a)", 34, "everybody corporate", "every body corporate"),
    ("(iv)(b)", 34, "(18 or 2013)", "(18 of 2013)"),
    ("(v)(a)", 38, "2019 (35 of 2019).", "2019 (35 of 2019);"),
]
NOW, ONE_YEAR, EIGHTEEN = "2025-11", "2026-11", "2027-05"


def corrected_pages() -> dict[int, str]:
    with pymupdf.open(SRC + "dpdp_rules_2025_gsr846e.pdf") as d:
        pages = {i + 1: d[i].get_text() for i in range(23, len(d))}
    for item, p, old, new in FIXES:
        if pages[p].count(old) != 1:
            raise SystemExit(f"corrigendum {item}: found {pages[p].count(old)} times on page {p}: {old!r}")
        pages[p] = pages[p].replace(old, new)
    # (v)(b): the note's clauses were printed (a),(a),(b)...(f); read (a) to (g).
    head, tail = pages[38].split("FIFTH SCHEDULE", 1)
    marks = re.findall(r"^\(([a-g])\) “", head, re.M)
    if marks != list("aabcdef"):
        raise SystemExit(f"corrigendum (v)(b): unexpected clause letters {marks}")
    letters = iter("abcdefg")
    head = re.sub(r"^\([a-g]\) (?=“)", lambda m: f"({next(letters)}) ", head, flags=re.M)
    pages[38] = head + "FIFTH SCHEDULE" + tail
    return pages


def commencement() -> dict:
    """From G.S.R. 843(E) (Act) and rule 1 (Rules). Checked against the notification text below."""
    with pymupdf.open(SRC + "commencement_gsr843e.pdf") as d:
        t = re.sub(r"\s+", " ", d[1].get_text())
    for must in ("sub-section (2) of section 1, section 2, sections 18 to 26 sections 35, 38, 39, 40, 41, 42, 43, and "
                 "sub- sections (1) and (3) of section 44",
                 "sub-section (9) of section 6 and clause (d) of sub-section (1) of section 27",
                 "sections 3 to 5, sub-sections (1) to (8) and (10) of section 6,sections 7 to 10, sections 11 to 17, "
                 "section 27 except clause (d) of sub-section (1) of the said section, sections 28 to 34, 36, 37 and "
                 "sub-section (2) of section 44"):
        if must not in t:
            raise SystemExit(f"notification text changed: {must[:60]}")
    act = {**{str(s): NOW for s in [2, *range(18, 27), 35, *range(38, 44)]},
           "1(2)": NOW, "44(1)": NOW, "44(3)": NOW, "6(9)": ONE_YEAR, "27(1)(d)": ONE_YEAR,
           **{str(s): EIGHTEEN for s in [3, 4, 5, *range(7, 18), *range(28, 35), 36, 37]},
           **{f"6({n})": EIGHTEEN for n in [*range(1, 9), 10]}, "27": EIGHTEEN, "44(2)": EIGHTEEN}
    rules = {**{str(r): NOW for r in [1, 2, *range(17, 22)]}, "4": ONE_YEAR,
             **{str(r): EIGHTEEN for r in [3, *range(5, 17), 22, 23]}}
    return {"source": "G.S.R. 843(E) for the Act; rule 1 of the Rules (G.S.R. 846(E)) for the Rules",
            "note": "Periods run from Gazette publication: issue dated 13 Nov 2025, e-signed 14 Nov 2025. "
                    "'27' means section 27 except clause (d) of sub-section (1).",
            "act": act, "rules": rules}


def main() -> None:
    pages = corrected_pages()
    with open(SRC + "dpdp_rules_2025_corrected.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write("DPDP Rules, 2025 (G.S.R. 846(E)), English text as extracted, with G.S.R. 892(E) applied.\n")
        for p, t in pages.items():
            f.write(f"\n=== PDF page {p} ===\n{t}")
    with open("data/dpdp_commencement.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(commencement(), f, indent=1)
    print(f"{len(pages)} pages, {len(FIXES) + 1} corrections applied")


if __name__ == "__main__":
    main()
