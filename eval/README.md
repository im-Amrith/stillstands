# Evaluation

## citations.jsonl (40 rows)
15 real, 10 noted as overruled, 15 made-up or altered. 15 rows are marked `heldout`.

**The held-out rows are not a blind test.** They were scored before and after a matcher fix, so report them as "scored
before and after a matcher fix". The overruled rows come from our own extracted labels: that column tests lookup, not
extraction. Row e34 was replaced on 24 Dec 2026 (the original name was too common to call altered).

**Row e24 was replaced on 25 Dec 2026.** The old row, *United India Insurance v. Hyundai Engineering* (2018), was marked
"overruled" only in Justice Hrishikesh Roy's dissent in *N.N. Global* (April 2023). A dissent doesn't overrule a case, so the
row's expected answer was wrong. The new row, *Oriental Insurance v. Angad Kol* (2009), was overruled by a Constitution
Bench in one opinion (*Bajaj Alliance v. Rambha Devi*, 2024). `scripts/replace_e24.py` picked it with a fixed random seed from
the cases that a majority overruled in its own words. It is a held-out row that was replaced after the matcher was changed.
`python scripts/run_eval.py` writes results.jsonl. No LLM is used.

## Plain-LLM baseline
`python scripts/run_baseline.py`: the same 40 citations, 10 per call, shuffled, given to a plain LLM without our data.
Writes baseline_results.json. "Unsure" is an allowed answer and is counted separately.

## blind20.jsonl (supplied by the project owner, run once)
20 rows written without looking at our matcher or its output. Format: see blind20.example.jsonl.
- `python scripts/run_blind20.py --check` checks the format only. It never shows what the matcher says.
- `python scripts/run_blind20.py` scores it ONCE. It refuses if blind20_results.json exists.
The results file records the commit, whether the code had uncommitted changes, and hashes of the rows and the matcher.
Nothing is changed after the run, and the result is reported as it is.

**Blind 20, before fixes (run once, 25 Dec 2026, matcher as tagged `eval-freeze`):** made-up or altered accepted **3/8**, 5/8 POSSIBLE, 0/8 not found;
real cases matched 10/12 (2 POSSIBLE); overruled flagged 3/4; false overruled flags 0/8. The rows were supplied by the owner, who
labelled them real, overruled or fake; "fake" is stored as made_up. No row repeats one of the first 40.

**Blind 20, after fixes, not blind** (`run_blind20.py --after-fixes`, blind20_after_fixes.json): the same rows after we had seen the
answers and fixed the bugs they showed. It checks that the fixes work. It is not evidence about new citations.
Made-up or altered accepted 0/8 (all 8 POSSIBLE); real matched 11/12 (b04, Puttaswamy, stays POSSIBLE: several cases share its
names); overruled flagged 4/4; false overruled flags 0/8.

## Stress test (`scripts/stress_test.py`, stress_results.json)
200 real cases drawn from our index with a fixed seed. Each is written with one party swapped for another case's party
(half keep the real citation), unchanged, and in messy form (abbreviations, "& Ors", missing initials). Swaps that are real pairs are skipped.

| Default seed 20261225 | Citation kept (100) | Names and year only (100) |
|---|---|---|
| Swapped: MATCHED (target 0) | 0 | 0 |
| Unchanged: matched correctly | 100 | 97 |
| Messy: matched correctly | 100 | 95 |

History: the first full run accepted 1 swapped case of 200, and seeds 11 to 14 showed 3 more in 800. The causes were a bare "State" that
fitted any State, and the initial in "P. V. Nidhish" read as "versus". After general fixes, those five seeds and three new ones
(21, 22, 23) all gave 0.
The cases come from our own index, so the unchanged and messy rows say nothing about cases outside it.

## Missed "overruled" labels (`scripts/label_audit.py`)
A plain text search finds 107 printed "- overruled" labels in the headnote pages of 84 PDFs (2018 to 2026). Our parser missed
24 of them before the fixes and misses 1 now (a High Court case with no standard citation). The search only counts that
printed form, so other wordings could still be missed.

## overruled_audit.md
Every case with a printed "overruled" label: the exact words, the page, and whether the view is the Court's, a dissent's, or
unclear. Written by `scripts/write_overruled_audit.py`. Not yet checked by the owner.

## overruled_proof.md
The sentence, page and link behind each of e16-e25, for the owner to check. `owner_checked` stays false until then.
