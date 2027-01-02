import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DraftingPage } from "@/pages/DraftingPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
  type MockHandler,
  type MockRoute,
} from "@/test/mockApi";
import type {
  DraftingAssistResponse,
  DraftingContextResponse,
  DraftingDraft,
  DraftingDraftSummary,
  DraftingOverviewResponse,
  LitigationOverviewResponse,
} from "@/types";

const CASE_UID = "it:AABCP1234F:01:AY_2025_26";
const SAMPLE_CONTENT = "# Sample Draft\n\nHello {{client_name}}";

const sampleLitigation: LitigationOverviewResponse = {
  matters: [
    {
      id: "m1",
      client_pan: "AABCP1234F",
      client_name: "Sample Client",
      title: "Sample Matter",
      description: "Sample matter description",
      created: "01-Jan-2026 10:00",
    },
  ],
  fees: [],
  fee_totals: {},
  all_fee_totals: {
    fee: 0,
    billing: 0,
    reimbursement: 0,
    agreed: 0,
    billed: 0,
    received: 0,
    outstanding: 0,
    reimbursed: 0,
  },
  hearings: {},
  history: {},
  itat_cases: [],
  gstat_cases: [],
  cestat_cases: [],
  case_matter_map: { [CASE_UID]: "m1" },
  case_overrides: {},
  doc_overrides: {},
  cases: [
    {
      uid: CASE_UID,
      module: "it",
      module_label: "Income Tax",
      native_id: "AABCP1234F:01:AY_2025_26",
      client_pan: "AABCP1234F",
      client_name: "Sample Client",
      title: "Sample Notice",
      assessment_year: "2025-26",
      status: "Open",
      urgency: "High",
      case_type: "notice",
      matter_id: "m1",
      closed: false,
      replied: false,
      ignored: false,
      issued: "01-Jan-2027",
      due: "31-Jan-2027",
      issued_date: "2027-01-01",
      due_date: "2027-01-31",
      limitation: "",
      limitation_date: "",
      has_limitation: false,
      is_open: true,
    },
  ],
  events: [
    {
      eid: "e1",
      case_uid: CASE_UID,
      module: "it",
      module_label: "Income Tax",
      kind: "notice",
      kind_label: "Notice",
      title: "Sample Notice issued",
      date: "01-Jan-2027",
      state: "open",
      urgency: "High",
      native_doc_id: "doc-1",
      visible: true,
    },
  ],
  kpis: {
    total: 1,
    open: 1,
    overdue: 0,
    due7: 0,
    hearing: 0,
    closed: 0,
    matters: 1,
    linked_cases: 1,
    ignored: 0,
    under_appeal: 0,
    fee_outstanding: 0,
    module_counts: { it: 1 },
  },
  breakdown: {
    module_counts: { it: 1 },
    under_appeal: 0,
    matters: 1,
    ignored: 0,
    linked_cases: 1,
  },
  module_labels: { it: "Income Tax" },
  event_kind_labels: { notice: "Notice" },
};

const sampleContext: DraftingContextResponse = {
  case: structuredClone(sampleLitigation.cases[0]),
  matter: structuredClone(sampleLitigation.matters[0]),
  events: structuredClone(sampleLitigation.events),
  history: [],
  hearings: [],
  documents: [
    {
      folder: "AABCP1234F-Sample Client/AY_2025_26",
      label: "AY 2025-26",
      file_count: 2,
      files: [
        {
          name: "notice-notes.txt",
          path: "notice-notes.txt",
          size_label: "1.0 KB",
          ext: "txt",
          modified: "2026-01-01T09:00:00",
        },
        {
          name: "notice.pdf",
          path: "notice.pdf",
          size_label: "2.0 KB",
          ext: "pdf",
          modified: "2026-01-01T09:00:00",
        },
      ],
    },
  ],
  document_count: 2,
  client_id: "c1",
  client_name: "Sample Client",
};

const sampleOverview: DraftingOverviewResponse = {
  templates: [
    {
      code: "reply_scn",
      title: "Reply to Show Cause Notice",
      forum: "Assessing Officer",
      description: "Respond to a notice under section 142(1).",
      fields: ["client_name", "notice_date"],
      body: "# Reply to Show Cause Notice\n\n{{client_name}}\n",
    },
  ],
  standards: [
    {
      id: "s1",
      title: "Standard heading",
      kind: "clause",
      text: "Before the Assessing Officer: the assessee submits as under.",
    },
    {
      id: "s2",
      title: "Verification",
      kind: "clause",
      text: "I declare that the above is true to the best of my knowledge.",
    },
  ],
  drafts: [
    {
      id: "d1",
      title: "Sample Draft",
      case_uid: CASE_UID,
      matter_id: "m1",
      template_code: "reply_scn",
      created: "01-Jan-2027 10:00",
      updated: "01-Jan-2027 10:05",
      word_count: 7,
      preview: "Sample Draft Hello {{client_name}}",
    },
  ],
  ai: {
    enabled: false,
    ready: false,
    model: "",
  },
};

const sampleDraft: DraftingDraft = {
  id: "d1",
  title: "Sample Draft",
  case_uid: CASE_UID,
  matter_id: "m1",
  template_code: "reply_scn",
  content: SAMPLE_CONTENT,
  created: "01-Jan-2027 10:00",
  updated: "01-Jan-2027 10:05",
  word_count: 7,
  snapshots: [
    { id: "s1", label: "Earlier version", created: "01-Jan-2027 09:00" },
  ],
};

function parseBody(init?: RequestInit): Record<string, unknown> {
  try {
    return JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
  } catch {
    return {};
  }
}

function wordCount(text: string): number {
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/).length : 0;
}

function makeHarness(overrides: Record<string, MockRoute | MockHandler> = {}) {
  const overviewState: DraftingOverviewResponse = structuredClone(sampleOverview);
  const litigationState: LitigationOverviewResponse = structuredClone(sampleLitigation);
  const draftsById: Record<string, DraftingDraft> = {
    d1: structuredClone(sampleDraft),
  };
  const snapshotContents: Record<string, { title: string; content: string }> = {
    s1: { title: "Sample Draft", content: "# Earlier version\n\nRestored body" },
  };
  let snapshotCounter = 0;

  const syncSummary = (draft: DraftingDraft) => {
    const existing = overviewState.drafts.find((item) => item.id === draft.id);
    if (existing) {
      existing.title = draft.title;
      existing.case_uid = draft.case_uid;
      existing.matter_id = draft.matter_id;
      existing.updated = draft.updated;
      existing.word_count = draft.word_count;
    }
  };

  const summaryFor = (draft: DraftingDraft): DraftingDraftSummary => ({
    id: draft.id,
    title: draft.title,
    case_uid: draft.case_uid,
    matter_id: draft.matter_id,
    template_code: draft.template_code,
    created: draft.created,
    updated: draft.updated,
    word_count: draft.word_count,
    preview: draft.content.slice(0, 80),
  });

  const routes: Record<string, MockRoute | MockHandler> = {
    ...defaultAuthenticatedRoutes(),
    "GET /api/drafting/overview": () => ({ body: structuredClone(overviewState) }),
    "GET /api/drafting/context": () => ({ body: structuredClone(sampleContext) }),
    "GET /api/drafting/drafts/{id}": (_init, ctx) => {
      const id = ctx?.params.id ?? "";
      const draft = draftsById[id];
      if (!draft) return { status: 404, body: { detail: "Draft not found" } };
      return { body: { draft: structuredClone(draft) } };
    },
    "POST /api/drafting/drafts": (init) => {
      const body = parseBody(init);
      const template = overviewState.templates.find(
        (item) => item.code === body.template_code,
      );
      const content =
        typeof body.content === "string" ? body.content : (template?.body ?? "");
      const title =
        typeof body.title === "string" && body.title
          ? body.title
          : template?.title || "Untitled draft";
      const created: DraftingDraft = {
        id: "d-new",
        title,
        case_uid: typeof body.case_uid === "string" ? body.case_uid : "",
        matter_id: typeof body.matter_id === "string" ? body.matter_id : "",
        template_code:
          typeof body.template_code === "string" ? body.template_code : "",
        content,
        created: "01-Jan-2027 11:00",
        updated: "01-Jan-2027 11:00",
        word_count: wordCount(content),
        snapshots: [],
      };
      draftsById[created.id] = created;
      overviewState.drafts = [summaryFor(created), ...overviewState.drafts];
      return { status: 201, body: { draft: structuredClone(created) } };
    },
    "PUT /api/drafting/drafts/{id}": (init, ctx) => {
      const id = ctx?.params.id ?? "";
      const existing = draftsById[id];
      if (!existing) return { status: 404, body: { detail: "Draft not found" } };
      const body = parseBody(init);
      const updated: DraftingDraft = {
        ...existing,
        title: typeof body.title === "string" ? body.title : existing.title,
        content: typeof body.content === "string" ? body.content : existing.content,
        case_uid: typeof body.case_uid === "string" ? body.case_uid : existing.case_uid,
        matter_id:
          typeof body.matter_id === "string" ? body.matter_id : existing.matter_id,
        word_count: wordCount(
          typeof body.content === "string" ? body.content : existing.content,
        ),
      };
      draftsById[id] = updated;
      syncSummary(updated);
      return { body: { draft: structuredClone(updated) } };
    },
    "POST /api/drafting/drafts/{id}/snapshots": (init, ctx) => {
      const id = ctx?.params.id ?? "";
      const draft = draftsById[id];
      if (!draft) return { status: 404, body: { detail: "Draft not found" } };
      const body = parseBody(init);
      snapshotCounter += 1;
      const snapshotId = `snap-${snapshotCounter}`;
      const label = typeof body.label === "string" ? body.label : "";
      snapshotContents[snapshotId] = { title: draft.title, content: draft.content };
      draft.snapshots = [
        ...draft.snapshots,
        { id: snapshotId, label, created: "01-Jan-2027 11:30" },
      ];
      draftsById[id] = draft;
      return { body: { draft: structuredClone(draft) } };
    },
    "POST /api/drafting/drafts/{id}/restore": (init, ctx) => {
      const id = ctx?.params.id ?? "";
      const draft = draftsById[id];
      if (!draft) return { status: 404, body: { detail: "Draft not found" } };
      const body = parseBody(init);
      const snapshotId = typeof body.snapshot_id === "string" ? body.snapshot_id : "";
      const snapshot = snapshotContents[snapshotId];
      if (!snapshot) return { status: 404, body: { detail: "Snapshot not found" } };
      const restored: DraftingDraft = {
        ...draft,
        title: snapshot.title,
        content: snapshot.content,
        word_count: wordCount(snapshot.content),
      };
      draftsById[id] = restored;
      syncSummary(restored);
      return { body: { draft: structuredClone(restored) } };
    },
    "POST /api/drafting/drafts/{id}/duplicate": (_init, ctx) => {
      const id = ctx?.params.id ?? "";
      const draft = draftsById[id];
      if (!draft) return { status: 404, body: { detail: "Draft not found" } };
      const copy: DraftingDraft = {
        ...draft,
        id: "d-dup",
        title: `${draft.title} (copy)`,
        snapshots: [],
      };
      draftsById[copy.id] = copy;
      overviewState.drafts = [summaryFor(copy), ...overviewState.drafts];
      return { status: 201, body: { draft: structuredClone(copy) } };
    },
    "DELETE /api/drafting/drafts/{id}": (_init, ctx) => {
      const id = ctx?.params.id ?? "";
      delete draftsById[id];
      overviewState.drafts = overviewState.drafts.filter((item) => item.id !== id);
      return { body: { ok: true } };
    },
    "POST /api/drafting/assist": (init) => {
      const body = parseBody(init);
      const reply: DraftingAssistResponse = {
        reply: `Suggested reply for: ${String(body.question ?? "")}`,
        model: "sample-model",
        used_context: { draft: true, case: true, matter: true, documents: 2 },
      };
      return { body: reply };
    },
    "GET /api/litigation": () => ({ body: structuredClone(litigationState) }),
    "POST /api/litigation/notes": (init) => {
      const body = parseBody(init);
      const caseUid = typeof body.case_uid === "string" ? body.case_uid : "";
      const note = typeof body.note === "string" ? body.note : "";
      const entry = { ts: "01-Jan-2027 12:00", action: "note", label: note };
      litigationState.history = {
        ...litigationState.history,
        [caseUid]: [...(litigationState.history[caseUid] ?? []), entry],
      };
      return { body: { history: litigationState.history[caseUid] ?? [] } };
    },
    "POST /api/litigation/hearings": (init) => {
      const body = parseBody(init);
      const caseUid = typeof body.case_uid === "string" ? body.case_uid : "";
      const dateLabel = typeof body.date_label === "string" ? body.date_label : "";
      litigationState.hearings = {
        ...litigationState.hearings,
        [caseUid]: [...(litigationState.hearings[caseUid] ?? []), dateLabel],
      };
      return { body: { hearings: litigationState.hearings[caseUid] ?? [] } };
    },
    ...overrides,
  };

  mockFetch(routes);
  return { routes, overviewState, litigationState, draftsById, snapshotContents };
}

async function renderDrafting(overrides: Record<string, MockRoute | MockHandler> = {}) {
  const harness = makeHarness(overrides);
  const { element } = wrapWithProviders(<DraftingPage />, "/litigation/drafting");
  const utils = render(element);
  await screen.findByRole("heading", { name: "Litigation Drafting" });
  return { ...harness, ...utils };
}

async function waitForDraftLoaded(content = SAMPLE_CONTENT) {
  await waitFor(() => {
    expect(screen.getByLabelText("Draft content")).toHaveValue(content);
  });
}

function saveButton(): HTMLElement {
  return screen.getByRole("button", { name: "Save" });
}

async function openChecks(user: ReturnType<typeof userEvent.setup>) {
  await user.click(
    screen.getByRole("button", { name: "Before you file checks" }),
  );
  await screen.findByRole("heading", { name: "Before you file" });
}

describe("drafting page", () => {
  it("renders a focused editor, draft list and preview without templates or standards on the page", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    expect(
      screen.getByText(
        "Draft, review and export litigation documents linked to your cases.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to Litigation" })).toHaveAttribute(
      "href",
      "/litigation",
    );
    expect(screen.getByLabelText("Draft title")).toHaveValue("Sample Draft");
    expect(screen.getAllByText(/7 words/).length).toBeGreaterThan(0);
    expect(screen.queryByText("Reply to Show Cause Notice")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Standards" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Case" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Matter" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Linked matter")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Linked case")).toHaveValue(CASE_UID);

    await user.click(screen.getByRole("button", { name: "Preview" }));
    const preview = screen.getByLabelText("Draft preview");
    expect(within(preview).getByText("Hello {{client_name}}")).toBeInTheDocument();
    expect(within(preview).getByRole("heading", { level: 1 })).toHaveTextContent(
      "Sample Draft",
    );

    await user.click(screen.getByRole("button", { name: "Editor" }));
    await user.click(screen.getByRole("button", { name: /Sample Draft/ }));
    expect(screen.getByLabelText("Draft content")).toHaveValue(SAMPLE_CONTENT);
  });

  it("opens the new draft dialog and creates a blank draft", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "New draft" }));
    expect(
      await screen.findByRole("heading", { name: "New draft" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Use template Reply to Show Cause Notice" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Blank draft/ }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/drafting/drafts")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/drafting/drafts")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toMatchObject({ title: "Untitled draft", content: "" });
    await waitFor(() => {
      expect(screen.getByLabelText("Draft content")).toHaveValue("");
    });
  });

  it("creates a draft from a template only through the new draft dialog", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "New draft" }));
    await user.click(
      screen.getByRole("button", {
        name: "Use template Reply to Show Cause Notice",
      }),
    );

    await waitFor(() => {
      expect(callsTo("POST", "/api/drafting/drafts")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/drafting/drafts")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toMatchObject({ template_code: "reply_scn" });

    await waitFor(() => {
      expect(screen.getByLabelText("Draft title")).toHaveValue(
        "Reply to Show Cause Notice",
      );
    });
    expect(screen.getByLabelText("Draft content")).toHaveValue(
      "# Reply to Show Cause Notice\n\n{{client_name}}\n",
    );
    expect(await screen.findByText("Draft created from template.")).toBeInTheDocument();
  });

  it("edits the draft and saves it with the explicit Save button", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    const titleInput = screen.getByLabelText("Draft title");
    await user.clear(titleInput);
    await user.type(titleInput, "Updated title");
    const contentBox = screen.getByLabelText("Draft content");
    await user.clear(contentBox);
    await user.type(contentBox, "Updated content");

    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    expect(saveButton()).toBeEnabled();

    await user.click(saveButton());

    await waitFor(() => {
      expect(callsTo("PUT", "/api/drafting/drafts/d1")).toHaveLength(1);
    });
    const call = callsTo("PUT", "/api/drafting/drafts/d1")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toMatchObject({
      title: "Updated title",
      content: "Updated content",
    });
    await waitFor(() => {
      expect(screen.getByText("Saved")).toBeInTheDocument();
    });
    expect(saveButton()).toBeDisabled();
  });

  it("applies formatting markup and supports find and replace behind a toggle", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "Bold" }));
    const contentBox = screen.getByLabelText("Draft content");
    await waitFor(() => {
      expect((contentBox as HTMLTextAreaElement).value).toContain("**text**");
    });

    expect(screen.queryByLabelText("Find text")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Find/ }));
    await user.type(screen.getByLabelText("Find text"), "text");
    await user.type(screen.getByLabelText("Replace with"), "words");
    await user.click(screen.getByRole("button", { name: "Replace all" }));
    await waitFor(() => {
      expect((contentBox as HTMLTextAreaElement).value).toContain("**words**");
    });

    await user.click(saveButton());
    await waitFor(() => {
      expect(callsTo("PUT", "/api/drafting/drafts/d1")).toHaveLength(1);
    });
  });

  it("saves a snapshot and restores it from the versions dialog", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "Draft actions" }));
    await user.click(
      screen.getByRole("button", { name: /Versions & snapshots/ }),
    );
    await user.type(screen.getByLabelText("Snapshot label"), "Before edits");
    await user.click(screen.getByRole("button", { name: "Save snapshot" }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/drafting/drafts/d1/snapshots")).toHaveLength(1);
    });
    const snapshotCall = callsTo("POST", "/api/drafting/drafts/d1/snapshots")[0];
    expect(snapshotCall.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(snapshotCall.body).toMatchObject({ label: "Before edits" });
    expect(await screen.findByText("Snapshot saved.")).toBeInTheDocument();

    const restoreButtons = screen.getAllByRole("button", { name: "Restore" });
    expect(restoreButtons.length).toBeGreaterThanOrEqual(2);
    await user.click(restoreButtons[0]);

    await waitFor(() => {
      expect(callsTo("POST", "/api/drafting/drafts/d1/restore")).toHaveLength(1);
    });
    const restoreCall = callsTo("POST", "/api/drafting/drafts/d1/restore")[0];
    expect(restoreCall.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(restoreCall.body).toMatchObject({ snapshot_id: "s1" });
    await waitForDraftLoaded("# Earlier version\n\nRestored body");
  });

  it("shows linked case details, linked documents and adds a note in Case", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    expect(
      await screen.findByText(/Sample Client \(AABCP1234F\)/),
    ).toBeInTheDocument();
    expect(screen.getByText("Sample Notice issued")).toBeInTheDocument();
    expect(screen.getByText("Computed guidance, not legal advice.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open case" })).toHaveAttribute(
      "href",
      "/income-tax/proceedings?case=AABCP1234F%3A01%3AAY_2025_26",
    );
    expect(screen.getByText("notice-notes.txt")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "notice-notes.txt" })).toHaveAttribute(
      "href",
      expect.stringContaining("/api/files/download?"),
    );

    await user.click(
      screen.getByText("Add note", { selector: "summary" }),
    );
    await user.type(screen.getByLabelText("Case note"), "Sample note text");
    await user.click(screen.getByRole("button", { name: "Add note" }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/notes")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/litigation/notes")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toMatchObject({
      case_uid: CASE_UID,
      note: "Sample note text",
    });
    expect(await screen.findByText("Note added.")).toBeInTheDocument();
  });

  it("updates only the case link and clears any legacy matter link", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.selectOptions(screen.getByLabelText("Linked case"), "");
    await waitFor(() => {
      expect(callsTo("PUT", "/api/drafting/drafts/d1")).toHaveLength(1);
    });
    const call = callsTo("PUT", "/api/drafting/drafts/d1")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toMatchObject({ case_uid: "", matter_id: "" });
    expect(screen.queryByLabelText("Linked matter")).not.toBeInTheDocument();
    expect(await screen.findByText("No case linked", { selector: "p" })).toBeInTheDocument();
  });

  it("warns about unresolved placeholders in checks and inserts case summary locally", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await openChecks(user);
    expect(
      screen.getByText(/Unresolved placeholders \(1\): \{\{client_name\}\}/),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Done" }));

    await user.click(screen.getByRole("button", { name: "Insert case summary" }));
    await waitFor(() => {
      expect((screen.getByLabelText("Draft content") as HTMLTextAreaElement).value).toContain(
        "## Case summary",
      );
    });
    expect((screen.getByLabelText("Draft content") as HTMLTextAreaElement).value).toContain(
      "Sample Client",
    );
    expect(await screen.findByText("Inserted case summary from linked case.")).toBeInTheDocument();

    await user.click(saveButton());
    await waitFor(() => {
      expect(callsTo("PUT", "/api/drafting/drafts/d1")).toHaveLength(1);
    });
  });

  it("runs pre-filing checks, jumps to placeholders and inserts a verification clause", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await openChecks(user);
    expect(
      screen.getByText(/items need attention before filing|item needs attention before filing/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Add a verification or declaration clause before filing."),
    ).toBeInTheDocument();
    expect(screen.getByText("Add the date of filing to the draft.")).toBeInTheDocument();

    const contentBox = screen.getByLabelText("Draft content") as HTMLTextAreaElement;
    await user.click(
      screen.getByRole("button", { name: "Go to placeholder {{client_name}}" }),
    );
    await waitFor(() => expect(contentBox).toHaveFocus());
    const placeholderStart = SAMPLE_CONTENT.indexOf("{{client_name}}");
    expect(contentBox.selectionStart).toBe(placeholderStart);
    expect(contentBox.selectionEnd).toBe(placeholderStart + "{{client_name}}".length);

    await openChecks(user);
    await user.click(
      screen.getByRole("button", { name: "Insert verification clause" }),
    );
    await waitFor(() => {
      expect(
        (screen.getByLabelText("Draft content") as HTMLTextAreaElement).value,
      ).toContain("I declare that the above is true");
    });
    expect(
      screen.getByText("Verification or declaration clause found."),
    ).toBeInTheDocument();
    expect(screen.getByText("Inserted verification clause.")).toBeInTheDocument();
  });

  it("flags bracket fields and recognises a filing date and verification words", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    const contentBox = screen.getByLabelText("Draft content");
    fireEvent.change(contentBox, {
      target: {
        value:
          "Reply for [Client name] dated 02-Jan-2027. Verification: I declare the facts are true.",
      },
    });
    await waitFor(() => {
      expect(
        (screen.getByLabelText("Draft content") as HTMLTextAreaElement).value,
      ).toContain("[Client name]");
    });

    await openChecks(user);
    expect(
      screen.getByText(/Unresolved bracket fields \(1\): \[Client name\]/),
    ).toBeInTheDocument();
    expect(screen.getByText("A filing date appears in the draft.")).toBeInTheDocument();
    expect(
      screen.getByText("Verification or declaration clause found."),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Go to bracket field [Client name]" }),
    );
    await waitFor(() => expect(screen.getByLabelText("Draft content")).toHaveFocus());
  });

  it("switches between Editor, Split and Preview modes and renders markdown safely", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    expect(screen.getByLabelText("Draft content")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editor" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    await user.click(screen.getByRole("button", { name: "Split" }));
    expect(screen.getByLabelText("Draft content")).toBeInTheDocument();
    expect(screen.getByLabelText("Draft preview")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect(screen.getByRole("button", { name: "Preview" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.queryByLabelText("Draft content")).not.toBeInTheDocument();
    expect(screen.getByText("Hello {{client_name}}")).toBeInTheDocument();
    const headings = screen.getAllByRole("heading", { level: 1 });
    expect(headings.some((node) => node.textContent === "Sample Draft")).toBe(true);

    await user.click(screen.getByRole("button", { name: "Editor" }));
    expect(screen.getByRole("button", { name: "Editor" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByLabelText("Draft content")).toBeInTheDocument();
    expect(screen.queryByLabelText("Draft preview")).not.toBeInTheDocument();
  });

  it("shows AI helper off state with a link to settings", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "AI helper" }));
    expect(await screen.findByText("AI helper is off")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open AI helper settings" }),
    ).toHaveAttribute("href", "/settings?section=ai");
  });

  it("sends draft and linked context to the AI helper and inserts its reply", async () => {
    const user = userEvent.setup();
    const overviewWithAI = structuredClone(sampleOverview);
    overviewWithAI.ai = { enabled: true, ready: true, model: "sample-model" };
    await renderDrafting({
      "GET /api/drafting/overview": () => ({ body: structuredClone(overviewWithAI) }),
    });
    await waitForDraftLoaded();

    const input = await screen.findByLabelText("Ask the AI helper");
    await user.type(input, "Tighten the first paragraph");
    await user.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/drafting/assist")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/drafting/assist")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toMatchObject({
      draft_id: "d1",
      title: "Sample Draft",
      content: SAMPLE_CONTENT,
      case_uid: CASE_UID,
      question: "Tighten the first paragraph",
    });
    expect(call.body).not.toHaveProperty("matter_id");

    expect(
      await screen.findByText("Suggested reply for: Tighten the first paragraph"),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Insert at cursor" }));
    await waitFor(() => {
      expect(
        (screen.getByLabelText("Draft content") as HTMLTextAreaElement).value,
      ).toContain("Suggested reply for: Tighten the first paragraph");
    });
    expect(await screen.findByText("Inserted suggestion into the draft.")).toBeInTheDocument();
  });

  it("prints only the draft document through a body-level print root", async () => {
    const user = userEvent.setup();
    const originalPrint = window.print;
    const captured: {
      found: boolean;
      parentIsBody: boolean;
      outsideAppRoot: boolean;
      text: string;
      headingCount: number;
    } = {
      found: false,
      parentIsBody: false,
      outsideAppRoot: false,
      text: "",
      headingCount: 0,
    };
    const printSpy = vi.fn(() => {
      const root = document.querySelector(".draft-print-root");
      captured.found = Boolean(root);
      captured.parentIsBody = root?.parentElement === document.body;
      captured.outsideAppRoot = Boolean(root) && root?.closest("#root") === null;
      captured.text = root?.textContent ?? "";
      captured.headingCount = root?.querySelectorAll("h1").length ?? 0;
    });
    window.print = printSpy;
    try {
      await renderDrafting();
      await waitForDraftLoaded();

      await user.click(screen.getByRole("button", { name: "Export" }));
      await user.click(screen.getByRole("button", { name: "Print" }));

      await waitFor(() => expect(printSpy).toHaveBeenCalledTimes(1));
      expect(captured.found).toBe(true);
      expect(captured.parentIsBody).toBe(true);
      expect(captured.outsideAppRoot).toBe(true);
      expect(captured.text).toContain("Sample Draft");
      expect(captured.text).toContain("Hello {{client_name}}");
      expect(captured.headingCount).toBe(1);
      await waitFor(() => {
        expect(document.querySelector(".draft-print-root")).toBeNull();
      });
    } finally {
      window.print = originalPrint;
    }
  });

  it("shows a save error alert when saving fails", async () => {
    const user = userEvent.setup();
    await renderDrafting({
      "PUT /api/drafting/drafts/{id}": {
        status: 500,
        body: { detail: "Disk full" },
      },
    });
    await waitForDraftLoaded();

    const contentBox = screen.getByLabelText("Draft content");
    await user.clear(contentBox);
    await user.type(contentBox, "Updated content");
    await user.click(saveButton());

    expect(await screen.findByText("Could not save draft")).toBeInTheDocument();
    expect(screen.getAllByText("Disk full").length).toBeGreaterThan(0);
    expect(screen.getByText("Save failed: Disk full")).toBeInTheDocument();
  });

  it("shows an overview error alert and refetches with Try again", async () => {
    const user = userEvent.setup();
    let overviewCalls = 0;
    await renderDrafting({
      "GET /api/drafting/overview": () => {
        overviewCalls += 1;
        if (overviewCalls === 1) {
          return { status: 500, body: { detail: "Overview unavailable" } };
        }
        return { body: structuredClone(sampleOverview) };
      },
    });

    expect(await screen.findByText("Could not load drafting workspace")).toBeInTheDocument();
    expect(screen.getByText("Overview unavailable")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(() => {
      expect(callsTo("GET", "/api/drafting/overview").length).toBe(2);
    });
    expect(await screen.findByRole("button", { name: /Sample Draft/ })).toBeInTheDocument();
    await waitForDraftLoaded();
  });
});
