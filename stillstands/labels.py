"""Map printed treatment labels to categories.  FROZEN: owner signed off at the Phase 1 gate.

The UI always shows the label exactly as printed. The category only decides severity and
which Treatment status a case gets. Only OVERRULED is ever described as 'overruled'.
"""
from __future__ import annotations

import re

OVERRULED = "OVERRULED"
PARTLY_OVERRULED = "PARTLY_OVERRULED"
DOUBTED = "DOUBTED"
NEGATIVE = "NEGATIVE"      # negative but not 'overruled': shown with its exact label
CAUTION = "CAUTION"        # limits or reopens the case without saying it is wrong
POSITIVE = "POSITIVE"
NEUTRAL = "NEUTRAL"

# Spelling fixes applied before lookup (typos seen in the reports).
FIXES = {
    "dsitinguished": "distinguished", "distinguised": "distinguished", "referred on": "referred to",
    "referred": "referred to", "relied upon": "relied on", "held, not good law": "held not good law",
    "partially overruled": "partly overruled", "held overruled": "overruled",
    "overruled to an extent": "partly overruled", "overruled to that extent": "partly overruled",
    "stood overruled": "overruled", "stands overruled": "overruled", "stand overruled": "overruled",
    "expressly overruled": "overruled", "specifically overruled": "overruled", "stood partly overruled": "partly overruled", "requires reconsideration": "requires to be reconsidered",
    "held approved": "approved",
    "relied to": "relied on", "relied": "relied on", "followed on": "followed",
    "held per in curium": "held per incuriam", "held per in curiam": "held per incuriam",
    "held distinguished": "distinguished", "not applicable": "held not applicable",
    "partly held inapplicable": "held partly inapplicable",
}

CATEGORY = {
    # overruled
    "overruled": OVERRULED,
    "partly overruled": PARTLY_OVERRULED,
    # doubted
    "doubted": DOUBTED, "requires to be reconsidered": DOUBTED, "to be revisited": DOUBTED,
    "doubted on limited aspect": DOUBTED, "referred to larger bench": DOUBTED,
    # negative, exact label shown
    "per incuriam": NEGATIVE, "held per incuriam": NEGATIVE, "held not correct law": NEGATIVE,
    "not approved": NEGATIVE, "disapproved": NEGATIVE, "held not good law": NEGATIVE,
    "bad in law": NEGATIVE, "held, erroneous": NEGATIVE, "held erroneous": NEGATIVE,
    "not followed": NEGATIVE, "dissented from": NEGATIVE,
    "not correct law": NEGATIVE, "not good law": NEGATIVE, "held incorrect law": NEGATIVE,
    "held not correct view": NEGATIVE, "held not correct": NEGATIVE, "held incorrect view": NEGATIVE,
    "not the correct position in law": NEGATIVE, "partly incorrect": NEGATIVE,
    "partly disapproved": NEGATIVE, "held, erroneous to an extent": NEGATIVE,
    "recalled": NEGATIVE,
    # caution
    "reconsidered": CAUTION, "held not binding": CAUTION,
    "not a binding precedent": CAUTION, "corrected to an extent": CAUTION,
    "modified and clarified to an extent": CAUTION, "minority view held correct": CAUTION,
    "modified": CAUTION, "reversed": CAUTION, "set aside": CAUTION,
    "held not a binding precedent": CAUTION, "partly affirmed": CAUTION, "not affirmed": CAUTION,
    "partly approved": CAUTION, "partly concurred": CAUTION,
    # positive
    "relied on": POSITIVE, "followed": POSITIVE, "approved": POSITIVE, "affirmed": POSITIVE,
    "impliedly affirmed": POSITIVE, "held good law": POSITIVE, "held correct law": POSITIVE,
    "correct law": POSITIVE, "explained and relied on": POSITIVE, "clarified and relied on": POSITIVE,
    "concurred": POSITIVE, "held not per incuriam": POSITIVE,
    "applied": POSITIVE, "upheld": POSITIVE,
    # neutral
    "referred to": NEUTRAL, "distinguished": NEUTRAL, "held inapplicable": NEUTRAL,
    "held applicable": NEUTRAL, "held not applicable": NEUTRAL, "inapplicable": NEUTRAL,
    "distinguished and held inapplicable": NEUTRAL, "clarified": NEUTRAL, "explained": NEUTRAL,
    "discussed": NEUTRAL, "considered": NEUTRAL, "cited": NEUTRAL, "unlabelled": NEUTRAL,
    "held partly inapplicable": NEUTRAL, "partly applicable": NEUTRAL, "held prospectively applicable": NEUTRAL,
    "need not be overruled": NEUTRAL,
}

NEGATIVE_CATEGORIES = (OVERRULED, PARTLY_OVERRULED, DOUBTED, NEGATIVE)
SEVERITY = {OVERRULED: 0, PARTLY_OVERRULED: 1, DOUBTED: 2, NEGATIVE: 3, CAUTION: 4,
            POSITIVE: 5, NEUTRAL: 6}

# First words a printed label can start with. Used to recognise labels in old-format
# headnotes, where there is no heading to tell a case list from headnote prose.
LABEL_STEMS = re.compile(
    r"^(?:referred|relied|followed|distinguish|distinguis|dsitinguish|overrul|partly|partially|"
    r"approved|affirmed|impliedly|doubted|explained|clarified|held|per incuriam|reconsidered|"
    r"requires|disapproved|not\b|discussed|considered|cited|applied|inapplicable|modified|"
    r"reversed|upheld|set aside|recalled|corrected|concurred|bad in law|correct law|"
    r"stood overruled|stands? overruled|expressly|specifically|stood partly|minority|need not|to be revisited|dissented)",
    re.I,
)


def canonical(label: str) -> str:
    s = re.sub(r"\s+", " ", (label or "").strip().lower()).rstrip(".")
    s = re.sub(r"\s*\(.*\)$", "", s)          # drop a printed qualifier: 'held not good law (insofar ...)'
    return FIXES.get(s, s)


def category(label: str) -> str:
    """Category for a printed label. Unknown labels are CAUTION, so a person looks at them."""
    return CATEGORY.get(canonical(label), CAUTION)
