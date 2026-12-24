"""The agent graph (LangGraph):  Reader -> [Authority -> Quote] and [Compliance] -> Challenger -> Reporter.

Each node emits progress events:
{"agent", "status": "started" | "done" | "limited" | "skipped", "detail", "seconds"}. "limited" = finished without its AI step.
"skipped" = the draft gives this agent nothing to do.
Nothing is checkpointed or written to disk: the draft lives only in memory.
"""
from __future__ import annotations

import operator
import sqlite3
import time
from collections.abc import Iterator
from typing import Annotated, Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from . import authority, challenger, compliance, config, quotes, reader, reporter
from .contracts import Citation, CitationCheck, Finding, Report
from .llm import LLM, USER_TEXT, LLMUnavailable
from .rules import all_rules


class State(TypedDict, total=False):
    draft: str
    llm: Any
    db: str
    citations: list[Citation]
    checks: list[CitationCheck]
    raw: Annotated[list[Finding], operator.add]        # findings before the Challenger
    context: dict[str, str]                            # closest policy text, for the Challenger
    findings: list[Finding]
    notices: Annotated[list[str], operator.add]
    models: Annotated[dict[str, str], operator.or_]
    report: Report


def _emit(agent: str, status: str, detail: str = "", t0: float | None = None) -> None:
    get_stream_writer()({"agent": agent, "status": status, "detail": detail,
                         "seconds": round(time.time() - t0, 2) if t0 else None})


def _db(state: State) -> sqlite3.Connection:
    con = sqlite3.connect(state["db"])
    con.execute("PRAGMA query_only=1")
    return con


def _why(e: LLMUnavailable) -> str:
    return USER_TEXT.get(e.kind, USER_TEXT["error"])


def _plural(n: int, one: str) -> str:
    return f"{n} {one}" + ("" if n == 1 else "s")


def read(state: State) -> dict:
    t0 = time.time()
    _emit("Reader", "started")
    draft, notices, models = state["draft"], [], {"Reader": "patterns only"}
    cites = reader.find_citations(draft)
    status, detail = "done", ""
    try:
        cites, added = reader.read_with_llm(state["llm"], draft, cites)
        models["Reader"] = config.READER_MODEL
        detail = f", {added} found only by the AI" if added else ""
        if len(draft) > config.DRAFT_CHARS_TO_LLM:
            notices.append(f"Your text is long. The AI read the first {config.DRAFT_CHARS_TO_LLM:,} of {len(draft):,} characters. "
                           "Citations and quotes were still checked in all of it.")
    except LLMUnavailable as e:
        status = "limited"
        notices.append(f"Reader used patterns only, because {_why(e)}. Unusual citation styles may be missed.")
    loose = reader.attach_quotes(draft, cites)
    reader.default_claims(draft, cites)
    if loose:
        notices.append(f"{_plural(loose, 'quoted passage')} could not be tied to a case and " + ("was" if loose == 1 else "were") + " not checked.")
    found = []
    for n, (a, b) in enumerate(reader.looks_like_instructions(draft), 1):
        found.append(Finding(id=f"note{n}", agent="Reader", severity="CHECK", title="This looks like an instruction to an AI",
                             quote=draft[a:b], start=a, end=b, basis="text", source="The draft itself",
                             reason="We treat the draft as text to check, so this had no effect. Remove it before you send the draft."))
    _emit("Reader", status, _plural(len(cites), "citation") + detail, t0)
    return {"citations": cites, "notices": notices, "models": models, "raw": found}


def check_authority(state: State) -> dict:
    t0 = time.time()
    _emit("Authority", "started")
    con = _db(state)
    checks = [authority.check(con, c) for c in state["citations"]]
    found = authority.findings(con, checks)
    con.close()
    bad = sum(f.severity == "HIGH" for f in found)
    _emit("Authority", "done", f"{sum(c.match.status == 'MATCHED' for c in checks)} of {len(checks)} matched, {bad} flagged" if checks else "no cases to look up", t0)
    return {"checks": checks, "raw": found, "models": {"Authority": "database only"}}


def check_quote(state: State) -> dict:
    t0 = time.time()
    _emit("Quote", "started")
    con = _db(state)
    found, notices = quotes.check_quotes(con, state["draft"], state["checks"])
    n, status, models = len(found), "done", {"Quote": "text match only"}
    try:
        claims, more = quotes.check_claims(con, state["draft"], state["checks"], state["llm"])
        found, notices = found + claims, notices + more
        if claims:
            models["Quote"] = f"text match + {config.LLM_MODEL}"
        detail = f"{_plural(n, 'quote')} and {_plural(len(claims), 'claim')} checked"
    except LLMUnavailable as e:
        status, detail = "limited", f"{_plural(n, 'quote')} checked, claims not checked"
        notices.append(f"We did not check whether each judgment supports the draft's claim, because {_why(e)}. Quoted words were still checked.")
    con.close()
    _emit("Quote", status, detail, t0)
    return {"raw": found, "notices": notices, "models": models}


def check_compliance(state: State) -> dict:
    t0, draft = time.time(), state["draft"]
    _emit("Compliance", "started")
    if not compliance.applies(draft):
        _emit("Compliance", "skipped", "not a privacy policy", t0)
        return {"notices": ["DPDP check skipped: this does not look like a privacy policy or a draft about handling personal data."],
                "models": {"Compliance": "skipped"}}
    try:
        found, context, notices = compliance.check(draft, state["llm"])
        status, model = "done", config.LLM_MODEL
    except LLMUnavailable as e:
        found, context, status, model = compliance.word_check(draft), {}, "limited", "word search only"
        notices = [f"The DPDP check was a word search only, because {_why(e)}. It lists topics the policy never mentions, "
                   "and does not judge the rest."]
    gaps = sum(not f.id.startswith("dpdp-ok-") for f in found)
    _emit("Compliance", status, f"{len(all_rules())} duties, {_plural(gaps, 'point')} to look at", t0)
    return {"raw": found, "context": context, "notices": notices, "models": {"Compliance": model}}


def run_challenger(state: State) -> dict:
    t0 = time.time()
    _emit("Challenger", "started")
    kept, dropped = challenger.recheck(state["draft"], state["raw"], state["checks"])
    notices, status, models = [], "done", {"Challenger": "code checks only"}
    try:
        kept, model, notices = challenger.challenge(state["draft"], kept, state["llm"], state.get("context"))
        if model:
            models["Challenger"] = model
    except LLMUnavailable as e:
        status = "limited"
        notices.append(f"The Challenger ran its code checks only, because {_why(e)}.")
    left = len(state["raw"]) - len(kept)
    weak = sum(f.challenge == "WEAKENED" for f in kept)
    _emit("Challenger", status, f"{_plural(len(kept), 'finding')} kept, {left} dropped, {weak} doubted", t0)
    return {"findings": kept, "notices": notices, "models": models}


def write_report(state: State) -> dict:
    t0 = time.time()
    _emit("Reporter", "started")
    con = _db(state)
    r = reporter.build(con, state["checks"], state["findings"], state["notices"], {**state["models"], "Reporter": "template"})
    con.close()
    _emit("Reporter", "done", _plural(len(r.findings), "finding"), t0)
    return {"report": r}


def build_graph():
    g = StateGraph(State)
    for name, fn in (("reader", read), ("authority", check_authority), ("quote", check_quote), ("compliance", check_compliance),
                     ("challenger", run_challenger), ("reporter", write_report)):
        g.add_node(name, fn)
    g.add_edge(START, "reader")
    g.add_edge("reader", "authority")
    g.add_edge("authority", "quote")
    g.add_edge("reader", "compliance")
    g.add_edge(["quote", "compliance"], "challenger")      # waits for both branches
    g.add_edge("challenger", "reporter")
    g.add_edge("reporter", END)
    return g.compile()


GRAPH = build_graph()


def stream(draft: str, llm: LLM | None = None, db: str | None = None) -> Iterator[dict | Report]:
    """Progress events as they happen, then the Report."""
    draft = draft.replace("\r\n", "\n")
    start: State = {"draft": draft, "llm": llm or LLM(), "db": str(db or config.DB_PATH), "raw": [], "notices": [], "models": {}}
    report = None
    for mode, data in GRAPH.stream(start, stream_mode=["custom", "updates"]):
        if mode == "custom":
            yield data
        elif "reporter" in data:
            report = data["reporter"]["report"]
    yield report


def run(draft: str, llm: LLM | None = None, db: str | None = None) -> Report:
    for item in stream(draft, llm, db):
        pass
    return item
