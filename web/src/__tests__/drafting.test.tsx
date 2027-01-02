import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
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
  return screen.getAllByRole("button", { name: "Save" })[0];
}

describe("drafting page", () => {
  it("renders the header, draft list and loads the selected draft with preview", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    expect(
      screen.getByText(
        "Draft, review and export litigation documents linked to your cases and matters.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to Litigation" })).toHaveAttribute(
      "href",
      "/litigation",
    );
    expect(screen.getByLabelText("Draft title")).toHaveValue("Sample Draft");
    expect(screen.getAllByText(/7 words/).length).toBeGreaterThan(0);

    const preview = screen.getByLabelText("Draft preview");
    expect(within(preview).getByText("Hello {{client_name}}")).toBeInTheDocument();
    expect(within(preview).getByRole("heading", { level: 1 })).toHaveTextContent(
      "Sample Draft",
    );

    await user.click(screen.getByRole("button", { name: /Sample Draft/ }));
    expect(screen.getByLabelText("Draft content")).toHaveValue(SAMPLE_CONTENT);
  });

  it("creates a draft from a template and selects the created draft", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "Use template" }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/drafting/drafts")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/drafting/drafts")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toMatchObject({
      template_code: "reply_scn",
      case_uid: CASE_UID,
      matter_id: "m1",
    });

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

  it("creates a blank draft with the expected payload", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "New blank draft" }));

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

  it("inserts a standard clause and formatting markup", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "Bold" }));
    const contentBox = screen.getByLabelText("Draft content");
    await waitFor(() => {
      expect((contentBox as HTMLTextAreaElement).value).toContain("**text**");
    });

    await user.click(screen.getByRole("button", { name: "Standards" }));
    expect(
      screen.getByText("Before the Assessing Officer: the assessee submits as under."),
    ).toBeInTheDocument();
    const insertButtons = screen.getAllByRole("button", { name: "Insert" });
    await user.click(insertButtons[0]);
    await waitFor(() => {
      expect((contentBox as HTMLTextAreaElement).value).toContain(
        "Before the Assessing Officer: the assessee submits as under.",
      );
    });
    expect((contentBox as HTMLTextAreaElement).value).toContain("**text**");

    await user.click(saveButton());
    await waitFor(() => {
      expect(callsTo("PUT", "/api/drafting/drafts/d1")).toHaveLength(1);
    });
    const savedBody = callsTo("PUT", "/api/drafting/drafts/d1")[0].body as Record<
      string,
      unknown
    >;
    expect(String(savedBody.content)).toContain(
      "Before the Assessing Officer: the assessee submits as under.",
    );
  });

  it("saves a snapshot and restores it through the snapshot endpoint", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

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

  it("shows the linked case summary and events in Sources and adds a note", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    expect(
      await screen.findByText(/Client: Sample Client \(AABCP1234F\)/),
    ).toBeInTheDocument();
    expect(screen.getByText("Sample Notice issued")).toBeInTheDocument();
    expect(screen.getByText(/Notice · open/)).toBeInTheDocument();
    expect(screen.getByText("Computed guidance, not legal advice.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open case" })).toHaveAttribute(
      "href",
      "/income-tax/proceedings?case=AABCP1234F%3A01%3AAY_2025_26",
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

  it("warns about unresolved placeholders in the checklist and inserts local helper text", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "Checklist" }));
    expect(
      screen.getByText(/Unresolved placeholders \(1\): \{\{client_name\}\}/),
    ).toBeInTheDocument();
    expect(screen.getByText("Draft helper")).toBeInTheDocument();
    expect(screen.getByText(/No AI service is used/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Insert case summary" }));
    await waitFor(() => {
      expect((screen.getByLabelText("Draft content") as HTMLTextAreaElement).value).toContain(
        "## Case summary",
      );
    });
    expect((screen.getByLabelText("Draft content") as HTMLTextAreaElement).value).toContain(
      "Sample Client",
    );

    await user.click(saveButton());
    await waitFor(() => {
      expect(callsTo("PUT", "/api/drafting/drafts/d1")).toHaveLength(1);
    });
  });

  it("runs pre-filing checks, jumps to placeholders and inserts a verification clause", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    await user.click(screen.getByRole("button", { name: "Checklist" }));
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

    await user.click(screen.getByRole("button", { name: "Checklist" }));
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

  it("switches between Split, Editor and Preview modes and renders markdown safely", async () => {
    const user = userEvent.setup();
    await renderDrafting();
    await waitForDraftLoaded();

    expect(screen.getByLabelText("Draft content")).toBeInTheDocument();
    expect(screen.getByLabelText("Draft preview")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Split" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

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
});
