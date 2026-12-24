# Evaluation

## citations.jsonl (40 rows)
15 real, 10 noted as overruled, 15 made-up or altered. 15 rows are marked `heldout`.

**The held-out rows are not a blind test.** They were scored before and after a matcher fix, so report them as "scored
before and after a matcher fix". The overruled rows come from our own extracted labels: that column tests lookup, not
extraction. Row e34 was replaced on 24 Dec 2026 (the original name was too common to call altered).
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

**Result (run once, 25 Dec 2026, matcher as tagged `eval-freeze`):** made-up or altered accepted **3/8**, 5/8 POSSIBLE, 0/8 not found;
real cases matched 10/12 (2 POSSIBLE); overruled flagged 3/4; false overruled flags 0/8. The rows were supplied by the owner, who
labelled them real, overruled or fake; "fake" is stored as made_up. No row repeats one of the first 40.

## overruled_proof.md
The sentence, page and link behind each of e16-e25, for the owner to check. e24 is not proved: its label comes from a dissent.
So do not quote "10/10 overruled" from the 40-row set until the owner has decided on e24.
