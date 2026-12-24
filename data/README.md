# Data

## Source and licence
Judgment metadata and PDFs come from **"Indian Supreme Court Judgments"** by Vanga / Dattam Labs,
published on the Registry of Open Data on AWS: https://registry.opendata.aws/indian-supreme-court-judgments/
Licensed under **CC BY 4.0** (https://creativecommons.org/licenses/by/4.0/).

### What we changed
- `law.db` / `cases`: built from `metadata/parquet/year=YYYY/metadata.parquet` for 1950-2025. We dropped
  rows that repeat across adjacent year partitions (same `path`), converted dates to ISO, and added
  normalised party names (`pet_norm`, `res_norm`) and an FTS5 index. Other fields are as published.
- `law.db` / `treatments`: our own extraction from the "Case Law Cited" section of the judgment PDFs
  (`data/tar/year=YYYY/english/english.tar`). Each row keeps the printed text it came from
  (`evidence_text`) and its PDF page. Labels are as printed, lower-cased; 'relied upon' -> 'relied on'.
  Matching a cited case to `cases` is ours and can be wrong; unmatched cases keep `cited_id` NULL.
- `check20.csv`: 20 extracted links for hand-checking.

## Coverage (be honest in the UI)
- `cases` holds the judgments reported in the Supreme Court Reports (SCR) in this dataset: 38,152 for
  1950-2025. It does **not** hold every Supreme Court judgment, nor any High Court judgment.
  A real case missing from SCR returns "Not found in our index. Check manually."
- `treatments`: see the `coverage` table for which years have been parsed.

## Rebuild
```
aws s3 sync --no-sign-request s3://indian-supreme-court-judgments/metadata/parquet/ data/raw/metadata/ --exclude "*" --include "year=*/metadata.parquet"
python scripts/build_index.py
aws s3 cp --no-sign-request --recursive s3://indian-supreme-court-judgments/data/tar/year=2025/english/ data/tar/year=2025/
# extract english.tar into data/pdfs/2025/, then:
python scripts/parse_year.py 2025
python scripts/make_check20.py
```
Single PDFs: `https://indian-supreme-court-judgments.s3.amazonaws.com/data/pdf/year=YYYY/english/<id>_EN.pdf`
Raw parquet, tars and PDFs are not committed.
