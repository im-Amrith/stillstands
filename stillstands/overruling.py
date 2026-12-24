"""Does this sentence overrule THIS case, or report that another judgment did?

The case must be what is overruled: named before 'is overruled', or after 'we overrule'. A sentence that only mentions the
case near such words does not count. Whole sentences, verbatim.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .bodytext import _name_re
from .judgment import split_sentences

_WORD = re.compile(r"\boverrul(?:e|ed|es|ing)\b", re.I)
# Not a holding: arguments, questions, possibilities, negations.
_NOT_HELD = re.compile(r"\b(?:ought to|until|unless|till|assuming|once|should|would (?:have|be)|whether|why|if|submi\w+|contend\w*|contention|argu(?:e|es|ed|ment|ments)|urged|counsel|"
                       r"prayer|doubt\w*|request\w*|must be|may be|can be|could|liable to be|deserves?|seeks?|sought)\b", re.I)
_NEGATED = re.compile(r"\b(?:not|never|cannot|no need to|nor|without|neither)\s+(?:\w+\s+){0,3}$", re.I)
_PASSIVE = re.compile(r"\b(?P<aux>is|are|stands?|stood|was|were|been|hereby)\s+(?:(?:hereby|also|thus|therefore|accordingly|expressly|"
                      r"specifically|partly|partially|impliedly|since|now|to that extent|,)\s*){0,3}$", re.I)
_PAST = re.compile(r"\b(?:has|have|had)\s+(?:\w+\s+){0,3}been\b|\b(?:was|were|stood)\s+(?:\w+\s+){0,2}$", re.I)
_WE = re.compile(r"\b(?:we|I)\b[^.;]{0,90}$|\b(?:therefore|accordingly|thus|hereby),?\s*$", re.I)
_BY = re.compile(r"^\s*(?:[,\w\s-]{0,90}?)\b(?:by|in|vide)\s+(?:(?!us\b|this (?:judgment|case|reference|decision)\b)(?P<rest>.{3,260}))", re.I | re.S)
_BY_US = re.compile(r"^\s*(?:\w+\s+){0,3}(?:by us|by this (?:Bench|judgment)|in this (?:judgment|case))\b", re.I)
_CASE = re.compile(r"(?P<name>[A-Z][\w.&'’-]*(?:\s+(?:[A-Z(][\w.&'’()/-]*|of|and|the|v\.?|vs\.?|&)){0,14}?)\s*(?:\(\s*[Ss]upra\s*\)|\[|\(\d{4}\)|\sreported\b|,\s*[\[(]\d{4})")
_SCOPE = re.compile(r"\b(?:to (?:the|that|this|such|an) (?:limited )?extent|in ?so ?far as|on this (?:aspect|point|issue)|partly|partially|in part|"
                    r"contrary observations?|para(?:graph)?s? \d[\d., ]*(?:and \d+ )?(?:in|of|to)|limited to|with respect to|"
                    r"decisions\b.{0,900}\bwhich (?:lay down|state that))\b", re.I)
_MENTION = re.compile(r"[A-Z][\w.&'’ -]{2,60}?\s*\(\s*[Ss]upra\s*\)|\b[A-Z][\w.&'’-]*(?:\s+[\w.&'’-]+){0,8}?\s+(?:v|vs)\.?\s+[A-Z]")


@dataclass
class Holding:
    kind: str                 # SELF: this judgment overrules it | REPORTED: it says another judgment did | MENTION
    sentence: str
    partial: bool = False
    by: str | None = None     # REPORTED: the other judgment's name as printed
    headed: bool = True       # 'the decision in X ... is overruled', not just X in the same sentence
    borrowed: bool = False    # the case is named only in the sentence before


@lru_cache(maxsize=4096)
def _pattern(name: str) -> re.Pattern:
    """'arora!' is a common word: it only counts as the case when written 'Arora (supra)', "Arora's case" or 'v. Arora'."""
    if name.endswith("!"):
        w = re.escape(name[:-1])
        return re.compile(rf"\b{w}\b(?=[^.;()]{{0,25}}\(\s*supra|['’]?s?\s+case\b)|(?<=v\. ){w}\b", re.I)
    return _name_re(name)


def _names(names: list[str], text: str) -> list[int]:
    return sorted(m.start() for n in names for m in _pattern(n).finditer(text))


def _case_in(text: str) -> str | None:
    text = re.sub(r"^.*?\b(?:case|judgment|judgement|decision|matter|Bench)s?\s+(?:of this Court\s+)?(?:in|of)\s+(?:the case of\s+)?(?=[A-Z])", "", text, count=1, flags=re.S)
    m = _CASE.search(text)
    if not m:
        return None
    name = m.group("name").strip(" ,.")
    return name if len(name) > 3 and not re.match(r"(?:This|The|Supreme|High|Court|Constitution|Section|Article|Para)\b", name) else None


def overruling_in(text: str, names: list[str], context: str = "") -> list[Holding]:
    """Every sentence of `text` that uses an 'overrule' word about the case called `names`."""
    out: list[Holding] = []
    prev = context
    for s in split_sentences(re.sub(r"\s+", " ", text)):
        h = _one(s, prev, names)
        if h and all(h.sentence != o.sentence for o in out):
            out.append(h)
        prev = s
    return out


def _one(s: str, prev: str, names: list[str]) -> Holding | None:
    words = list(_WORD.finditer(s))
    if not words:
        return None
    # 'The view in X cannot stand. It is overruled.' The second sentence names no case, the first names only this one.
    borrowed = False
    if not _names(names, s):
        if not (re.match(r"\s*(?:\d+\.\s*)?(?:It|That|This|The (?:said|same|judgment|decision|view)|We|Hence|Accordingly|Therefore|Thus)\b", s)
                and not _MENTION.search(s) and len(s) < 260 and _names(names, prev)):
            return None
        others = [m for m in _MENTION.finditer(prev) if not _names(names, m.group())]
        if others:
            return None
        borrowed = True
    best: Holding | None = None
    for w in words:
        before, after = s[: w.start()], s[w.end():]
        # In a list ('A v. B; C v. D; and E v. F are overruled') semicolons do not end the clause.
        ends = r"\bwhereas\b|\bwhile\b|\bbut\b" + ("" if re.search(r"\b(?:are|were)\s+(?:\w+\s+){0,2}$", before) else "|;")
        clause = re.split(ends, before)[-1]
        # Only what is being overruled: from the last 'decision(s) in ...' on.
        heads = [m.start() for m in re.finditer(r"\b(?:decisions?|judge?ments?|rulings?|views?|holding|ratio|reasoning)\b(?=[^.;]{0,60}?\b(?:in|of)\b)", clause)]
        whole = clause
        # 'The judgment in A is contrary to the ratio of B and the same is overruled' is about A.
        same = re.search(r"\b(it|the same|they)\s+(?:is|are|stands?|was|were)\s+(?:\w+,?\s+){0,3}$", clause)
        if heads and same:
            clause = clause[heads[0]:]
            if same.group(1) != "they":
                clause = clause[:130] + clause[same.start(1) - whole.find(clause):] if len(clause) > 130 else clause
                if len(heads) > 1:
                    clause = clause[: heads[1] - heads[0]]
        elif heads and _names(names, clause[heads[-1]:]):
            clause = clause[heads[-1]:]
        elif len(heads) > 1 or heads and _MENTION.search(clause[heads[-1]:]):
            clause = ""
        negated = bool(_NEGATED.search(before[-60:]))
        held = not negated and not _NOT_HELD.search(whole)
        quote = f"{prev} {s}".strip() if borrowed else s
        partial = bool(_SCOPE.search(whole) or _SCOPE.search(re.split(r"[;.]", after)[0]))
        h = None
        passive = _PASSIVE.search(before[-60:]) if w.group().lower() == "overruled" else None
        # Verbless headnote style: '... hence overruled'. Not used.
        if passive:
            spots = _names(names, clause) or ([0] if borrowed else [])
            if spots:
                first = _MENTION.search(clause)
                plural = passive.group("aux").lower() in ("are", "were", "stand") or re.search(r"\b(?:have)\b[^.]{0,30}$", clause)
                # 'The decision in A, which relied on B, is overruled' is about A.
                if plural or borrowed or not first or spots[0] <= first.end():
                    other = _BY.match(after) if not _BY_US.match(after) else None
                    by = _case_in(other.group("rest")) if other else None
                    if by and _names(names, by):
                        by = None
                    if held and by:
                        h = Holding("REPORTED", quote, partial, by)
                    elif held and (_PAST.search(before[-60:]) or passive.group("aux").lower() in ("was", "were", "stood", "been")):
                        h = Holding("REPORTED", quote, partial, by)
                    elif held:
                        h = Holding("SELF", quote, partial)
        elif w.group().lower() in ("overrule", "overruled", "overrules", "overruling"):
            target = re.split(r";|\bwhich\b|\bas (?:followed|relied|laid)\b", after)[0]
            spots = _names(names, target)
            if spots or borrowed and w.group().lower() == "overrule":
                first = _MENTION.search(target)
                listed = re.search(r"\band\b|,", target[: spots[0]]) if spots else None
                if borrowed or not first or spots[0] <= first.end() or listed:
                    if held and w.group().lower() == "overrule" and _WE.search(clause):
                        h = Holding("SELF", quote, partial)
                    elif held and w.group().lower() in ("overruled", "overrules"):
                        subject = [m.group() for m in _MENTION.finditer(clause)]
                        by = re.sub(r"^(?:In|The|By)\s+|\s*\(\s*[Ss]upra\s*\)$", "", subject[-1]).strip() if subject else None
                        if by or re.search(r"\bthis Court\b|\bBench\b", clause):
                            h = Holding("REPORTED", quote, partial, by)
        if h is None:
            near = _names(names, s) or borrowed
            h = Holding("MENTION", quote, partial) if near and (negated or not held) else None
        if h and h.kind == "SELF" and re.search(r"[”\"][\s\d]*$", s) and s.count("“") + s.count('"') < 1 + s.count("”"):
            h.kind = "REPORTED"                  # the end of a quoted passage: an earlier judgment is speaking
        if h:
            h.headed = bool(heads) or not passive
        rank = {"SELF": 0, "REPORTED": 1, "MENTION": 2}
        if h and (best is None or rank[h.kind] < rank[best.kind]):
            best = h
    if best:
        best.borrowed = borrowed
    return best
