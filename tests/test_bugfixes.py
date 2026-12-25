"""One group of tests per bug found by the blind 20 and the proof check (25 Dec 2026). Written before the fixes."""
import pytest

from stillstands.caselaw import old_headnotes, parse_old_headnotes
from stillstands.match import match_citation
from test_match import con  # noqa: F401  (fixture)
from test_match import _add


def add_case(con, cid, pet, res, cite, year):
    from stillstands.names import norm
    con.execute("INSERT INTO cases(id, nc, title, petitioner, respondent, pet_norm, res_norm, citation, year, tar_year)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)", (cid, "", f"{pet} versus {res}", pet, res, norm(pet), norm(res), cite, year, year))
    con.execute("INSERT INTO cases_fts(cases_fts) VALUES ('rebuild')")


# --- 1. a real citation with a wrong opponent -----------------------------------------
@pytest.mark.parametrize("raw", [
    "Mohd. Ibrahim v. State of Gujarat (2009) 8 SCC 751",
    "Mohd. Ibrahim v. Union of India (2009) 8 SCC 751",
    "Rakesh Tiwari v. State of Bihar [2009] 13 SCR 1254",
    "Amit Kapoor v. Quixotic Traders (2012) 9 SCC 460",
])
def test_wrong_opponent_is_possible_not_matched(con, raw):
    r = match_citation(con, raw)
    assert r.status == "POSSIBLE" and r.case_id is None and len(r.candidates) == 1
    assert r.reason.startswith("This citation belongs to ") and "Your draft names " in r.reason
    assert "fake" not in r.reason.lower()


def test_wrong_opponent_is_a_high_finding(con):
    from stillstands.authority import check, findings
    from stillstands.contracts import Citation
    q = "Mohd. Ibrahim v. State of Gujarat (2009) 8 SCC 751"
    c = Citation(id="c1", quote=q, start=0, end=len(q), parties=["Mohd. Ibrahim", "State of Gujarat"])
    (f,) = findings(con, [check(con, c)])
    assert f.severity == "HIGH" and "Your draft names State of Gujarat" in f.reason and "MOHD. IBRAHIM" in f.reason
    assert "Connected cases can share a citation" in f.reason


@pytest.mark.parametrize("raw", [
    "Mohd Ibrahim & Ors. vs. State of Bihar and Anr. (2009) 8 SCC 751",
    "Mohd. Ibrahim v. Govt. of Bihar (2009) 8 SCC 751",
    "Ibrahim v. State (2009) 8 SCC 751",
    "Narasimha Rao v. State (CBI/SPE) [1998] 2 SCR 870",
    "State of Uttar Pradesh v. Synthetics and Chemicals Limited [1980] 2 SCR 531",
    "Synthetics & Chemicals v. State of UP [1980] 2 SCR 531",
    "Asian Resurfacing of Road Agency (P) Ltd. v. CBI [2018] 2 SCR 1045",
])
def test_normal_variants_still_match(con, raw):
    assert match_citation(con, raw).status == "MATCHED"


# --- 2. missed lists -------------------------------------------------------------------
def test_headnotes_longer_than_twenty_pages_are_read_to_the_end():
    pages = [[(100.0, "Prose about the Constitution.")]] * 26
    pages[25] = [(100.0, "Amit Kapoor v. Ramesh Chander (2012) 9 SCC 460 –\noverruled")]
    pages.append([(100.0, "CRIMINAL ORIGINAL JURISDICTION: Writ Petition No. 1 of 2016.")])
    pages.append([(100.0, "K K Ahuja v. V K Vora (2009) 10 SCC 48 – relied on.")])      # the judgment itself: not read
    (link,) = parse_old_headnotes(old_headnotes(pages))
    assert link.label == "overruled" and link.page == 26 and link.cited_raw.startswith("Amit Kapoor")


@pytest.mark.parametrize("label", ["Stood overruled", "stands overruled", "expressly overruled"])
def test_other_overruled_labels(label):
    (link,) = parse_old_headnotes(f"Va Tech Escher Wyass Flovel Ltd. v. MPSE Board & Another (2011) 13 SCC 261 – {label}.")
    assert link.label == "overruled" and link.label_raw == label


def test_list_followed_by_more_headnote_text_in_the_same_block():
    text = ("The view cannot stand, the seats being limited. [Para 127][1239-A-H] Adani Gas Ltd. v. Union of India (2019) 3 SCC 641 : "
            "2019 (2) SCALE 213- overruled. Voice of India v. Union of India (2010) 1 SCC 5 – referred to. "
            "1.4 After the recount, the petitioner has no case.")
    links = parse_old_headnotes(text)
    assert [(l.cited_raw, l.label) for l in links] == [
        ("Adani Gas Ltd. v. Union of India (2019) 3 SCC 641 : 2019 (2) SCALE 213", "overruled"),
        ("Voice of India v. Union of India (2010) 1 SCC 5", "referred to")]


# --- 3. long official titles --------------------------------------------------------------
def test_long_official_title_matches_the_usual_name(con):
    add_case(con, "2018_7_379_746", "NAVTEJ SINGH JOHAR & ORS.",
             "UNION OF INDIA THR. SECRETARY MINISTRY OF LAW AND JUSTICE", "[2018] 7 S.C.R. 379", 2018)
    add_case(con, "2001_1_1_9", "HIS HOLINESS KESHAVDAS BHARATI SRIPADAGALAVARU", "STATE OF KERALA", "[2001] 1 S.C.R. 1", 2001)
    for raw in ("Navtej Singh Johar v. Union of India (2018) 10 SCC 1", "Navtej Singh Johar v. UOI, 2018"):
        r = match_citation(con, raw)
        assert (r.status, r.case_id) == ("MATCHED", "2018_7_379_746"), r.reason
    assert match_citation(con, "Keshavdas Bharati v. State of Kerala (2001)").case_id == "2001_1_1_9"
    assert match_citation(con, "Navtej Singh Johar v. State of Kerala (2018) 10 SCC 1").status == "POSSIBLE"


def test_a_longer_name_in_the_draft_is_not_a_shorter_one_in_the_index(con):
    add_case(con, "2019_6_482_506", "NARENDER KUMAR", "UNION OF INDIA AND OTHERS", "[2019] 6 S.C.R. 482", 2019)
    assert match_citation(con, "Narendra Kumar Tiwari & Ors. v. Union of India (2018)").status != "MATCHED"


def test_a_number_inside_a_name_does_not_hide_the_opponent(con):
    add_case(con, "2016_1_1090_1114", "RE-INHUMAN CONDITIONS IN 1382 PRISONS", "STATE OF ASSAM", "[2016] 1 S.C.R. 1090", 2016)
    assert match_citation(con, "Re-Inhuman Conditions in 1382 Prisons v. Commissioner of Income Tax [2016] 1 SCR 1090").status == "POSSIBLE"
    assert match_citation(con, "Re-Inhuman Conditions in 1382 Prisons v. State of Assam [2016] 1 SCR 1090").status == "MATCHED"


def test_one_name_with_a_citation_must_fit_the_case(con):
    assert match_citation(con, "Mohd. Ibrahim, (2009) 8 SCC 751").status == "MATCHED"
    assert match_citation(con, "Rakesh Tiwari, (2009) 8 SCC 751").status == "POSSIBLE"
    assert match_citation(con, "(2009) 8 SCC 751").status == "MATCHED"


def test_same_parties_twice_prefers_exact_year_and_order_only_when_nothing_else_fits(con):
    add_case(con, "2024_8_1_2", "PAMDEV WORKS", "STATE OF WEST BENGAL", "[2024] 8 S.C.R. 1", 2024)
    add_case(con, "2025_1_1_2", "STATE OF WEST BENGAL", "PAMDEV WORKS", "[2025] 1 S.C.R. 1", 2025)
    assert match_citation(con, "State of West Bengal v. Pamdev Works (2025)").case_id == "2025_1_1_2"
    add_case(con, "2025_2_1_2", "STATE OF WEST BENGAL", "PAMDEV WORKS", "[2025] 2 S.C.R. 1", 2025)
    assert match_citation(con, "State of West Bengal v. Pamdev Works (2025)").status == "POSSIBLE"


# --- 4 to 7. who overruled what, in whole sentences ------------------------------------------
from stillstands.judgment import split_sentences  # noqa: E402
from stillstands.opinions import COURT, DISSENT, UNCLEAR, bench_of, judge_at  # noqa: E402
from stillstands.overruling import overruling_in  # noqa: E402


def said(text, names):
    return [(h.kind, h.by, h.partial) for h in overruling_in(text, names)]


def test_overruling_words_must_be_about_the_cited_case():
    text = ("Shayara Bano (supra) explains manifest arbitrariness. The judgments in Sowmithri Vishnu (supra) and V. Revathi (supra) "
            "stand overruled.")
    assert said(text, ["shayara bano"]) == []
    assert said(text, ["sowmithri vishnu"]) == [("SELF", None, False)] == said(text, ["revathi"])
    assert said("We overrule the decision in Jaswant Singh Gill (supra), which had followed Ramesh Chandra (supra).",
                ["jaswant singh gill"])[0][0] == "SELF"
    assert said("The decision in Garware (supra), which relied on Vidya Drolia (supra), is overruled.", ["vidya drolia"]) == []


def test_arguments_and_negations_are_not_holdings():
    for t in ("Counsel submits that Amit Kapoor (supra) should be overruled.", "Amit Kapoor (supra) need not be overruled.",
              "Whether Amit Kapoor (supra) is overruled is the question before us.", "Amit Kapoor (supra) is not overruled."):
        assert not [h for h in overruling_in(t, ["amit kapoor"]) if h.kind == "SELF"], t


def test_reported_overruling_names_the_other_judgment():
    (h,) = overruling_in("The judgment in S.L. Arora (supra) has since been overruled by a three-Judge Bench of this Court in the case of "
                         "Hyder Consulting (UK) Ltd. (supra).", ["arora"])
    assert h.kind == "REPORTED" and h.by.startswith("Hyder Consulting")
    (h,) = overruling_in("In Mayavti Trading (supra) this Court overruled Antique Art Exports (supra).", ["antique art"])
    assert h.kind == "REPORTED" and h.by.startswith("Mayavti Trading")


def test_partial_overruling_is_seen():
    assert said("The decisions in Orissa Cement (supra) and P Kannadasan (supra) are overruled to the extent of the observations made in the "
                "present case.", ["kannadasan"]) == [("SELF", None, True)]
    assert said("We would, therefore, respectfully overrule the contrary observations and ratio recorded in paragraphs 29 and 30 in Swarn "
                "Rekha Cokes and Coals Pvt. Ltd. (supra) in light of the legal position explained above.", ["swarn rekha"]) == [("SELF", None, True)]


def test_whole_sentences_are_quoted():
    s = ("Resultantly, the decision rendered in Pune Municipal Corpn. v. Harakchand Misirimal Solanki, (2014) 3 SCC 183 is hereby overruled "
         "and all other decisions in which Pune Municipal Corpn. has been followed, are also overruled.")
    assert split_sentences("We have heard counsel. " + s + " The appeal is allowed.")[1] == s


def test_opinions_are_told_apart():
    head = ("[K. M. JOSEPH, AJAY RASTOGI, ANIRUDDHA BOSE,\nHRISHIKESH ROY AND C. T. RAVIKUMAR, JJ.]\n"
            "per K. M. JOSEPH, J. (for himself and ANIRUDDHA BOSE, J.) 1.1. An agreement\nper C. T. RAVIKUMAR, J. (concurring) 1. Text\n"
            "per HRISHIKESH ROY, J. (dissenting) 1. Hyundai - overruled.")
    b = bench_of([head], 1)
    assert b.size == 5
    assert b.view(judge_at(b, [head], 1, head.find("Hyundai"), 1))[0] == DISSENT
    assert b.view("joseph")[0] == COURT and b.view("ravikumar")[0] == COURT
    # Separate opinions the report does not explain: never a guess.
    b = bench_of(["[A. SIKRI, D. Y. CHANDRACHUD AND ASHOK BHUSHAN, JJ.]\nPer A. SIKRI, J.: 1. Text\nPer D. Y. CHANDRACHUD, J.: 1. Text"], 1)
    assert b.view("chandrachud")[0] == UNCLEAR


def _overruling(con, citing, cited, **k):
    row = dict(opinion="court", opinion_why="one opinion", kind="SELF", partial=0, sentence=None, page=None, by_id=None, by_text=None) | k
    con.execute("INSERT INTO overrulings(citing_id, cited_id, opinion, opinion_why, kind, partial, sentence, page, by_id, by_text)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)", (citing, cited, *row.values()))


def test_a_dissent_is_a_caution_not_an_overruling(con):
    from stillstands.treatment import get_treatment
    _add(con, "2024_3_462_584", "2012_7_988_1010", "overruled")
    _overruling(con, "2024_3_462_584", "2012_7_988_1010", opinion="dissent")
    t = get_treatment(con, "2012_7_988_1010")
    assert t.status == "CAUTION_NOTED" and t.overruling_case is None
    assert t.summary.startswith("A dissenting judge would have overruled this, in SITA SOREN")


def test_unclear_opinion_is_a_caution_and_says_so(con):
    from stillstands.treatment import get_treatment
    _add(con, "2024_3_462_584", "2012_7_988_1010", "overruled")
    for setup in (lambda: None, lambda: _overruling(con, "2024_3_462_584", "2012_7_988_1010", opinion="unclear")):
        setup()
        t = get_treatment(con, "2012_7_988_1010")
        assert t.status == "CAUTION_NOTED" and "the report doesn't show whether this is the Court's view" in t.summary


def test_reported_overruling_names_the_right_case(con):
    from stillstands.treatment import get_treatment
    _add(con, "2024_3_462_584", "2009_13_1254_1264", "held overruled")
    _overruling(con, "2024_3_462_584", "2009_13_1254_1264", kind="REPORTED", by_id="2012_7_988_1010", page=8, sentence="It was overruled in Amit Kapoor.")
    t = get_treatment(con, "2009_13_1254_1264")
    assert t.status == "OVERRULED_NOTED" and t.overruling_case == "2012_7_988_1010"
    assert t.summary.startswith("Overruled by AMIT KAPOOR versus RAMESH CHANDER & ANR. (2012), as SITA SOREN versus UNION OF INDIA (2024) records")


def test_partial_overruling_says_in_part(con):
    from stillstands.treatment import get_treatment
    _add(con, "2024_3_462_584", "2012_7_988_1010", "overruled")
    _overruling(con, "2024_3_462_584", "2012_7_988_1010", partial=1, page=32, sentence="We overrule paragraphs 29 and 30 in Amit Kapoor (supra).")
    t = get_treatment(con, "2012_7_988_1010")
    assert t.summary.startswith("Noted as overruled in part in SITA SOREN") and "paragraphs 29 and 30" in t.summary


def test_only_the_list_being_overruled_counts():
    s = ("Raja Ram Pal (supra) allows review of illegality and hence the decisions in Mohd Syed Siddiqui (supra) and Yogendra Kumar (supra) "
         "do not lay down the correct position in law and are overruled.")
    assert said(s, ["raja ram"]) == [] and said(s, ["yogendra"])[0][0] == "SELF"
    for t in ("Until K. Manjusree (supra) is overruled by a larger Bench, we shall be guided by it.",
              "Assuming that Ismail Faruqui (supra) is overruled, it still binds the parties."):
        assert not [h for h in overruling_in(t, ["manjusree", "ismail faruqui"]) if h.kind == "SELF"], t


def test_a_quoted_overruling_is_reported_not_done_here():
    assert said("29.3. Contrary view in Surya Dev Rai (supra) is overruled.”", ["surya dev"])[0][0] == "REPORTED"


def test_the_same_means_the_case_the_sentence_is_about():
    s = ("The judgment of the Gujarat High Court in Sunilbhai Kothari (supra) runs contrary to the ratio of Sushila Aggarwal (supra) and thus, "
         "the same stands impliedly overruled.")
    assert said(s, ["sushila aggarwal"]) == []
    s = "Therefore, to the extent that the judgments in Amrutbhai Patel (supra) and Athul Rao (supra) have held to the contrary, they stand overruled."
    assert said(s, ["amrutbhai"]) == [("SELF", None, True)] == said(s, ["athul rao"])


def test_joined_judges_are_counted_with_initials():
    b = bench_of(["[D Y CHANDRACHUD, CJI, SANJIV KHANNA, SURYA KANT, J B PARDIWALA, D DATTA, M MISRA AND S C SHARMA, JJ.]\n"
                  "Held [per D Y Chandrachud, CJI (for himself, Sanjiv Khanna, \nJ.B. Pardiwala and Manoj Misra, JJ.)]: 1. Text\n"
                  "[per Surya Kant, J.]: 1. Text"], 1)
    assert (b.size, b.joined["chandrachud"]) == (7, 4) and b.view("chandrachud")[0] == COURT and b.view("kant")[0] == UNCLEAR


def test_prose_about_jurisdiction_does_not_end_the_headnotes():
    from stillstands.caselaw import old_headnotes, parse_old_headnotes
    page1 = [(100, "not have jurisdiction to adjudicate the dispute. The will of the\nparties as to the scope")]
    page2 = [(100, "N. Radhakrishnan v. Maestro Engineers and Others, (2010)\n1 SCC 72: [2009] 15 SCR 371 – overruled\n"),
             (200, "Kantilal Pandor v. State of Gujarat (2013) 8 SCC 781 – Partly Overruled.\n"),
             (300, "CIVIL APPELLATE JURISDICTION : Civil Appeal No. 1"), (400, "Prem v. Raj (2001) 1 SCC 1 – overruled.")]
    links = parse_old_headnotes(old_headnotes([page1, page2]))
    assert [(l.cited_raw[:8], l.label) for l in links] == [("N. Radha", "overruled"), ("Kantilal", "partly overruled")]


def test_a_list_overruled_for_what_it_lays_down_is_partial():
    s = ("Likewise, the decision in Salauddin v. State of Maharashtra and subsequent decisions (including K.L. Verma v. State & Anr; Nirmal Jeet "
         "Kaur v. State of M.P. & Anr) which lay down such restrictive conditions are hereby overruled.")
    assert said(s, ["nirmal jeet"]) == [("SELF", None, True)]


def test_the_said_view_is_shown_with_the_sentence_it_refers_to(con):
    from stillstands.treatment import get_treatment
    _add(con, "2024_3_462_584", "2012_7_988_1010", "overruled")
    _overruling(con, "2024_3_462_584", "2012_7_988_1010", page=6, sentence="Amit Kapoor (supra) is wrong. The said view is accordingly overruled.")
    assert '"Amit Kapoor (supra) is wrong. The said view is accordingly overruled."' in get_treatment(con, "2012_7_988_1010").summary


def test_a_bare_state_that_names_another_place_is_not_any_state():
    from stillstands.parties import AGREE, UNSURE, compare, side
    df = lambda t: 5  # noqa: E731
    mp = side("STATE OF MADHYA PRADESH")
    assert compare(side("The State"), mp, df) == AGREE
    assert compare(side("The State through the Secretary"), mp, df) == AGREE
    assert compare(side("The State through the Land Acquisition Officer, Jamnagar"), mp, df) == UNSURE
    assert compare(side("The State"), side("UNION OF INDIA"), df) == UNSURE


def test_an_initial_v_is_not_versus():
    from stillstands.names import split_parties
    assert split_parties("P. V. NIDHISH & ORS. v. CONTROLLER OF STORES") == ("P. V. NIDHISH & ORS.", "CONTROLLER OF STORES")
    assert split_parties("Kumar V. Reddy v. State of Goa") == ("Kumar V. Reddy", "State of Goa")
    assert split_parties("P. V. Rao versus K. V. Shah") == ("P. V. Rao", "K. V. Shah")
    assert split_parties("ASHOK V. STATE") == ("ASHOK", "STATE") and split_parties("P.V. Rao v. K. V. Shah") == ("P.V. Rao", "K. V. Shah")


def test_wrong_opponent_with_an_initial_v(con):
    r = match_citation(con, "P. V. Nidhish & Ors. v. Ramesh Chander, [2012] 7 SCR 988")
    assert r.status == "POSSIBLE" and "Your draft names P. V. Nidhish & Ors." in r.reason


def test_state_in_brackets_and_a_place_only_the_index_prints():
    from stillstands.parties import AGREE, DIFFERS, UNSURE, compare, side
    df = lambda t: 5  # noqa: E731
    assert compare(side("THE STATE (NCT OF DELHI) & ANR"), side("GOVT. OF KERALA AND ANR."), df) == DIFFERS
    assert compare(side("State (NCT of Delhi)"), side("THE STATE OF DELHI"), df) == AGREE
    assert compare(side("State of Goa"), side("STATE REPRESENTED BY INSPECTOR OF POLICE, VELLORE DISTRICT"), df) == UNSURE
    assert compare(side("State of Goa"), side("STATE"), df) == AGREE


def test_reader_does_not_split_at_an_initial():
    from stillstands.reader import find_citations
    (c,) = find_citations("Reliance is placed on Kumar V. Reddy v. State of Goa, (2012) 3 SCC 4.")
    assert [p.split("on ")[-1] for p in c.parties] == ["Kumar V. Reddy", "State of Goa"]


def test_unclear_case_is_a_caution_even_if_the_same_report_says_not_correct_law(con):
    from stillstands.authority import findings
    from stillstands.contracts import Citation, CitationCheck, Match
    from stillstands.treatment import get_treatment
    _add(con, "2024_3_462_584", "2012_7_988_1010", "overruled")
    _add(con, "2024_3_462_584", "2012_7_988_1010", "not correct law")
    _overruling(con, "2024_3_462_584", "2012_7_988_1010", opinion="unclear", kind="SELF", page=9, sentence="Amit Kapoor is overruled.")
    t = get_treatment(con, "2012_7_988_1010")
    assert t.status == "CAUTION_NOTED" and t.overruling_case is None
    assert t.summary.startswith("Marked overruled in SITA SOREN versus UNION OF INDIA (2024), p. 10, but the report doesn't show whether this is "
                                "the Court's view.")
    assert "not correct law" in t.summary                            # the other label is still shown, with the same doubt
    q = "Amit Kapoor v. Ramesh Chander"
    f = findings(con, [CitationCheck(citation=Citation(id="c1", quote=q, start=0, end=len(q), parties=q.split(" v. ")),
                                     match=Match(status="MATCHED", case_id="2012_7_988_1010", reason="r"), case_title="A", treatment=t)])
    assert [(x.severity, x.title) for x in f if x.id.endswith("treatment")] == [("CHECK", "Marked overruled, but we can't tell if it's the Court's view")]
