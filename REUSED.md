# What we reused

One earlier project was used, with its owner's permission: **Compliance Claw**
(https://github.com/yajushivudatha/compliance-claw), a teammate's own work, who agreed to its use here under AGPL-3.0. The repository was created on
23 May 2026, before Slay Hacks 2026. We read the three files below at commit `65255cc` on 24-25 December 2026.

| Their file | Where the idea lives here | What changed |
|---|---|---|
| `rag/ingest.py`, `load_pdf` | `stillstands/load.py`, `load_pdf` | Kept: try pypdf, fall back to PyMuPDF when little text comes back. Changed: reads bytes in memory instead of a path, returns plain page texts, limits pages, refuses locked files and scans with a clear message, prints nothing. |
| `rag/retriever.py` | `stillstands/rules.py`, `Store.search` | Kept: the shape `search(query, k)` over one store. Changed: SQLite FTS5 in memory over one draft's paragraphs, in place of Chroma and sentence embeddings. No code lines were copied. |
| `agents/compliance_agent.py` | `stillstands/graph.py` | Only the general pattern: a typed state passed through LangGraph nodes, with a check skipped when there is nothing for it to do. Our graph was already written when we read this file; the Compliance skip was added afterwards. No code lines were copied, and every node is ours. |

Nothing else came from that project: no tools, prompts, data, documents, package files or settings.

Everything else in this repository was written from scratch during the hackathon. Outside data and its licence are described in
`README.md` and `data/README.md`; official legal sources are listed in `data/sources/README.md`. Fonts: Funnel Display and Host Grotesk,
SIL Open Font License 1.1 (`static/fonts/`).
