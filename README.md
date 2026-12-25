# StillStands

**Before you send it, know the law behind it still stands.**

Give StillStands an Indian legal draft or a privacy policy. It looks up every Supreme Court case the draft cites, checks
whether a later judgment notes it as overruled, compares quoted words with the judgment, and checks privacy policies
against India's Digital Personal Data Protection (DPDP) Act. Each finding shows its source, and a person approves the
final report.

It is a checking aid, **not legal advice**.

**[Try it live](https://stillstands.onrender.com)** (no login) | **[Watch the demo, 3:50](https://youtu.be/qLBujzXNB-c)** | Made for Slay Hacks 2026

[![Watch the demo: one missing word can reverse a judgment](docs/video_thumbnail.png)](https://youtu.be/qLBujzXNB-c)

![The hero sample: a real case, noted as overruled on this point](docs/screenshots/desktop_1_overruled.png)

## The problem

A citation can be wrong in ways that are easy to miss: the case may not exist, it may have been overruled, or the quoted
words may not be in it. Small firms and startups often have no research team to check each one. AI writing tools make this
harder, because a made-up citation looks just like a real one.

In July 2026, in *Pooja Ramesh Singh v. Jammu and Kashmir Bank*, the Supreme Court of India dealt with a tribunal that had
relied on citations that did not exist and appeared to be AI-generated
([Landmark Judgment Summaries](https://www.sci.gov.in/landmark-judgment-summaries/)).

## Our solution, and who it helps

StillStands checks a draft before it is sent, and shows the page behind each finding so a person can decide quickly.

- **Small law firms** can catch an overruled case or an altered quote before it reaches a court or a client.
- **Startups** can see where a privacy policy falls short of duties that start around May 2027, while there is time to fix it.
- **Courts and the public** benefit when fewer wrong citations are filed.

We have not measured these benefits with real users yet. What we have measured is in [How well it works](#how-well-it-works).

## Try it in 60 seconds

Open **<https://stillstands.onrender.com>**. No login or key is needed. On the free host, the first visit after a quiet spell can be slow while the site wakes up.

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

### Technology

| Part | What we use |
|---|---|
| AI models | `gpt-oss-20b` (Reader), `gpt-oss-120b` (Quote and Compliance), `qwen3.8-27b` (Challenger) |
| AI API | Groq, with answers checked against a fixed structure |
| Agents | LangGraph |
| App | Python, FastAPI, Pydantic, and a plain HTML, CSS and JavaScript page |
| Data and search | SQLite with full-text search |
| Reading PDFs | pypdf and PyMuPDF |
| Hosting | Render |

### More screenshots

| A dropped word in a quote | A privacy policy check |
|---|---|
| ![The judgment says "not", the draft leaves it out](docs/screenshots/desktop_2_mixed.png) | ![Nine points to check in a made-up company's policy](docs/screenshots/desktop_3_privacy_policy.png) |

## How well it works

We report three results separately, because they prove different things.

### 1. Blind 20, before fixes

The project owner supplied these 20 citations after the matching code was frozen, and we scored them once. This is the only
result on citations we had never seen. **We missed our main target.**

### 2. Blind 20, after fixes, not blind

We then fixed the causes and ran the same rows again. By now we knew the answers, so this only shows that the fixes work.

| Measure | 1. Before fixes | 2. After fixes, not blind |
|---|---|---|
| Made-up or altered citations accepted as real (target: 0) | **3 of 8** | 0 of 8 |
| Made-up or altered citations marked "possible, please confirm" | 5 of 8 | 8 of 8 |
| Real cases matched, including overruled ones | 10 of 12 | 11 of 12 |
| Overruled cases flagged | 3 of 4 | 4 of 4 |
| Cases wrongly flagged as overruled | 0 of 8 | 0 of 8 |

The three wrong matches paired a real citation with one wrong party name, such as "Vishaka v. State of Gujarat" for
*Vishaka v. State of Rajasthan*. The tool now says which case the citation belongs to and asks the user to check.

### 3. Stress test

A script takes 200 real cases from our index (fixed random seed) and rewrites them.

| Version of each case | Accepted as the case |
|---|---|
| One party swapped for another case's party (target: 0) | 0 of 200 |
| Unchanged | 197 of 200 |
| Messy: abbreviations, "& Ors", missing initials | 195 of 200 |

The first full run accepted 1 swapped case of 200, and four extra seeds showed 3 more in 800. We fixed the causes. Three new seeds
then gave 0 of 600. The cases come from our own index, so this says nothing about cases outside it.

### Our own 40 citations

| Measure | StillStands | Plain AI, no data (gpt-oss-120b, one run) |
|---|---|---|
| Made-up or altered citations accepted | 0 of 15 | 2 of 15 |
| Real cases accepted | 25 of 25 | 10 of 25 |

This comparison favours us: the real cases came from our own index, and 15 rows were scored both before and after a
matcher fix. All 10 overruled rows were flagged too, but they come from our own labels, so that only tests the lookup. One of
those rows was replaced because its label came from a dissent. The rows, results and proof are in [`eval/`](eval/README.md).

### Whose view is it?

A printed "overruled" label can come from a dissenting judge, or from a later judgment that only reports the news. We
re-checked all 78 cases with such a label: 73 were overruled by the Court (26 of them in part), 2 only in a dissent, and 3 are unclear.
Those last 5 show a caution and are never called overruled. The words behind each one are in [`eval/overruled_audit.md`](eval/overruled_audit.md),
which a lawyer has not reviewed.

## Known limits

- The index holds 38,429 cases from the Supreme Court Reports, 1950 to 2026 (2026 is partial). It doesn't hold every
  Supreme Court judgment, or any High Court judgment. "Not found" doesn't mean a case isn't real.
- Later treatment is read from judgments of 2018 to 2026 only, and 5,770 of the 6,951 reports from those
  years have a case list we could read. Of 107 printed "overruled" labels, our parser misses 1 (it missed 24 at first). "No negative treatment found" doesn't mean good law.
- We tell a majority from a dissent by the report's own headings. When they don't say, we show a caution.
- Some real citations come back as "possible", for example when several cases share the same names. *Puttaswamy* is one.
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

## Team

- **Amrithesh S Menon** ([@im-Amrith](https://github.com/im-Amrith))
- **Yajushi Vudatha** ([@yajushivudatha](https://github.com/yajushivudatha)), author of Compliance Claw, parts of which are adapted here

## How this was built

- **With AI coding tools.** Claude Code wrote most of the code, tests and documentation, under our direction. We set the rules
  and the tests it had to pass, and supplied the blind citations.
- **With parts of an earlier project.** Compliance Claw is a teammate's own project from before the hackathon, used with
  permission. Its PDF loader (try one PDF reader, then a second) is adapted here. Its retriever and its LangGraph agent gave us
  two patterns, and no code lines were copied from those. [`REUSED.md`](REUSED.md) lists each file and what changed.
- **Not the first of its kind.** Other tools that check case citations exist. We don't claim to be the first or the only one.
- The running app uses gpt-oss-20b, gpt-oss-120b and qwen3.8-27b through Groq.

## Credits and licences

- **Judgment data:** "Indian Supreme Court Judgments" by Vanga / Dattam Labs, from the
  [Registry of Open Data on AWS](https://registry.opendata.aws/indian-supreme-court-judgments/), licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We removed repeated rows, normalised party names, extracted
  citation links and treatment labels from the PDFs, and worked out which cases were overruled and by whom. `law.db` and the court
  data in this repository stay under CC BY 4.0. The full list of changes is in [`data/README.md`](data/README.md).
- **DPDP Act and Rules:** official government PDFs, listed in [`data/sources/README.md`](data/sources/README.md).
- **Fonts:** Funnel Display and Host Grotesk, SIL Open Font License 1.1.
- **Code:** [AGPL-3.0](LICENSE). It covers our code only, not the court data, the government PDFs or the fonts.
  Source: <https://github.com/im-Amrith/stillstands>
