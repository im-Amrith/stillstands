# Data

## Source and licence
Judgment metadata and PDFs come from **"Indian Supreme Court Judgments"** by Vanga / Dattam Labs,
published on the Registry of Open Data on AWS: https://registry.opendata.aws/indian-supreme-court-judgments/
Licensed under **CC BY 4.0** (https://creativecommons.org/licenses/by/4.0/).

### What we changed
- `law.db` / `cases`: built from `metadata/parquet/year=YYYY/metadata.parquet` for 1950-2026 (2026 is a partial
  year, still being published). We dropped rows that repeat across adjacent year partitions (same `path`),
  converted dates to ISO, and added normalised party names and an FTS5 index. Other fields are as published.
- `law.db` / `treatments`: our own extraction from the judgment PDFs (`data/tar/year=YYYY/english/english.tar`):
  - `case_law_cited`: the label printed next to each cited case: the "Case Law Cited" section (2024 onwards) or the
    case lists ending headnote paragraphs (2023 and earlier). Labels as printed in `label_raw`; `label` is lower-cased
    with obvious typos fixed. Rows keep the printed text (`evidence_text`) and PDF page.
  - `judgment_text`: passages from the judgment body with an "overrule" word near a cited case's name, verbatim, only where the words are about that case.
  Matching a cited case to `cases` is ours and can be wrong; unmatched cases keep `cited_id` NULL.
- `law.db` / `overrulings`: our reading of whose view an "overruled" label is (the Court's, a dissent's or unclear), whether it is in
  part, the sentence behind it, and which judgment did it. Made by rules, without AI; it can be wrong.
- `aliases`: parallel citations (SCC, AIR, SCC OnLine, INSC) learned from those lists; ours.
- `cited_elsewhere`: cited cases that are not in `cases`, with the judgment that cited them; ours.
- `sample_pdfs/`: the judgment PDFs our sample drafts need, unmodified, so the demo works without the bucket.
- `check20.csv`: 20 extracted links (2025), listed so they can be compared with the PDFs.

## Coverage (be honest in the UI)
- `cases` holds the judgments reported in the Supreme Court Reports (SCR) in this dataset. It does **not** hold
  every Supreme Court judgment, nor any High Court judgment. A real case missing from SCR returns
  "Not found in our index of Supreme Court Reports. It may still be real. Check manually."
- `treatments`: see the `coverage` table for which years are parsed and how many PDFs had a case list.

## Rebuild
```
aws s3 sync --no-sign-request s3://indian-supreme-court-judgments/metadata/parquet/ data/raw/metadata/ --exclude "*" --include "year=*/metadata.parquet"
python scripts/build_index.py
python scripts/fetch_year.py 2026 2025 2024 2023 2022 2021 2020 2019 2018
python scripts/cache_text.py 2026 2025 2024 2023 2022 2021 2020 2019 2018
python scripts/parse_year.py 2026 2025 2024 2023 2022 2021 2020 2019 2018
python scripts/resolve.py
python scripts/audit_overruling.py
python scripts/write_overruled_audit.py
```
Single PDFs: `https://indian-supreme-court-judgments.s3.amazonaws.com/data/pdf/year=YYYY/english/<id>_EN.pdf`
Raw parquet, tars and PDFs are not committed.
