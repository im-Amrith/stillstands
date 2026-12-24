"""Download one year's English judgment archive and extract its PDFs.

Usage: python scripts/fetch_year.py YEAR [YEAR ...]
Writes data/tar/year=YYYY/english.tar and data/pdfs/YYYY/*.pdf. Skips steps already done.
Refuses archives over 5 GB (ask first).
"""
from __future__ import annotations

import os
import sys
import tarfile

import requests

BUCKET = "https://indian-supreme-court-judgments.s3.amazonaws.com"
LIMIT = 5 * 1024**3


def fetch(year: int) -> None:
    url = f"{BUCKET}/data/tar/year={year}/english/english.tar"
    tar_dir = f"data/tar/year={year}"
    tar_path = f"{tar_dir}/english.tar"
    pdf_dir = f"data/pdfs/{year}"
    size = int(requests.head(url, timeout=30).headers["Content-Length"])
    if size > LIMIT:
        sys.exit(f"{year}: archive is {size / 1024**3:.1f} GB, over 5 GB. Ask before downloading.")
    os.makedirs(tar_dir, exist_ok=True)
    if not (os.path.exists(tar_path) and os.path.getsize(tar_path) == size):
        with requests.get(url, stream=True, timeout=60) as r, open(tar_path + ".part", "wb") as f:
            r.raise_for_status()
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
        os.replace(tar_path + ".part", tar_path)
    os.makedirs(pdf_dir, exist_ok=True)
    with tarfile.open(tar_path) as t:
        names = [m for m in t.getmembers() if m.name.lower().endswith(".pdf")]
        t.extractall(pdf_dir, members=names, filter="data")
    print(f"{year}: {size / 1024**2:.0f} MB, {len(names)} PDFs", flush=True)


if __name__ == "__main__":
    for y in sys.argv[1:]:
        fetch(int(y))
