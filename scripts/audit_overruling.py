"""Work out, for every covered judgment that uses the word 'overrule', which cited cases it overrules and whose view that is.

Writes the `overrulings` table and the 'judgment_text' evidence rows (whole sentences about the cited case only).
Needs scripts/cache_text.py first. No LLM, no per-case exceptions. Replaces the older scan_overruling.py.
Usage: python scripts/audit_overruling.py            (LAW_DB=path to use another database file)
"""
from __future__ import annotations

import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cache_text import load  # noqa: E402
from stillstands import labels as L  # noqa: E402
from stillstands.db import connect  # noqa: E402
from stillstands.judgment import clean_pages, sentences_in  # noqa: E402
from stillstands.match import case_name, match_names  # noqa: E402
from stillstands.names import split_parties, tokens  # noqa: E402
from stillstands.opinions import COURT, DISSENT, UNCLEAR, Bench, bench_of, judge_at  # noqa: E402
from stillstands.overruling import _names, overruling_in  # noqa: E402
from stillstands.parties import GENERIC, _fold, word_counts  # noqa: E402

DB = os.getenv("LAW_DB", "data/law.db")
YEARS = range(2018, 2027)
_TABLE = re.compile(r"(?im)^\s*Case Law Reference\s*$")
COMMON = 40                 # a one-word name used by more cases than this must be written as a case: 'Arora (supra)'
_HEAD_END = re.compile(r"^\s*(?:[A-Z][A-Z .&/-]*JURISDICTION\b|The Judgments? of the Court|J\s?U\s?D\s?G\s?M\s?E\s?N\s?T\s*$|"
                       r"Judgment / Order of the Supreme Court)", re.M)


_OFFICE = {"state", "union", "government", "commissioner", "collector", "director", "deputy", "secretary", "assistant", "chief"}


def fragments(raws: set[str], df, strict: bool = False) -> list[str]:
    """Names to look for: the first two distinctive words of each party, or one word if it is rare or long enough.
    strict: no printed label backs the text up, so only the name a judge would use (the first party that is not the State)
    and no common single words."""
    out: list[str] = []
    for raw in raws:
        sides = split_parties(case_name(raw))
        if strict:
            first = tokens(sides[0])
            sides = sides[1:] if not first or first[0] in _OFFICE or not [w for w in first if _fold(w) not in GENERIC and len(w) > 2] else sides[:1]
        for s in sides:
            t = [w for w in tokens(s) if _fold(w) not in GENERIC and len(w) > 2 and not w.isdigit()]
            whole = [w for w in tokens(s) if not w.isdigit()]
            if t and len(whole) > 1 and whole[0] not in _OFFICE:
                out.append(" ".join(whole[:2]))                  # 'india cement', beside 'orissa cement'
            elif not t and len(whole) > 2 and whole[0] not in _OFFICE:
                out.append(" ".join(whole[:3]))                  # 'united india insurance'
            if not t:
                continue
            if len(t) > 1:
                out.append(" ".join(t[:2]))
            for w in t[:2]:
                rare = df(_fold(w)) <= COMMON and len(w) > 4
                if rare or not strict:
                    out.append(w if rare else w + "!")
    return list(dict.fromkeys(out))


def one_year(job: tuple[int, dict]) -> list[tuple]:
    year, links = job
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    df, texts, out = word_counts(con), load(year), []
    for citing, cited in links.items():
        d = texts.get(citing)
        labelled = {c for c, v in cited.items() if v["labels"]}
        if not d or not (labelled or any("overrul" in p.lower() for p in d["pages"])):
            continue
        pages = d["pages"]
        # Where the headnote stops. If the report prints no such line: its case table, or the last page with a label.
        last = max([p for v in cited.values() for *_, p in v["labels"]] + [min(20, len(pages))])
        head = (next((i for i, p in enumerate(pages, 1) if _HEAD_END.search(p)), 0)
                or next((i for i, p in enumerate(pages, 1) if _TABLE.search(p)), last))
        bench = bench_of(pages, head)
        sents = sentences_in(clean_pages(pages))
        hot = [i for i, s in enumerate(sents) if re.search(r"\boverrul", s.text, re.I)]
        frag: dict[str, set[str]] = defaultdict(set)      # a fragment shared by two cited cases cannot tell them apart
        for c, v in cited.items():
            for f in fragments(v["raws"], df):
                frag[f.rstrip("!")].add(c)
        for c, v in cited.items():
            names = [f for f in fragments(v["raws"], df, not v["labels"]) if len(frag[f.rstrip("!")]) == 1]
            # --- the judgment's own sentences ---
            found = []
            for i in hot if names else []:
                s = sents[i]
                if re.search(r"[–—-]\s*(?:\w+\s){0,2}overruled\s*\.?$", s.text):       # a printed label, not a sentence
                    continue
                for h in overruling_in(s.text, names, sents[i - 1].text if i else ""):
                    if len(h.sentence) > 1500 or not v["labels"] and (h.borrowed or not h.headed):
                        continue
                    who = judge_at(bench, pages, s.page, None, head) if s.page > head else None
                    if s.page <= head:
                        at = pages[s.page - 1].find(s.text[:25])
                        who = judge_at(bench, pages, s.page, at if at >= 0 else None, head)
                    found.append((h, s.page, who, bench.view(who)))
            # --- the printed labels ---
            views = []
            for raw, label_raw, page in v["labels"]:
                m = re.search(r"\s+".join(map(re.escape, raw.split()[:4])), pages[page - 1]) if raw.split() else None
                who = judge_at(bench, pages, page, m.start() if m else None, head)
                views.append((*bench.view(who), who, label_raw, page))
            if not views and not any(h.kind in ("SELF",) for h, *_ in found):
                out.append((citing, c, None, [(h, p) for h, p, *_ in found]))
                continue
            got = {x[0] for x in views} or {x[3][0] for x in found if x[0].kind == "SELF"}
            why = [x[1] for x in views] or [x[3][1] for x in found if x[0].kind == "SELF"]
            who_all = {x[2] for x in views if x[2]}
            if COURT in got:
                opinion, reason = COURT, next(w for w, g in zip(why, [x[0] for x in views] or [x[3][0] for x in found if x[0].kind == "SELF"]) if g == COURT)
            elif views and len(who_all) > 1 and (who_all >= bench.judges() or
                                                 bench.size and sum(bench.joined.get(j, 1) for j in who_all) * 2 > bench.size):
                n = sum(bench.joined.get(j, 1) for j in who_all)
                opinion, reason = COURT, f"the opinions of {n} of {bench.size or '?'} judges carry the same label ({', '.join(sorted(who_all))})"
            elif got == {DISSENT}:
                opinion, reason = DISSENT, why[0]
            else:
                opinion, reason = UNCLEAR, next(w for w, g in zip(why, [x[0] for x in views] or [x[3][0] for x in found if x[0].kind == "SELF"]) if g != DISSENT)
            # The sentence to show: from an opinion that counts the same way, the judgment itself before the headnote, last first.
            ok = [(h, p, who, vw) for h, p, who, vw in found if h.kind != "MENTION" and
                  (vw[0] == opinion or vw[0] == UNCLEAR and opinion == COURT and who in who_all)]
            reported = any(re.match(r"(?i)(?:stood|held)\b", x[3]) for x in views)
            order = {"SELF": 1, "REPORTED": 0 if reported else 2}
            ok.sort(key=lambda x: (x[3][0] != opinion, x[1] <= head, order[x[0].kind], x[0].kind == "REPORTED" and not x[0].by, len(x[0].sentence) > 700, -x[1]))
            h, p = (ok[0][0], ok[0][1]) if ok else (None, None)
            if h and h.by and set(tokens(h.by)) <= set(tokens(" ".join(v["raws"]))):
                h.by = None                                      # it named the overruled case itself
            if h and reported and h.kind == "SELF":
                h.kind = "REPORTED"                              # 'held overruled': the sentence quotes an earlier judgment
            partial = bool(h and h.partial) or any("partly" in L.canonical(x[3]) for x in views)
            by_id = None
            if h and h.kind == "REPORTED" and h.by:
                near = [x for x, w in cited.items() if x != c and _names([f for f in fragments(w["raws"], df) if len(frag[f.rstrip("!")]) == 1], h.by)]
                if len(near) == 1:
                    by_id = near[0]
                elif " v" in h.by:
                    r = match_names(con, *split_parties(h.by))
                    by_id = r.case_id
            out.append((citing, c, (opinion, reason, h.kind if h else "NOTED", int(partial), h.sentence if h else None, p, by_id, h.by if h else None),
                        [(h2, p2) for h2, p2, *_ in found]))
    return out


def trace_quotes(con) -> int:
    """The same overruling sentence in several judgments: the earliest one said it, the later ones quote it.

    Which judgment overruled it is only named if the source is sure: its own report labels the case overruled and its text
    says so, or a later judgment says in words that it did. Otherwise 'noted as overruled in X' is all we say.
    """
    def key(s: str) -> str:
        s = re.sub(r"\[[^\]]*\]|\([^)]*\)|\bcorpn\b|\bcorporation\b|& ?anr|& ?ors|\bassn\b|\bassociation\b", " ", s.lower())
        return re.sub(r"[^a-z]", "", s)[:70]
    labelled = {(a, b) for a, b, l, r in con.execute(
        "SELECT citing_id, cited_id, label, label_raw FROM treatments WHERE evidence_type='case_law_cited' AND cited_id IS NOT NULL")
        if L.category(r or l) in (L.OVERRULED, L.PARTLY_OVERRULED)}
    rows = con.execute("SELECT o.citing_id, o.cited_id, o.sentence, o.kind, o.by_id FROM overrulings o JOIN cases c ON c.id=o.citing_id "
                       "WHERE o.sentence IS NOT NULL AND o.opinion='court' ORDER BY c.decision_date, c.year").fetchall()
    named = defaultdict(set)
    for _, cited, _, kind, by in rows:
        if kind == "REPORTED" and by:
            named[cited].add(by)
    first: dict[tuple[str, str], str] = {}
    n = 0
    for citing, cited, s, kind, by in rows:
        source = first.setdefault((cited, key(s)), citing)
        if source == citing or by:
            continue
        who = source if (source, cited) in labelled else next(iter(named[cited])) if len(named[cited]) == 1 else None
        n += con.execute("UPDATE overrulings SET kind='REPORTED', by_id=? WHERE citing_id=? AND cited_id=?", (who, citing, cited)).rowcount
    # The source itself only quotes when a later judgment names someone else and its own report has no label.
    for (cited, _), source in first.items():
        if (source, cited) not in labelled and len(named[cited]) == 1 and source not in named[cited]:
            con.execute("UPDATE overrulings SET kind='REPORTED', by_id=? WHERE citing_id=? AND cited_id=? AND by_id IS NULL",
                        (next(iter(named[cited])), source, cited))
    return n


def main() -> None:
    con = connect(DB)
    by_year: dict[int, dict] = {y: defaultdict(lambda: defaultdict(lambda: {"raws": set(), "labels": []})) for y in YEARS}
    raw_of: dict[tuple[str, str], str] = {}
    for y, citing, cited, raw, label, label_raw, page in con.execute(
            "SELECT c.tar_year, t.citing_id, t.cited_id, t.cited_raw, t.label, t.label_raw, t.page FROM treatments t JOIN cases c ON c.id=t.citing_id "
            "WHERE t.evidence_type='case_law_cited' AND t.cited_id IS NOT NULL AND t.cited_id != t.citing_id").fetchall():
        v = by_year[y][citing][cited]
        v["raws"].add(raw)
        raw_of.setdefault((citing, cited), raw)
        if L.category(label_raw or label) in (L.OVERRULED, L.PARTLY_OVERRULED):
            v["labels"].append((raw, label_raw, page))
    jobs = [(y, {k: {c: dict(x) for c, x in v.items()} for k, v in d.items()}) for y, d in by_year.items()]
    con.execute("DELETE FROM overrulings")
    con.execute("DELETE FROM treatments WHERE evidence_type='judgment_text'")
    con.commit()
    n = Counter()
    with ProcessPoolExecutor(5) as pool:
        for rows in pool.map(one_year, jobs):
            for citing, cited, row, sentences in rows:
                if row:
                    con.execute("INSERT INTO overrulings(citing_id, cited_id, opinion, opinion_why, kind, partial, sentence, page, by_id, by_text)"
                                " VALUES (?,?,?,?,?,?,?,?,?,?)", (citing, cited, *row))
                    n[f"{row[0]} {row[2]}"] += 1
                for h, page in sentences:
                    label = "overruled" if h.kind == "SELF" else "overruling mentioned"
                    con.execute("INSERT INTO treatments(citing_id, cited_id, cited_raw, label, label_raw, page, evidence_text, evidence_type)"
                                " VALUES (?,?,?,?,?,?,?,'judgment_text')",
                                (citing, cited, raw_of[citing, cited], label,
                                 "judgment text: " + {"SELF": "holding", "REPORTED": "reported", "MENTION": "mention"}[h.kind], page, h.sentence))
                    n["sentence " + h.kind] += 1
    n["quotes traced to an earlier judgment"] = trace_quotes(con)
    con.commit()
    print(dict(n))


if __name__ == "__main__":
    main()
