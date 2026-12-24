"""Write eval/overruled_proof.md: for e16-e25, the sentence that shows the case was overruled, for the owner to check by eye.

The sentences were picked by reading the overruling judgments. This script only refuses to write one that is not on its page.
"""
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stillstands.judgment import pages_of, pdf_path  # noqa: E402

SA = ("2020_2_1_131", "131", "which lay down such restrictive conditions, or terms limiting the grant of anticipatory bail, to a period of time are hereby overruled.")
# id: [(judgment, page, exact words, what it is)], strength, comment
P = {
 "e16": ([(SA[0], 131, "Adri Dharan Das v. State of West Bengal", "Named in the list"), (SA[0], 131, SA[2], "End of the same sentence")],
         "Clear, limited in scope", "Overruled for laying down time limits or restrictive conditions on anticipatory bail. One long sentence lists several cases; both parts are quoted."),
 "e17": ([("2014_14_1029_1081", 50, "case is wrongly decided in that it holds that a sum directed to be paid by", "Justice Bobde's own words (old scan)"),
          ("2022_1_1_17", 8, "has since been overruled by a three-Judge Bench of this Court in the case of Hyder Consulting (UK) Ltd. (supra)", "Later judgment saying so")],
         "Clear, but our tool names the wrong judgment",
         "The overruling judgment is Hyder Consulting (2014). Our data covers 2018 onwards, so the tool says \"Noted as overruled in UHL Power (2022)\", which only reports it. Hyder was 2 to 1: Justice Sapre agreed with Justice Bobde (p. 50); the Chief Justice would have kept S.L. Arora (p. 28)."),
 "e18": ([("2019_12_123_136", 13, "We, therefore, overrule the judgment in United India Insurance Company Limited (supra) as not having laid down the correct law", "Operative sentence")],
         "Clear", "The sentence gives only the insurer's name. Page 1 of the same PDF prints the full name, Antique Art Exports, with the label \"overruled\"."),
 "e19": ([(SA[0], 131, "Nirmal Jeet Kaur v. State of M.P. & Anr", "Named in the list"), (SA[0], 131, SA[2], "End of the same sentence")],
         "Clear, limited in scope", "Same judgment and same sentence as e16."),
 "e20": ([("2020_8_1_88", 67, "Thus, we overrule the decision in Jaswant Singh Gill (supra).", "Operative sentence")], "Clear", ""),
 "e21": ([("2024_7_1549_1846", 199, "and P Kannadasan (supra) are overruled to the extent of the observations made in the present case.", "End of the operative sentence")],
         "Clear, limited in scope", "Majority judgment. Justice Nagarathna's dissent in the same report says Kannadasan is still correct in part."),
 "e22": ([("2023_15_1081_1212", 112, "The decision in NN Global 2 (supra) and SMS Tea Estates (supra) are overruled.", "Operative sentence")],
         "Clear", "\"NN Global 2\" is that judgment's short name for (2023) 7 SCC 1. Page 10 prints the full citation with the label \"overruled\"."),
 "e23": ([("2019_18_898_923", 4, "Roofit Industries Limited (2016) 12 SCC 125 – overruled.", "Printed label"),
          ("2019_18_898_923", 9, "had erroneously and wrongly held that Section 15-J would not be applicable", "The judgment's own words")],
         "Label only", "The judgment itself never uses the word \"overruled\" for Roofit; it says the case was wrong on this point. The word is the reporter's."),
 "e24": ([("2023_9_285_492", 11, "United India Insurance Company Limited v. Hyundai Engineering and Construction Company Limited (2018) 17 SCC 607 : [2018] 12 SCR 1085; - overruled.", "Printed label, in the list under Justice Hrishikesh Roy's dissent (his part starts on p. 9)"),
          ("2023_9_285_492", 9, "per HRISHIKESH ROY, J. (dissenting)", "Where that part starts"),
          ("2023_9_285_492", 207, "do not set out the correct law", "Justice Roy's own words, also in dissent"),
          ("2023_15_1081_1212", 112, "The decision in NN Global 2 (supra) and SMS Tea Estates (supra) are overruled.", "What happened next")],
         "NOT proved: the label is a dissenting judge's",
         "A dissent cannot overrule a case, so our label for this row looks wrong, and the tool repeats the same mistake. That judgment, NN Global (April 2023), is also e22, which seven judges overruled in December 2023. We suggest replacing this row, but have not changed it."),
 "e25": ([("2019_18_924_956", 32, "We would, therefore, respectfully overrule the contrary observations and ratio recorded in paragraphs 29 and 30 in Swarn Rekha Cokes and Coals Pvt. Ltd. (supra)", "Operative sentence")],
         "Clear, limited in scope", "Only paragraphs 29 and 30 are overruled. The tool says \"Noted as overruled\" without that limit."),
}
flat = lambda s: re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*(?=[a-z])", "", s))
con = sqlite3.connect(ROOT / "data" / "law.db")
rows = {r["id"]: r for r in map(json.loads, open(ROOT / "eval" / "citations.jsonl", encoding="utf-8"))}
out = ["# Proof for the overruled rows (e16-e25)", "",
       "For the owner to check by eye. `owner_checked` stays false until you confirm a row. Page numbers are PDF pages, not printed ones.",
       "Every quoted sentence was found on its page by `scripts/make_overruled_proof.py`. The strength column is our reading, not a legal opinion.", "",
       "| Row | Case | Strength |", "|---|---|---|"]
out += [f"| {i} | {rows[i]['citation']} | {s} |" for i, (_, s, _) in P.items()]
bad = 0
for i, (quotes, strength, note) in P.items():
    out += ["", f"## {i}: {rows[i]['citation']}", "", f"**{strength}.** {note}".rstrip(), ""]
    for case, page, words, what in quotes:
        path, url = pdf_path(con, case)
        text = flat(pages_of(str(path))[page - 1])
        if flat(words) not in text:
            bad += 1
            print("NOT ON PAGE", i, case, page, words[:60], "| near:", [text[max(0, m.start() - 80):m.end() + 160] for m in re.finditer(re.escape(words.split()[-3]), text)][:2])
        title, year = con.execute("SELECT title, year FROM cases WHERE id=?", (case,)).fetchone()
        out += [f"- {what}, in {re.sub(r'\s+', ' ', title)} ({year}), [PDF p. {page}]({url}#page={page})", f"  > {words}"]
    out += ["", "- [ ] Confirmed by owner"]
if bad:
    sys.exit(f"{bad} quotes are not on their page; nothing written")
(ROOT / "eval" / "overruled_proof.md").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
print("written")
