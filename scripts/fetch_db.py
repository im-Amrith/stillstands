"""Download data/law.db from our GitHub release and check its SHA-256. Runs when the site is built.

    LAW_DB_URL=https://github.com/OWNER/REPO/releases/download/TAG/law.db python scripts/fetch_db.py

The expected hash is in data/law.db.sha256, which is in git. A file that does not match is deleted and the build fails.
"""
import hashlib
import os
import sys
import time
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
DB, WANT = DATA / "law.db", (DATA / "law.db.sha256").read_text().split()[0]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    if DB.exists() and sha256(DB) == WANT:
        print("law.db is already here and its hash is right")
        return
    url = os.getenv("LAW_DB_URL", "")
    if not url.startswith("https://"):
        sys.exit("Set LAW_DB_URL to the release file (https)")
    part = DB.with_suffix(".part")
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            break
        except OSError as e:
            print(f"download failed ({type(e).__name__}), attempt {attempt} of 3")
            if attempt == 3:
                sys.exit(1)
            time.sleep(5)
    got = sha256(part)
    if got != WANT:
        part.unlink()
        sys.exit(f"law.db has the wrong SHA-256.\n expected {WANT}\n got      {got}")
    part.replace(DB)
    print(f"law.db downloaded, {DB.stat().st_size:,} bytes, SHA-256 verified")


if __name__ == "__main__":
    main()
