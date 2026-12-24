"""Extract the text of every parsed judgment once, so the parsers can be re-run in seconds.
Writes data/cache/text/YEAR.pkl (not in git): {case_id: {"pages": [text], "blocks": [[(y0, text)]]}}. Blocks: first 130 pages.
Usage: python scripts/cache_text.py YEAR [YEAR ...]
"""
from __future__ import annotations

import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "cache" / "text"


def one(path: str) -> tuple[str, dict | None]:
    import pymupdf
    try:
        with pymupdf.open(path) as d:
            pages = [p.get_text() for p in d]
            blocks = [[(round(b[1], 1), b[4]) for b in d[i].get_text("blocks", sort=True) if b[6] == 0]
                      for i in range(min(130, len(d)))]
        return Path(path).name.removesuffix("_EN.pdf"), {"pages": pages, "blocks": blocks}
    except Exception:
        return Path(path).name.removesuffix("_EN.pdf"), None


def load(year: int) -> dict[str, dict]:
    with open(OUT / f"{year}.pkl", "rb") as f:
        return pickle.load(f)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(12) as pool:
        for y in map(int, sys.argv[1:]):
            files = [str(p) for p in sorted((ROOT / "data" / "pdfs" / str(y)).glob("*_EN.pdf"))]
            got = dict(pool.map(one, files, chunksize=8))
            bad = [k for k, v in got.items() if v is None]
            with open(OUT / f"{y}.pkl", "wb") as f:
                pickle.dump(got, f, protocol=5)
            print(y, len(got), "PDFs, unreadable:", bad, flush=True)
