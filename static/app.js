"use strict";
// All text from drafts, judgments and models goes in through textContent. Nothing is ever parsed as HTML.
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "onclick") n.addEventListener("click", v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...kids.flat().filter((x) => x !== null && x !== undefined && x !== ""));
  return n;
};
const AGENTS = ["Reader", "Authority", "Quote", "Compliance", "Challenger", "Reporter"];
const JOB = {
  Reader: "finds cases and quotes", Authority: "looks up each case", Quote: "compares the words",
  Compliance: "checks data protection duties", Challenger: "tries to disprove findings", Reporter: "writes the report",
};
const SEV = { HIGH: "High", CHECK: "Check", INFO: "Info" };
const RANK = { HIGH: 0, CHECK: 1, INFO: 2 };
const LATER = "Not yet in force, prepare now";
// A marked line from each sample, shown on the start page.
const PEEK = {
  "1_overruled": ["The question is settled by the Constitution Bench in ", "P.V. Narasimha Rao v. State (CBI/SPE), (1998) 4 SCC 626", ".", "HIGH"],
  "2_mixed": ["The defendants also rely on ", "Raghunandan Prasad Vashistha v. Kamla Kumari Trivedi, (2016) 14 SCC 1187", ", where the Court held…", "HIGH"],
  "3_privacy_policy": ["By visiting our website or app, ", "you are deemed to have agreed", " to all of it.", "CHECK"],
};
const state = { draft: "", report: null, sample: null, run: 0 };
const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
const wide = () => window.matchMedia("(min-width: 861px)").matches;
const smooth = () => (window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
const say = (t) => { $("live").textContent = t; };

// --- agent strip ------------------------------------------------------------------------------
function resetStrip() {
  $("agents").replaceChildren(...AGENTS.map((a) =>
    el("li", { class: `agent agent-${a}`, id: `agent-${a}`, "data-state": "waiting" }, el("b", {}, a), el("span", {}, JOB[a]))));
  $("run-note").replaceChildren();
  $("strip").hidden = false; $("strip").classList.remove("finished");
}
function agentEvent(e) {
  const li = $(`agent-${e.agent}`);
  if (!li) return;
  li.dataset.state = e.status;
  const t = e.seconds >= 0.1 ? `, ${e.seconds.toFixed(1)}\u00a0s` : "";
  li.querySelector("span").textContent =
    e.status === "started" ? "working…" : e.status === "skipped" ? `skipped: ${e.detail}` : `${e.detail}${t}`;
  if (e.status === "started") say(`${e.agent} is working.`);
}

// --- draft with highlights --------------------------------------------------------------------
function drawDraft() {
  const text = state.draft, fs = state.report ? state.report.findings : [];
  // Offsets count Unicode characters; JavaScript strings count UTF-16 units.
  const chars = Array.from(text);
  const cuts = [...new Set([0, chars.length, ...fs.flatMap((f) => [f.start, f.end])])].sort((a, b) => a - b);
  const seen = new Set();
  const out = [];
  for (let i = 0; i + 1 < cuts.length; i++) {
    const piece = chars.slice(cuts[i], cuts[i + 1]).join("");
    const here = fs.filter((f) => f.start <= cuts[i] && f.end >= cuts[i + 1])
      .sort((a, b) => RANK[a.severity] - RANK[b.severity] || (a.end - a.start) - (b.end - b.start));
    if (!here.length) { out.push(piece); continue; }
    const f = here[0], first = !seen.has(f.id);
    seen.add(f.id);
    const m = el("mark", {
      "data-ids": here.map((x) => x.id).join(" "), "data-sev": f.severity, tabindex: first ? "0" : null, role: first ? "button" : null,
      "aria-label": first ? `${SEV[f.severity]}: ${f.title}. Draft says: ${f.quote}` : null, onclick: () => openFinding(f.id, true),
    }, piece);
    m.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); openFinding(f.id, true); } });
    out.push(m);
  }
  $("draft").replaceChildren(...out);
  $("draft").hidden = false;
  $("form").hidden = true;
}
const marksOf = (id) => [...document.querySelectorAll("#draft mark")].filter((m) => m.dataset.ids.split(" ").includes(id));
function light(id) {
  document.querySelectorAll("#draft mark.on").forEach((m) => m.classList.remove("on"));
  const ms = marksOf(id);
  ms.forEach((m) => m.classList.add("on"));
  return ms[0];
}
function scrollInside(pane, node) {   // scrolls only the pane on wide screens, so the page itself stays put
  if (wide()) {
    const top = node.getBoundingClientRect().top - pane.getBoundingClientRect().top + pane.scrollTop;
    pane.scrollTo({ top: Math.max(0, top - pane.clientHeight / 4), behavior: smooth() });
  } else node.scrollIntoView({ block: "start", behavior: smooth() });
}

// --- findings ---------------------------------------------------------------------------------
function toggle(id, open) {
  const head = $(`head-${id}`), body = $(`body-${id}`);
  if (!head) return null;
  const now = open === undefined ? head.getAttribute("aria-expanded") !== "true" : open;
  head.setAttribute("aria-expanded", String(now));
  body.hidden = !now;
  return now;
}
function openFinding(id, fromDraft) {
  const head = $(`head-${id}`);
  const group = head.closest("details");
  if (group) group.open = true;
  toggle(id, true);
  light(id);
  if (fromDraft) {
    setTab("findings");
    scrollInside($("right"), head.closest(".finding"));
    head.focus({ preventScroll: true });
  }
}
function showInDraft(id) {
  setTab("draft");
  const m = light(id);
  if (m) { scrollInside($("left"), m); if (!wide()) m.focus({ preventScroll: true }); }
}
function challengeLine(f) {
  if (f.challenge) {
    const word = { UPHELD: "The Challenger agreed", WEAKENED: "The Challenger has a doubt", REJECTED: "The Challenger rejected this" }[f.challenge];
    return el("p", { class: `challenge ${f.challenge}` }, el("b", {}, `${word}.`), f.challenge_reason ? ` ${f.challenge_reason}` : "");
  }
  const t = { database: "Database result, not reviewed by AI.", text: "Text match, not reviewed by AI.", llm: "AI result, not reviewed by a second AI." }[f.basis];
  return el("p", { class: "small" }, t);
}
function safeLink(url) {
  try { const u = new URL(url); return u.protocol === "https:" ? u.href : null; } catch { return null; }
}
// Something missing has no sentence of its own, so it is anchored to the title of the policy.
const wholeText = (f) => f.agent === "Compliance" && !state.draft.slice(0, f.start).trim() && !f.title.includes(": ");
// Marks the words that one passage has and the other lacks. Long passages are left plain.
function compareWords(a, b) {
  const A = a.split(/(\s+)/), B = b.split(/(\s+)/);
  if (A.length * B.length > 250000) return [[a], [b]];
  const key = (w) => w.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const L = Array.from({ length: A.length + 1 }, () => new Uint16Array(B.length + 1));
  for (let i = A.length - 1; i >= 0; i--) for (let k = B.length - 1; k >= 0; k--)
    L[i][k] = key(A[i]) === key(B[k]) ? L[i + 1][k + 1] + 1 : Math.max(L[i + 1][k], L[i][k + 1]);
  const mark = (w) => (key(w) ? el("span", { class: "diff" }, w) : w), x = [], y = [];
  let i = 0, k = 0;
  while (i < A.length || k < B.length) {
    if (i < A.length && k < B.length && key(A[i]) === key(B[k])) { x.push(A[i++]); y.push(B[k++]); }
    else if (k >= B.length || (i < A.length && L[i + 1][k] >= L[i][k + 1])) x.push(mark(A[i++]));
    else y.push(mark(B[k++]));
  }
  return [x, y];
}
function drawFinding(f) {
  let reason = f.reason, tag = null;
  if (reason.startsWith(LATER)) {
    const cut = reason.indexOf(". ");
    tag = el("p", { class: "tag" }, reason.slice(0, cut));
    reason = reason.slice(cut + 2);
  }
  const url = f.source_url && safeLink(f.source_url);
  const whole = wholeText(f);
  let mine = [f.quote], theirs = null;
  if (f.agent === "Quote" && f.title.startsWith("Quote differs") && f.source_text && !f.source_text.includes("\n")) [mine, theirs] = compareWords(f.quote, f.source_text);
  const body = el("div", { class: "body", id: `body-${f.id}`, hidden: true },
    tag, el("p", {}, reason),
    el("dl", { class: "pair" },
      el("div", { class: "mine" }, el("dt", {}, "Your draft"), whole ? el("dd", {}, "About the whole policy, not one sentence.") : el("dd", {}, "“", mine, "”")),
      f.source_text ? el("div", { class: "src" }, el("dt", {}, f.agent === "Compliance" ? "The law" : "Source text"),
        el("dd", {}, theirs ? el("p", {}, "“", theirs, "”") : f.source_text.split("\n").map((p) => el("p", {}, `“${p}”`)))) : null,
      el("div", { class: "where" }, el("dt", {}, "Source"),
        el("dd", {}, url ? el("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, `${f.source} (opens the PDF)`) : f.source))),
    challengeLine(f),
    el("button", { type: "button", class: "link show", onclick: () => showInDraft(f.id) }, "Show in the draft"));
  const head = el("button", {
    type: "button", class: "head", id: `head-${f.id}`, "aria-expanded": "false", "aria-controls": `body-${f.id}`,
    onclick: () => { if (toggle(f.id)) { if (wide()) showInDraft(f.id); else light(f.id); } },
  }, el("span", { class: `sev sev-${f.severity}` }, SEV[f.severity]), el("strong", {}, f.title), el("em", {}, whole ? "The whole policy" : f.quote));
  return el("div", { class: `finding is-${f.severity}` }, el("h3", {}, head), body);
}
function stamp(a) {
  if (!a) return el("p", { class: "stamp", id: "stamp" }, state.report.status_text);
  const when = new Date(a.approved_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
  return el("p", { class: "stamp approved", id: "stamp" }, a.status_text, el("small", {}, when));
}
function drawApproval() {
  const r = state.report;
  if (r.approved_by) {
    return el("section", { class: "approve", id: "approve", "aria-label": "Approval" },
      el("h2", {}, `Approved by ${r.approved_by}`),
      el("p", {}, "We keep no copy of this report. Print it or save it as a PDF now."),
      el("div", { class: "row" },
        el("button", { type: "button", class: "go", id: "print", onclick: () => window.print() }, "Print or save as PDF"),
        el("button", { type: "button", class: "link", onclick: () => { r.approved_by = r.approved_at = null; r.status_text = "Draft, needs review"; refreshApproval(); $("name").focus(); } }, "Take back approval")));
  }
  const err = el("p", { class: "error", id: "name-error", role: "alert", hidden: true });
  const name = el("input", { id: "name", type: "text", autocomplete: "name", maxlength: "80", "aria-describedby": "name-error" });
  const form = el("form", { novalidate: true }, el("div", { class: "row" }, name, el("button", { type: "submit", class: "go" }, "Approve report")), err);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      const res = await fetch("/api/approve", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name.value }) });
      const a = await res.json();
      if (!res.ok) throw new Error(a.error);
      Object.assign(r, a);
      refreshApproval();
      say(a.status_text);
      $("print").focus();
    } catch (e) {
      err.textContent = e instanceof TypeError ? "We could not reach the server. Check your connection and try again." : e.message;
      err.hidden = false;
      name.focus();
    }
  });
  return el("section", { class: "approve", id: "approve", "aria-label": "Approval" },
    el("h2", {}, "A person has to approve this"),
    el("label", { for: "name" }, "Read the findings, decide what to change, then type your full name."), form);
}
function refreshApproval() {
  $("approve").replaceWith(drawApproval());
  $("stamp").replaceWith(stamp(state.report.approved_by ? state.report : null));
}
const LABEL = {
  MATCHED: "Found", POSSIBLE: "Possible match, please confirm", NOT_FOUND: "Not found in our index",
  OVERRULED_NOTED: "noted as overruled", PARTLY_OVERRULED_NOTED: "noted as overruled in part", DOUBTED: "doubted", NEGATIVE_NOTED: "marked negatively",
  CAUTION_NOTED: "read with care", NONE_FOUND: "no negative treatment found in the years we cover", NOT_COVERED: "later treatment not covered",
};
function drawReport() {
  const r = state.report, c = r.counts, cov = r.coverage;
  const by = (s) => r.findings.filter((f) => f.severity === s);
  const probs = c.HIGH ? plural(c.HIGH, "high-priority point") : c.CHECK ? plural(c.CHECK, "point") + " to check" : "Nothing flagged";
  const tally = [];
  if (c.citations) {
    tally.push(`${plural(c.citations, "case")} cited: ${c.MATCHED} found` + (c.POSSIBLE ? `, ${c.POSSIBLE} to confirm` : "") + (c.NOT_FOUND ? `, ${c.NOT_FOUND} not found` : "") + ".");
  } else tally.push("No Supreme Court cases cited.");
  if (c.HIGH && c.CHECK) tally.push(`${plural(c.CHECK, "more point")} to check.`);
  const skipped = r.notices.filter((n) => n.startsWith("DPDP check skipped")), loud = r.notices.filter((n) => !skipped.includes(n));
  const parts = [
    el("div", { class: "status" }, el("div", {}, el("h2", {}, probs), el("p", { class: "tally" }, tally.join(" "))), stamp(r.approved_by ? r : null)),
    el("ul", { class: "counts", "aria-label": "Findings by level" }, ["HIGH", "CHECK", "INFO"].map((s) =>
      el("li", { class: `count-${s}`, "data-n": c[s] }, el("b", {}, String(c[s])), { HIGH: "high priority", CHECK: "to check", INFO: "for information" }[s]))),
    loud.length ? el("ul", { class: "notes", "aria-label": "Please note" }, loud.map((n) => el("li", {}, n))) : null,
    ...["HIGH", "CHECK"].flatMap((s) => by(s).map(drawFinding)),
  ];
  const info = by("INFO");
  if (info.length) {
    parts.push(el("details", { open: !c.HIGH && !c.CHECK }, el("summary", {}, plural(info.length, "result") + " for information"), info.map(drawFinding)));
  }
  if (skipped.length) parts.push(el("p", { class: "small skipped" }, skipped[0]));
  if (r.citations.length) {
    parts.push(el("details", {}, el("summary", {}, "Every case in this draft"), el("table", { class: "cases" },
      el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "In the draft"), el("th", { scope: "col" }, "Result"))),
      el("tbody", {}, r.citations.map((x) => el("tr", {}, el("td", {}, x.citation.quote),
        el("td", {}, LABEL[x.match.status] + (x.case_title && x.match.status === "MATCHED" ? `: ${x.case_title}` : "") + (x.treatment ? `; ${LABEL[x.treatment.status] || x.treatment.status}` : ""))))))));
  }
  parts.push(el("details", {}, el("summary", {}, "What we cover, and which models ran"), el("dl", { class: "facts" },
    el("dt", {}, "Cases"), el("dd", {}, `${cov.cases_in_index.toLocaleString("en-IN")} cases, ${cov.index_years}. ${cov.scope}. No High Court cases.`),
    el("dt", {}, "Later treatment"), el("dd", {}, `Read from judgments of ${cov.treatment_years}.`),
    el("dt", {}, "Models"), el("dd", {}, Object.entries(r.models).map(([k, v]) => `${k}: ${v}`).join("; ") + "."))));
  parts.push(drawApproval());
  $("report").replaceChildren(...parts.filter(Boolean));
  $("report").hidden = false;
  $("tab-findings").textContent = `Findings (${r.findings.length})`;
  const top = r.findings.find((f) => f.severity !== "INFO");
  if (top) { toggle(top.id, true); light(top.id); }
}

// --- moving between screens -------------------------------------------------------------------
function setTab(t) {
  $("main").dataset.tab = t;
  $("tab-draft").setAttribute("aria-pressed", String(t === "draft"));
  $("tab-findings").setAttribute("aria-pressed", String(t === "findings"));
}
function enterRun(draft) {
  state.draft = draft; state.report = null;
  $("main").className = "view-report";
  $("start").hidden = true; $("again").hidden = false; $("tabs").hidden = false;
  $("tab-findings").textContent = "Findings";
  $("left").scrollTop = $("right").scrollTop = 0;
  setTab("findings");
  resetStrip();
  drawDraft();
  $("report").replaceChildren(el("p", { class: "wait" }, "Checking. This usually takes a few seconds."));
  $("report").hidden = false;
  window.scrollTo(0, 0);
}
function goHome() {
  state.run++; state.report = null; state.draft = ""; state.sample = null;
  $("main").className = "view-start"; delete $("main").dataset.tab;
  for (const id of ["report", "draft", "strip", "tabs", "again"]) $(id).hidden = true;
  $("draft").replaceChildren(); $("report").replaceChildren();
  $("form").hidden = $("start").hidden = false;
  $("text").value = ""; $("file").value = ""; formError("");
  history.replaceState(null, "", location.pathname);
  window.scrollTo(0, 0);
  $("text").focus({ preventScroll: true });
}
function formError(t) { $("form-error").textContent = t; $("form-error").hidden = !t; }
function finish(report) {
  state.report = report;
  $("strip").classList.add("finished");
  drawDraft(); drawReport();
  const c = report.counts;
  say(`Report ready. ${plural(c.HIGH, "high-priority point")}, ${plural(c.CHECK, "point")} to check.`);
  $("right").focus({ preventScroll: true });
}

async function openSample(id) {
  const run = ++state.run;
  try {
    const res = await fetch(`/api/samples/${encodeURIComponent(id)}`);
    const s = await res.json();
    if (!res.ok) throw new Error(s.error);
    if (run !== state.run) return;
    enterRun(s.draft);
    state.sample = id;
    history.replaceState(null, "", `#${id}`);
    s.events.forEach(agentEvent);
    const day = new Date(s.saved_at).toLocaleDateString("en-IN", { dateStyle: "medium" });
    $("run-note").replaceChildren(el("span", {}, `Saved result from ${day}. That run took ${s.seconds} seconds.`),
      el("button", { type: "button", class: "link", id: "run-live", onclick: () => runCheck({ sample: id }) }, "Run live"));
    finish(s.report);
  } catch (e) {
    formError(e instanceof TypeError ? "We could not reach the server. Check your connection and try again." : e.message);
  }
}
async function runCheck(input) {
  const run = ++state.run, form = new FormData();
  for (const [k, v] of Object.entries(input)) form.append(k, v);
  const fail = (t) => {
    if (run !== state.run) return;
    if ($("form").hidden) $("report").replaceChildren(el("p", { class: "wait error", role: "alert" }, t));
    else { formError(t); $("text").focus(); }
  };
  formError(""); $("submit").disabled = true; $("submit").textContent = "Checking…";
  try {
    const res = await fetch("/api/check", { method: "POST", body: form });
    if (!res.ok) { fail((await res.json()).error); return; }
    const reader = res.body.getReader(), dec = new TextDecoder(), t0 = performance.now();
    let buf = "", done = false, limit = null;
    while (!done) {
      const chunk = await reader.read();
      if (run !== state.run) { reader.cancel(); return; }
      done = chunk.done;
      buf += dec.decode(chunk.value || new Uint8Array(), { stream: !done });
      const lines = buf.split("\n");
      buf = lines.pop();
      for (const line of lines.filter(Boolean)) {
        const m = JSON.parse(line);
        if (m.draft !== undefined) { enterRun(m.draft); state.sample = input.sample || null; limit = m.limit; if (limit) $("run-note").textContent = limit; }
        else if (m.report) {
          $("run-note").replaceChildren(el("span", {}, `Live result, ${((performance.now() - t0) / 1000).toFixed(1)} seconds.${limit ? " " + limit : ""}`));
          finish(m.report);
        } else if (m.error) fail(m.error);
        else agentEvent(m);
      }
    }
    if (!state.report && run === state.run && !document.querySelector("#report .error")) fail("The connection dropped before the report was ready. Try again.");
  } catch (e) {
    fail("We could not reach the server. Check your connection and try again.");
  } finally {
    $("submit").disabled = false; $("submit").textContent = "Check this draft";
  }
}

// --- start ------------------------------------------------------------------------------------
$("form").addEventListener("submit", (ev) => { ev.preventDefault(); runCheck({ text: $("text").value }); });
$("file").addEventListener("change", () => {
  const f = $("file").files[0];
  if (!f) return;
  $("file").value = "";
  if (f.size > 5 * 1024 * 1024) { formError("This file is over 5 MB."); return; }
  runCheck({ file: f });
});
$("again").addEventListener("click", goHome);
$("tab-draft").addEventListener("click", () => setTab("draft"));
$("tab-findings").addEventListener("click", () => setTab("findings"));
(async () => {
  const wanted = location.hash.slice(1);
  try {
    const s = await (await fetch("/api/start")).json();
    $("samples").replaceChildren(...s.samples.map((x) =>
      el("li", {}, el("button", { type: "button", onclick: () => openSample(x.id) }, el("b", {}, x.title), el("span", {}, x.about),
        PEEK[x.id] ? el("span", { class: "peek", "aria-hidden": "true" }, PEEK[x.id][0], el("span", { class: `hl hl-${PEEK[x.id][3]}` }, PEEK[x.id][1]), PEEK[x.id][2]) : null))));
    const c = s.coverage;
    $("cover").textContent = `Our index holds ${c.cases_in_index.toLocaleString("en-IN")} Supreme Court cases, ${c.index_years}. We read later treatment from judgments of ${c.treatment_years}. No High Court cases.`
      + (s.live ? "" : " The AI steps are switched off right now, so live checks use the database and text matching only.");
    if (s.samples.some((x) => x.id === wanted)) openSample(wanted);
  } catch { formError("We could not load the samples. Reload the page to try again."); }
})();
