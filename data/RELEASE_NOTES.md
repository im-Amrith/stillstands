# law.db

The SQLite database StillStands uses. Download it with `scripts/fetch_db.py`, which checks the SHA-256 in `data/law.db.sha256`.

- 38,429 cases from the Supreme Court Reports, 1950 to 2026 (2026 is partial).
- 49,234 printed citation links read from judgments of 2018 to 2026. 74% are matched to a case in the index.
- 78 cases with a printed "overruled" label, each with whose view it was: the Court's, a dissent's or unclear.

**Licence and attribution.** Derived from "Indian Supreme Court Judgments" by Vanga / Dattam Labs, on the Registry of Open Data on
AWS (https://registry.opendata.aws/indian-supreme-court-judgments/), licensed under CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/). This file is also under CC BY 4.0.

**What we changed.** We removed repeated rows, normalised party names, extracted citation links and treatment labels from the PDFs,
learned parallel citations, and worked out by rules which cases were overruled and by whom. The rules can be wrong.
`data/README.md` has the full list.

This is not legal advice, and it doesn't hold every Supreme Court judgment or any High Court judgment.
