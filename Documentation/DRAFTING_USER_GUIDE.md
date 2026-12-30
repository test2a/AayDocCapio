# AayDocCapio Drafting Workspace — User & Training Guide

This guide walks through the **Litigation > Drafting** workspace built across F-131 Phases 0–11.
Everything in the workspace is local-first: drafts, snapshots, indexes, AI logs and cases stay on
this machine unless you explicitly enable cloud AI for a matter.

---

## 1. Opening a draft workspace

1. Open **Litigation** and choose the **Drafting** tab.
2. Pick a case/matter from the case selector. The persistent header shows client, PAN/ID, module,
   AY/period, status, matter and case ID.
3. Choose or create a draft for that case:
   - **New Draft** starts a blank draft.
   - **New from Template…** opens the template gallery (built-in or custom).
   - **Drafts** selector switches between multiple drafts for the same case.
   - **Duplicate** copies the current draft; **Delete** removes it.
   - **Draft title** can be edited inline; autosave runs shortly after any edit.

### Starting drafting from another page

You can start a draft directly from the case you are working on:

- In **Income Tax > e-Proceedings** or **GST > Proceedings**, open a case and click **AI Draft**
  in the case header.
- In **Litigation**, select a case on the Dashboard or on the ITAT / GSTAT / CESTAT tabs and click
  **AI Draft** (also available from the Dashboard right-click menu).

The app switches to **Litigation > Drafting**, selects that case, imports its related notices,
replies, orders and other documents from the case/proceeding folder, ticks them all under **Use**,
and starts a new draft scoped to that case. Review the imported documents and run **AI Actions…**
or the Assistant as usual.

## 2. Documents and source picker

The left **Documents** tab automatically collects:

- **Case documents** — notices, replies/response attachments, orders, computation sheets and any other files in the case/proceeding folder (including related notices/replies/orders in the same GST proceeding chain).
- **Related app documents for the same client and financial year** — Form 26AS / Form 168, AIS and TIS, ITR forms/receipts/JSON/status, Intimation Orders, Tax Challans, Filed IT Forms, GST returns and ledgers, GST reconciliation reports and saved computations. For an Income Tax case, the relevant GST returns/reports for the corresponding FY are included too; for a GST case, the related FY is taken from the case period/details (or the notice date).
- **Files you add** — use **Add Files…** or drag and drop files/folders onto the table.

Other clients' folders and unrelated years are never pulled in. Press **Refresh** to rescan after downloading new returns/reports or changing the case.

- Each row shows Type, Date, Document, Pages, Size, Status and **Use**.
- Tick **Use** to include a document in the draft's source set. The AI assistant and AI actions
  only read documents ticked here. The source set is saved in the draft.
- Yellow warnings highlight **Missing** (file gone), **Changed** (checksum changed since added) and
  **Duplicate** (same content in multiple files).
- Click a document to preview it in the right **Preview** tab: page navigation, zoom/fit, search
  with hit count and next/previous hit, text-source status and highlight boxes. PDFs and images
  preview directly; text, Markdown, JSON, CSV/TSV, HTML, XML and XLSX/XLSM workbooks are laid out
  as searchable pages (workbooks show each sheet with its rows), so related GST returns/reports
  and AIS/ITR JSON can be read, searched and cited by the assistant too.
- **Search…** (Ctrl+Shift+F) opens **Search Matter**: full-text search across all documents in
  the selected case and all its drafts. Results show document title, page and snippet (or draft
  title and snippet); double-click a hit to open the document at the matching page/highlight or
  switch to the draft. Search is strictly limited to the selected matter.
- Added files and warnings persist for the case.

## 3. Writing and formatting

The centre editor has two views over one structured document:

- **Rich text**: toolbar for Undo/Redo, Bold, Italic, Inline code, H1/H2/H3, Paragraph, Bullet and
  Numbered lists, Insert table, Insert image, Insert link, Page break, and Find / Replace.
- **Markdown**: plain-text source mode. Switching modes preserves headings, lists, tables, images,
  page breaks and inline marks.

**Save** (or Ctrl+S) takes a manual snapshot; ordinary edits autosave automatically and the footer
shows `Editing…`, `Autosaved HH:MM:SS` or an error.

### Sections tab

Use **Sections** beside Documents to manage structured sections:

- Tick/untick to include or exclude a section from export.
- Use Up/Down to reorder; **+ Add**, **−** remove; rename via the section title field.
- Excluded sections stay in the draft but are omitted from exported PDFs/bundles.

## 4. Templates and case details

- **New from Template…** offers built-in packs: ITAT Form 36, CIT(A) Form 35, GST APL-01,
  GSTAT APL-05, High Court APL-08, High Court writ (Articles 226/227), stay, synopsis, written
  submissions, reply to SCN, assessment reply, rectification, cross-objections, additional
  grounds, condonation, compilation notes and case summary.
- In the gallery you can preview, **Use Template**, **Duplicate**, **Edit**, **Import…**,
  **Export…** or delete custom templates. Templates contain no client data.
- **Case Details…** opens fields from the template. Required fields are marked `*`. Fill values,
  optionally tick **Lock** (protect from AI overwrites) and **Approved**. Applying updates merge
  tokens (`{{client_name}}`, `{{order_date}}`, …) across the draft and rebuilds the Case Details
  table.
- The toolbar **Checklist** label shows `Checklist: ready` or how many items need attention;
  hover for details. Export/bundle blocks unresolved required fields, unresolved merge fields,
  unresolved references or empty required sections unless you explicitly choose to continue.

## 5. Standards, registries, cross-references and cover page

- **Standards…** inserts standard prayers and grounds from the built-in library.
- **Registries…** manages:
  - **Annexures**: add/edit/remove/reorder (A-1, P-1 … renumber automatically), link source
    documents, view the synced Annexures section; flags unused/missing/duplicate annexures.
  - **Grounds**: add/edit/remove/reorder grounds in the Grounds section (G-1, G-2 …).
  - **Authorities**: citations with title/forum/year; invalid formats, uncited entries and
    missing-from-library citations are flagged.
  - **Index**: table of contents, paragraphs, grounds, annexures and authorities; optional
    paragraph numbering in PDF export.
- Cross-references use `[[para:<block_id>]]`, `[[ground:<id>]]`, `[[annexure:<id>]]` and
  `[[authority:<id>]]`; **Insert Reference…** adds them and they resolve to current labels/page
  numbers in export. Unknown references block export unless allowed.
- **Cover Page…** chooses a cover template (Default, ITAT, High Court, GST), edits fields and
  includes/excludes the cover. Cover is stored as the first draft section.

## 6. AI assistant and provider settings

Open the local **Assistant** tab in the right panel.

### Provider settings

Open **Settings…** from the assistant (or via the assistant profile selector):

- Add/edit/duplicate/delete profiles and **Set Active**.
- Local kinds: Ollama (`http://127.0.0.1:11434`) or local OpenAI-compatible (llama.cpp/vLLM).
- Remote kinds: OpenAI, Anthropic, Google Gemini, DeepSeek, custom base URL.
- Configure model, context/output limits, temperature, timeout, retries, streaming, fallback model
  and optional pricing. **Test Connection** probes the selected profile.
- API keys are stored encrypted in the local vault and masked in the form; leaving the key blank
  preserves the stored key. Keys never appear in logs, audit or exported files.
- **Offline mode** hard-disables remote calls (badge: “Offline mode — local models only”); local
  Ollama/OpenAI-compatible models continue to work.

### Grounded chat

1. Tick the **Use** checkboxes for the source documents you want the assistant to read.
2. Pick a profile and ask a question.
3. Responses use only those selected documents and show a **Sources / citations** list with
   document, page, paragraph and quote. Double-click a citation to jump to the exact page and
   highlight in the **Preview** tab.
4. If evidence is missing, the assistant replies “The selected documents do not contain this.”
   Conflicting documents are surfaced with a conflict warning; unsupported claims and fabricated
   citations are rejected/removed.
5. **Remote providers** require per-matter **Allow Cloud Processing** consent (plain-language
   warning) before document text leaves the machine; consent can be revoked. Every call records an
   audit row (provider, model, documents/chunks, citations, consent, latency/tokens, errors).
   **Audit** opens the local log viewer.

## 7. AI drafting actions and precedent library

- **AI Actions…** runs reviewable actions on the current draft's ticked documents:
  - **Fill Case Details** proposes field values with citations; tick the ones you want and
    **Accept Selected** (locked fields are not overwritten).
  - **Write Synopsis** drafts a synopsis from your Facts/Grounds/Submissions sections; edit the
    text and accept to insert/update the Synopsis section.
  - **Suggest Grounds** proposes grounds from selected documents and your precedent library with
    reasons and citations; accept selected suggestions to add them as grounds (and optionally to
    the library).
  - **Summarise** produces a cited summary; accept to insert a Summary section.
  - **Extract Chronology** produces dated events with citations; accept to populate the Timeline
    table.
  - **Consistency Check** compares dates, amounts, PAN/GSTIN and identity values across selected
    documents and draft case details and lists conflicts/mismatches.
  Nothing is inserted until you tick and accept it.

- **Precedent…** opens the local user-owned grounds/prayers/submissions library:
  - Add/edit/delete items, filter/search, approve/unapprove, rate, seed standard prayers/grounds,
    import/export JSON, insert into the current draft with variables resolved.
  - Duplicate texts and same-title conflicts are flagged.
  - Library items contain reusable text with merge tokens — never client data.

## 8. Review, comments, suggestions, citations and redaction

- **Review…** opens tabs for:
  - **Comments**: anchored to a block; add, reply, toggle resolved, delete.
  - **Suggestions**: proposed replacement for a block with a reason; Accept applies it once, Reject
    keeps the original. Accepted/rejected suggestions are locked from the opposite action.
  - **Citations**: set status (`verified`, `unverified`, `overruled`, `doubtful`) with a note;
    reports flag invalid formats, duplicates, uncited authorities and overruled authorities still
    cited. The bundle Table of Authorities shows the status.
  - **Redaction**: apply presets (PAN, TAN, GSTIN, Aadhaar, email, phone, bank account, DOB) and/or
    literal terms to the draft with a custom replacement; this also redacts the draft title,
    section titles, case details, cover-page fields, registries and comments/suggestions. Or
    redact a PDF file (removes matched text, including terms split across styled spans, and stamps
    the replacement; redacting in place replaces the source safely).
- **Compare…** compares the latest snapshot (or chosen versions/drafts) against the current draft,
  showing block-level changes, word-level `<del>/<ins>` redline and unified diff text.
- Snapshots history is in the right **History** tab; restore creates a safety snapshot first.

## 9. PDF/DOCX export and case bundle

- **Export PDF** exports the current draft with cover/case details, selected sections, TOC,
  headers/footers, page numbers and a checksum manifest; existing files are versioned.
- **Export DOCX** (Ctrl+Alt+E) exports an editable Word copy of the same resolved draft:
  headings, paragraphs with bold/italic marks, bullet/numbered lists, tables, images with
  captions, page breaks, running header/footer and editable PAGE/NUMPAGES fields. It applies the
  same checklist validation, excluded sections, versioned filenames, manifest and `export.docx`
  audit row as PDF export.
- **Workspace…** backs up or restores the drafting workspace database as a portable
  `.adcws.zip` archive. A backup captures a consistent snapshot of drafts, snapshots,
  source-document metadata, templates, precedents, citations, audit rows and settings (the
  rebuildable preview cache is excluded). Restore validates the archive checksum, runs a SQLite
  integrity check, saves a safety copy of the current workspace beside the database, then swaps
  the database atomically and reloads drafts. An invalid archive leaves the current workspace
  untouched.
- **Build Bundle…** opens the bundle builder:
  - Drag or use Up/Down to order annexures; the draft is always first.
  - Choose an e-filing preset (Default, ITAT, GST/GSTAT, High Court) with naming pattern and size
    limit; volumes can be split by max pages.
  - Toggle Index, TOC, Table of Authorities, Chronology, Certificate, Annexure separator sheets,
    Bookmarks, continuous page numbers and Bates numbering (prefix/start/padding/position).
  - **Validate** shows missing annexure documents, unresolved references/required fields and
    warnings; tick **Allow unresolved warnings** to build with those as non-blocking warnings.
    **Build Bundle** produces versioned PDF volume(s) plus a `.manifest.json` with checksums and
    page ranges; existing exports are never overwritten. Preset metadata (title/creator/forum) is
    written into the PDF properties.
  - The index page ranges (including the Table of Contents row), TOC page numbers and bookmarks
    use actual bundle pages; rebuilding after adding/reordering annexures repaginates
    automatically.

## 10. Keyboard shortcuts

| Shortcut | Action |
|---|---|
| Ctrl+S | Save draft + snapshot |
| Ctrl+1 / Ctrl+2 | Rich text / Markdown mode |
| Ctrl+B / Ctrl+I | Bold / Italic |
| Ctrl+Z / Ctrl+Y | Undo / Redo |
| Ctrl+F | Find / replace bar |
| Ctrl+Shift+N | New draft |
| Ctrl+Shift+D | Duplicate draft |
| Ctrl+Shift+R | Review dialog |
| Ctrl+Shift+C | Compare with latest snapshot |
| Ctrl+Shift+B | Build bundle |
| Ctrl+Shift+E | Export PDF |
| Ctrl+Alt+E | Export editable DOCX |
| Ctrl+Shift+A | AI actions |
| Ctrl+Shift+F | Search all documents and drafts in this matter |
| F5 | Refresh documents |

## 11. Privacy, recovery and troubleshooting

- **Local-first:** drafts, snapshots, cache and AI audit stay in the app-data `drafting/` folder
  next to the vault. Only remote AI calls send selected document chunks, and only after per-matter
  consent.
- **Crash recovery:** unsaved edits set a SQLite dirty marker; reopening shows a recovered notice
  and the last autosave. Periodic/manual snapshots protect against accidental edits; restore
  always creates a “Before restore” safety snapshot.
- **Missing/changed documents:** re-link a changed/missing annexure in Registries or refresh the
  Documents tab. Excluded sections and cover page are controlled in Sections or Cover Page.
- **Export blocked:** hover the Checklist label to see missing required fields, unresolved merge
  fields/references or empty required sections; fix them in Case Details/Registries or export
  with explicit override when appropriate.
- **AI unavailable/offline:** pick a local profile, check its base URL/model in Settings and use
  **Test Connection**. Remote profiles require consent and are blocked in offline mode.

## 12. Training checklist (synthetic sample)

1. Create a case with 2–3 synthetic PDFs and add them to Drafting; tick **Use** on two.
2. New draft from **ITAT Form 36**; fill Case Details; verify checklist becomes ready.
3. Insert a standard prayer, add an annexure from a document, link it with a cross-reference,
   reorder annexures and add a cover page.
4. Ask the assistant a question using a local model; open a citation to the highlighted page.
5. Run **AI Actions** → Fill Case Details, Synopsis, Suggest Grounds, Chronology, Consistency;
   accept one proposal from each and reject another.
6. Add a comment and a suggested change; compare latest snapshot; redact a PAN and export.
7. Build the bundle with Bates numbering and verify the manifest and bookmarks.
8. Use **Search…** (Ctrl+Shift+F) to find a phrase across the case documents and drafts, then
   open the hit at its page.
9. Use **Export DOCX** (Ctrl+Alt+E) and open the editable Word file; check headings, tables,
   images, header/footer and page-number fields.
10. Add a related XLSX/JSON document and preview/search it; confirm its pages/rows are indexed.
11. Use **Workspace…** to back up the workspace, add another draft, restore the backup, and verify
    the archived draft comes back while the safety backup is created.
