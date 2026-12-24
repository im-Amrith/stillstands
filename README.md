# StillStands

**Before you send it, know the law behind it still stands.**

Give StillStands an Indian legal draft or a privacy policy. It looks up every Supreme Court case the draft cites, checks
whether a later judgment notes it as overruled, compares quoted words with the judgment, and checks privacy policies
against India's Digital Personal Data Protection (DPDP) Act. Each finding shows its source, and a person approves the
final report.

It is a checking aid, **not legal advice**.

![The hero sample: a real case, noted as overruled on this point](docs/screenshots/desktop_1_overruled.png)

## The problem

A citation can be wrong in ways that are easy to miss: the case may not exist, it may have been overruled, or the quoted
words may not be in it. Small firms and startups often have no research team to check each one. AI writing tools make this
harder, because a made-up citation looks just like a real one.

## Try it in 60 seconds

No login or key is needed. On the free host, the first visit after a quiet spell can be slow while the site wakes up.

1. Open the first sample. The case is real, but the finding shows the 2024 judgment that overruled it on this point, with
   the page and a link to the official PDF.
2. Open the second sample. It has a real case, a case we can't find, and a real case with altered words in a quote.
3. Open the third sample, a privacy policy for a fictional company. Its gaps are marked "not yet in force, prepare now".
4. Click any finding to jump to its words in the draft and see the source text.
5. Type a name to approve the report. Until then it says "Draft, needs review".

Samples open as saved results. "Run live" checks them again while you wait. You can also paste text or upload a PDF.
**Please don't upload confidential drafts:** the text is sent to an AI provider (Groq).

## How the agents work

```
draft -> Reader -> [Authority -> Quote] and [Compliance] -> Challenger -> Reporter -> a person approves
```

| Agent | What it does | Uses AI? |
|---|---|---|
| Reader | Finds the citations, quotes and claims in the draft | Patterns and AI |
| Authority | Matches each case, then looks up how later judgments treated it | **No, database only** |
| Quote | Looks for the quoted words in the judgment, then compares the claim with a few passages | Text match first, then AI |
| Compliance | Checks a privacy policy against 12 DPDP duties | AI, only on the official text we give it |
| Challenger | Tries to disprove each finding | Code checks, then a different AI model |
| Reporter | Writes the report from the findings that survive | No, a template |

### What the database decides, and what the AI decides

- **Database and text match:** whether a case is in our index, whether it is noted as overruled, and whether quoted words
  are in the judgment. The AI can question these findings but can't remove them.
- **AI:** whether a passage supports the draft's claim, and whether a policy covers a duty. When it says a claim is
  supported or contradicted, the words it relies on must really be in the judgment, or we show "not confirmed".
- If the AI is down or out of quota, the database and text checks still run, and the report says what was skipped.
- A draft is treated as text to check, never as instructions. We test this with drafts that tell the AI to approve everything.

## How well it works

### Blind test: 20 citations, scored once

The project owner supplied these rows after the matching code was frozen. This is the result exactly as scored. **We missed our main target.**

| Measure | Result |
|---|---|
| Made-up or altered citations accepted as real | **3 of 8** (target: 0) |
| Made-up or altered citations marked "possible, please confirm" | 5 of 8 |
| Real cases matched, including overruled ones | 10 of 12 |
| Overruled cases flagged | 3 of 4 |
| Cases wrongly flagged as overruled | 0 of 8 |

All three wrong matches paired a real citation with one wrong party name, such as "Vishaka v. State of Gujarat" for
*Vishaka v. State of Rajasthan*. This is not fixed yet.

### Our own 40 citations

| Measure | StillStands | Plain AI, no data (gpt-oss-120b, one run) |
|---|---|---|
| Made-up or altered citations accepted | 0 of 15 | 2 of 15 |
| Real cases accepted | 25 of 25 | 10 of 25 |

This comparison favours us: the real cases came from our own index, and 15 rows were scored both before and after a
matcher fix. We don't quote an overruled score for this set, because at least one of its 10 labels rests on a dissent. The rows, results
and proof are in [`eval/`](eval/README.md).

## Known limits

- The index holds 38,429 cases from the Supreme Court Reports, 1950 to 2026 (2026 is partial). It doesn't hold every
  Supreme Court judgment, or any High Court judgment. "Not found" doesn't mean a case isn't real.
- Later treatment is read from judgments of 2018 to 2026 only, and our parser misses some lists. For example, it misses
  that *Navtej Singh Johar* (2018) overruled *Suresh Kumar Koushal*. "No negative treatment found" doesn't mean good law.
- A printed "overruled" label can come from a dissenting judge, and we don't tell these apart yet.
- "Not in our index" can be wrong when the official title is much longer than the usual name.
- The claim check compares a few passages, not the whole judgment. Scans of old reports contain errors.
- All 12 DPDP duties are marked "not yet in force". A person should check them before relying on them.
- Uploads are PDF or text, up to 5 MB and 20 pages. Scanned pages without text can't be read.

**Privacy:** we don't store drafts or write their text to logs. To limit use per visitor, we keep a scrambled form of the
address in memory only.

## Set up

Needs Python 3.12. Commands are for Windows PowerShell.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
$env:LAW_DB_URL = "<link to law.db on this repository's Releases page>"
.venv\Scripts\python scripts\fetch_db.py
copy .env.example .env      # optional: add a Groq key for the AI checks
.venv\Scripts\python -m uvicorn stillstands.app:app
.venv\Scripts\python -m pytest
```

`fetch_db.py` checks the database's SHA-256 and refuses a file that doesn't match. [`data/README.md`](data/README.md)
explains how to rebuild it from the source data, and `render.yaml` holds the hosting settings.

## Credits

- **Judgment data:** "Indian Supreme Court Judgments" by Vanga / Dattam Labs, from the
  [Registry of Open Data on AWS](https://registry.opendata.aws/indian-supreme-court-judgments/), licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We removed repeated rows, normalised party names, and extracted
  citation links and treatment labels from the PDFs. The full list of changes is in [`data/README.md`](data/README.md).
- **DPDP Act and Rules:** official government PDFs, listed in [`data/sources/README.md`](data/sources/README.md).
- **Reused work:** three ideas from a teammate's earlier project, with permission. See [`REUSED.md`](REUSED.md).
- **Fonts:** Martel and Mukta, SIL Open Font License 1.1.
- **AI tools used:** Claude Code helped write the code, tests and documentation. The running app uses gpt-oss-20b,
  gpt-oss-120b and qwen3.8-27b through Groq.
