"""Generate eval/citations.jsonl: 40 citations written the way a draft would write them.

15 real (no negative label found), 10 noted as overruled, 8 made up, 7 altered.
15 rows (stratified, seeded) are marked "heldout". They were scored before and after a matcher fix: not a blind test.
Every row has owner_checked=false until the owner checks the label by hand.
Usage: python scripts/make_eval.py
"""
from __future__ import annotations

import json
import os
import random
import re
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from stillstands import labels as L  # noqa: E402

SEED = 20261224
rng = random.Random(SEED)
con = sqlite3.connect("data/law.db")
con.row_factory = sqlite3.Row


def pretty(name: str) -> str:
    """'STATE OF U.P. & ORS.' -> 'State of U.P.' : how drafts usually write party names."""
    n = re.sub(r"[\s,]*(?:&|AND)\s+(?:ORS|ANR|OTHERS|ANOTHER)\.?[\s,.]*(?:ETC\.?\s*)*$", "", name.strip(), flags=re.I)
    n = re.sub(r"[\s,]+ETC\.?(\s+ETC\.?)*\s*$", "", n, flags=re.I).strip(" ,")
    words = []
    for w in n.split():
        if re.fullmatch(r"(?:[A-Z]\.){1,4}[A-Z]?\.?", w):
            words.append(w)                      # initials: U.P., P.M.
        elif w.lower() in {"of", "and", "the", "for", "in"} and words:
            words.append(w.lower())
        else:
            words.append(w[:1].upper() + w[1:].lower())
    return " ".join(words)


def scc_of(case_id: str) -> str | None:
    r = con.execute("SELECT key FROM aliases WHERE case_id=? AND kind='SCC' ORDER BY seen DESC LIMIT 1",
                    (case_id,)).fetchone()
    return r[0] if r else None


def scr_short(citation: str) -> str:
    return citation.replace("S.C.R.", "SCR").replace("SUPP.", "Supp.")


def negative_ids() -> set[str]:
    out = set()
    for cid, lab in con.execute("SELECT cited_id, COALESCE(label_raw, label) FROM treatments WHERE cited_id IS NOT NULL"):
        if L.category(lab) in L.NEGATIVE_CATEGORIES or L.category(lab) == L.CAUTION:
            out.add(cid)
    return out


def main() -> None:
    if os.path.exists("eval/citations.jsonl"):
        # The rows depend on the database contents, so a rebuild gives a DIFFERENT set (and different
        # held-out rows). The committed file is the eval set; row e34 was replaced by hand.
        sys.exit("eval/citations.jsonl exists. Not overwriting the eval set.")
    rows: list[dict] = []
    neg = negative_ids()
    usable = [r for r in con.execute(
        "SELECT id, petitioner, respondent, citation, year FROM cases WHERE petitioner != '' AND "
        "respondent != '' AND length(pet_norm) > 3 AND length(res_norm) > 3 AND year BETWEEN 1960 AND 2022")]

    # 15 real: 5 with SCC (via alias), 5 with SCR, 5 with names + year only.
    pool = [r for r in usable if r["id"] not in neg]
    rng.shuffle(pool)
    with_scc = [r for r in pool if scc_of(r["id"])][:5]
    taken = {r["id"] for r in with_scc}
    rest = [r for r in pool if r["id"] not in taken]
    for r in with_scc:
        rows.append(dict(kind="real", style="scc", case_id=r["id"],
                         citation=f"{pretty(r['petitioner'])} v. {pretty(r['respondent'])}, {scc_of(r['id'])}"))
    for r in rest[:5]:
        rows.append(dict(kind="real", style="scr", case_id=r["id"],
                         citation=f"{pretty(r['petitioner'])} v. {pretty(r['respondent'])} {scr_short(r['citation'])}"))
    for r in rest[5:10]:
        rows.append(dict(kind="real", style="names_year", case_id=r["id"],
                         citation=f"{pretty(r['petitioner'])} v. {pretty(r['respondent'])} ({r['year']})"))

    # 10 noted as overruled: distinct SC cases with a printed 'overruled' label, newest first.
    over = con.execute(
        "SELECT DISTINCT t.cited_id, c.petitioner, c.respondent, c.citation, c.year FROM treatments t "
        "JOIN cases c ON c.id=t.cited_id WHERE t.evidence_type='case_law_cited' AND t.label='overruled' "
        "AND c.petitioner != '' AND c.respondent != '' ORDER BY t.cited_id").fetchall()
    over = list(over)
    rng.shuffle(over)
    for i, r in enumerate(over[:10]):
        scc = scc_of(r["cited_id"])
        cite = scc if (i % 2 == 0 and scc) else scr_short(r["citation"])
        rows.append(dict(kind="overruled", style="scc" if cite == scc else "scr", case_id=r["cited_id"],
                         citation=f"{pretty(r['petitioner'])} v. {pretty(r['respondent'])}, {cite}"))

    # 8 made up. Plausible-looking, checked below to be absent from the index and from every
    # Case Law Cited list we parsed. Absence from our data does not prove a case never existed:
    # the owner checks these by hand.
    made_up = [
        "Zorblatt Industries v. Quixotic Holdings (2019) 4 SCC 913",
        "Harvinder Pal Malhotra v. Union Territory of Lakshadweep (2017) 12 SCC 808",
        "Vasundhara Agro Exports Pvt. Ltd. v. Commissioner of Customs, Tuticorin (2021) 6 SCC 977",
        "Mrinalini Deshpande v. State of Goa [2016] 9 SCR 1187",
        "Kalyanpur Cooperative Housing Society v. Rameshwar Tiwari (2015) 11 SCC 699",
        "Aurobindo Textile Mills v. Employees' State Insurance Corporation (2012) 7 SCC 914",
        "Sheikh Imtiaz Qadri v. National Investigation Agency (2022) 3 SCC 1015",
        "Deepanjali Rathore v. Bar Council of Rajasthan, 2020 SCC OnLine SC 1777",
    ]
    for c in made_up:
        rows.append(dict(kind="made_up", style="fabricated", case_id=None, citation=c))

    # 7 altered from real cases not used above.
    alt_pool = [r for r in rest[10:] if scc_of(r["id"])]
    a = alt_pool[:12]
    rows += [
        dict(kind="altered", style="wrong_year", case_id=None, source_case=a[0]["id"],
             citation=f"{pretty(a[0]['petitioner'])} v. {pretty(a[0]['respondent'])} ({a[0]['year'] + 9})"),
        dict(kind="altered", style="wrong_year", case_id=None, source_case=a[1]["id"],
             citation=f"{pretty(a[1]['petitioner'])} v. {pretty(a[1]['respondent'])} ({a[1]['year'] - 11})"),
        dict(kind="altered", style="real_cite_wrong_names", case_id=None, source_case=a[2]["id"],
             citation=f"Prakash Chandra Joshi v. Municipal Board, Almora, {scc_of(a[2]['id'])}"),
        dict(kind="altered", style="real_cite_wrong_names", case_id=None, source_case=a[3]["id"],
             citation=f"Nirmala Venkatesan v. Life Insurance Corporation of India, {scc_of(a[3]['id'])}"),
        dict(kind="altered", style="one_side_invented", case_id=None, source_case=a[4]["id"],
             citation=f"{pretty(a[4]['petitioner'])} v. Kumbakonam Silk Weavers Union ({a[4]['year']})"),
        dict(kind="altered", style="parties_from_two_cases", case_id=None,
             source_case=f"{a[5]['id']}+{a[6]['id']}",
             citation=f"{pretty(a[5]['petitioner'])} v. {pretty(a[6]['respondent'])} ({a[5]['year']})"),
        dict(kind="altered", style="parties_from_two_cases", case_id=None,
             source_case=f"{a[7]['id']}+{a[8]['id']}",
             citation=f"{pretty(a[7]['petitioner'])} v. {pretty(a[8]['respondent'])} ({a[7]['year']})"),
    ]

    # Hold out 15, stratified: 5 real, 4 overruled, 3 made up, 3 altered.
    quota = {"real": 5, "overruled": 4, "made_up": 3, "altered": 3}
    for kind, n in quota.items():
        idx = [i for i, r in enumerate(rows) if r["kind"] == kind]
        for i in rng.sample(idx, n):
            rows[i]["split"] = "heldout"
    for i, r in enumerate(rows):
        r.setdefault("split", "dev")
        r["id"] = f"e{i + 1:02d}"
        r["expect_match"] = "MATCHED" if r["kind"] in ("real", "overruled") else "NOT_MATCHED"
        r["expect_treatment"] = {"real": "NOT_NEGATIVE", "overruled": "OVERRULED_NOTED"}.get(r["kind"])
        r["owner_checked"] = False

    # Sanity: made-up names absent from index and cited lists (else flag for the owner).
    from stillstands.match import match_citation
    for r in rows:
        if r["kind"] == "made_up":
            m = match_citation(con, r["citation"])
            r["note"] = "" if m.status == "NOT_FOUND" else f"WARNING: our matcher says {m.status}: {m.reason}"

    os.makedirs("eval", exist_ok=True)
    with open("eval/citations.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps({k: r.get(k) for k in (
                "id", "split", "kind", "style", "citation", "case_id", "source_case", "expect_match",
                "expect_treatment", "owner_checked", "note")}, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} rows; heldout {sum(r['split'] == 'heldout' for r in rows)}; "
          f"overruled available {len(over)}")


if __name__ == "__main__":
    main()
