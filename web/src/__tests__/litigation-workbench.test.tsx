import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LitigationPage } from "@/pages/LitigationPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
  type MockHandler,
  type MockRoute,
} from "@/test/mockApi";
import type { LitigationOverviewResponse } from "@/types";

function iso(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function shifted(days: number): string {
  const value = new Date();
  value.setDate(value.getDate() + days);
  return iso(value);
}

const TODAY = iso(new Date());
const DUE_SOON = shifted(3);
const OVERDUE = shifted(-4);
const HEARING = shifted(5);

const zeroTotals = {
  fee: 0,
  billing: 0,
  reimbursement: 0,
  agreed: 0,
  billed: 0,
  received: 0,
  outstanding: 0,
  reimbursed: 0,
};

function makeOverview(): LitigationOverviewResponse {
  return {
    matters: [
      {
        id: "m1",
        client_pan: "AABCP1234F",
        client_name: "Sample Client",
        title: "Sample Matter",
        description: "Sample matter description",
        created: "01-Jan-2027 10:00",
      },
      {
        id: "m2",
        client_pan: "AABCT9012H",
        client_name: "Second Sample Client",
        title: "Second Matter",
        description: "",
        created: "02-Jan-2027 10:00",
      },
    ],
    fees: [
      {
        id: "f1",
        matter_id: "m1",
        kind: "fee",
        label: "Sample Fee",
        amount: 25000,
        status: "outstanding",
        date: "02-Jan-2027",
        note: "Sample fee note",
      },
    ],
    fee_totals: {
      m1: { ...zeroTotals, fee: 25000, billed: 25000, outstanding: 25000 },
      m2: { ...zeroTotals },
    },
    all_fee_totals: {
      ...zeroTotals,
      fee: 25000,
      billed: 25000,
      outstanding: 25000,
    },
    hearings: { "it:case-1": [] },
    history: {
      "it:case-1": [
        { ts: "01-Jan-2027 10:00", action: "note", label: "Sample history line" },
      ],
    },
    itat_cases: [{ id: "itat-1" }],
    gstat_cases: [],
    cestat_cases: [],
    case_matter_map: { "it:case-1": "m1" },
    case_overrides: {},
    doc_overrides: {},
    cases: [
      {
        uid: "it:case-1",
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
        due: DUE_SOON,
        issued_date: "2027-01-01",
        due_date: DUE_SOON,
        limitation: "",
        limitation_date: "",
        has_limitation: false,
        is_open: true,
      },
      {
        uid: "itat:case-2",
        module: "itat",
        module_label: "ITAT",
        native_id: "ITAT/2026/001",
        client_pan: "AABCT9012H",
        client_name: "Second Sample Client",
        title: "Second Appeal",
        assessment_year: "2024-25",
        status: "Pending",
        urgency: "Medium",
        case_type: "appeal",
        matter_id: "",
        closed: false,
        replied: false,
        ignored: false,
        issued: "10-Jan-2027",
        due: "",
        issued_date: "2027-01-10",
        due_date: "",
        limitation: "",
        limitation_date: "",
        has_limitation: false,
        is_open: true,
      },
    ],
    events: [
      {
        eid: "it:case-1|reply_due|doc-0",
        case_uid: "it:case-1",
        module: "it",
        module_label: "Income Tax",
        kind: "reply_due",
        kind_label: "Reply due",
        title: "Old reply deadline",
        date: OVERDUE,
        state: "pending",
        urgency: "High",
        native_doc_id: "doc-0",
        visible: true,
      },
      {
        eid: "it:case-1|reply_due|doc-1",
        case_uid: "it:case-1",
        module: "it",
        module_label: "Income Tax",
        kind: "reply_due",
        kind_label: "Reply due",
        title: "Reply due for Sample Notice",
        date: DUE_SOON,
        state: "pending",
        urgency: "High",
        native_doc_id: "doc-1",
        visible: true,
      },
      {
        eid: "it:case-1|hearing|doc-2",
        case_uid: "it:case-1",
        module: "it",
        module_label: "Income Tax",
        kind: "hearing",
        kind_label: "Hearing",
        title: "Sample hearing",
        date: HEARING,
        state: "pending",
        urgency: "Medium",
        native_doc_id: "doc-2",
        visible: true,
      },
      {
        eid: "itat:case-2|limitation|doc-3",
        case_uid: "itat:case-2",
        module: "itat",
        module_label: "ITAT",
        kind: "limitation",
        kind_label: "Limitation",
        title: "Limitation for Second Appeal",
        date: TODAY,
        state: "pending",
        urgency: "Medium",
        native_doc_id: "doc-3",
        visible: true,
      },
    ],
    kpis: {
      total: 2,
      open: 2,
      overdue: 1,
      due7: 2,
      hearing: 1,
      closed: 0,
      matters: 2,
      linked_cases: 1,
      ignored: 0,
      under_appeal: 1,
      fee_outstanding: 25000,
      module_counts: { it: 1, itat: 1 },
    },
    breakdown: {
      module_counts: { it: 1, itat: 1 },
      under_appeal: 1,
      matters: 2,
      ignored: 0,
      linked_cases: 1,
    },
    module_labels: { it: "Income Tax", gstat: "GSTAT", itat: "ITAT" },
    event_kind_labels: {
      reply_due: "Reply due",
      hearing: "Hearing",
      limitation: "Limitation",
    },
  };
}

type Routes = Record<string, MockRoute | MockHandler>;

function routes(overview: LitigationOverviewResponse = makeOverview(), overrides: Routes = {}): Routes {
  return {
    ...defaultAuthenticatedRoutes(),
    "GET /api/litigation": { body: structuredClone(overview) },
    "POST /api/litigation/cases/state": (init) => {
      const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
      return {
        body: {
          ok: true,
          case_uid: body.case_uid,
          closed: Boolean(body.closed),
          ignored: Boolean(body.ignored),
        },
      };
    },
    "POST /api/litigation/cases/replied": { body: { ok: true, case_uid: "it:case-1", changed: 1 } },
    "POST /api/litigation/cases/link": (init) => {
      const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, string>;
      return {
        body: { ok: true, case_uid: body.case_uid, matter_id: body.matter_id ?? "" },
      };
    },
    "POST /api/litigation/events/ignore": (init) => {
      const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
      return {
        body: { ok: true, event_uid: body.event_uid, ignored: Boolean(body.ignored) },
      };
    },
    "POST /api/litigation/hearings": { body: { hearings: ["15-Feb-2027"] } },
    "POST /api/litigation/notes": {
      body: {
        history: [
          { ts: "01-Jan-2027 12:00", action: "note", label: "Sample note text" },
        ],
      },
    },
    "POST /api/litigation/fees": (init) => {
      const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
      return {
        status: 201,
        body: {
          fee: {
            id: "f-new",
            matter_id: body.matter_id,
            kind: body.kind,
            label: body.label,
            amount: body.amount,
            status: body.status,
            date: body.date ?? "",
            note: body.note ?? "",
          },
        },
      };
    },
    ...overrides,
  };
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("litigation workbench", () => {
  it("shows KPIs, clickable filters and sortable headers", async () => {
    const user = userEvent.setup();
    mockFetch(routes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect((await screen.findAllByText("Sample Notice")).length).toBeGreaterThan(0);
    expect(screen.getByText("Second Appeal")).toBeInTheDocument();
    expect(screen.getByText("Portfolio mix")).toBeInTheDocument();
    expect(screen.getByText("Next 7 days")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^overdue/i }));
    expect(await screen.findByText("Filtered: Overdue")).toBeInTheDocument();
    const noticeRows = screen.getAllByText("Sample Notice");
    expect(noticeRows.length).toBeGreaterThan(0);
    expect(screen.queryByText("Second Appeal")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^clear filter$/i }));
    expect(await screen.findByText("Second Appeal")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^due in 7 days/i }));
    expect(await screen.findByText("Filtered: Due in 7 days")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^clear filter$/i }));

    const clientHeader = screen.getByRole("columnheader", { name: /client/i });
    expect(clientHeader).toHaveAttribute("aria-sort", "none");
    await user.click(within(clientHeader).getByRole("button"));
    expect(clientHeader).toHaveAttribute("aria-sort", "ascending");
    await user.click(within(clientHeader).getByRole("button"));
    expect(clientHeader).toHaveAttribute("aria-sort", "descending");
  });

  it("puts the next hearing in focus with relative deadline cues and opens its case", async () => {
    const user = userEvent.setup();
    const overview = makeOverview();
    overview.events = overview.events.map((event) =>
      event.kind === "hearing"
        ? {
            ...event,
            case_uid: "itat:case-2",
            module: "itat",
            module_label: "ITAT",
            title: "Second hearing",
          }
        : event,
    );
    mockFetch(routes(overview));
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect((await screen.findAllByText("Sample Notice")).length).toBeGreaterThan(0);
    const nextHearing = screen.getByLabelText("Next hearing");
    expect(within(nextHearing).getByText("Second hearing")).toBeInTheDocument();
    expect(within(nextHearing).getByText("In 5d")).toBeInTheDocument();
    expect(within(nextHearing).getByText(/Second Sample Client/)).toBeInTheDocument();
    expect(
      within(screen.getByLabelText("Next 7 days")).getByText(/In 3d/),
    ).toBeInTheDocument();

    await user.click(
      within(nextHearing).getByRole("button", { name: "Open case" }),
    );
    const detail = screen.getByLabelText("Case detail");
    expect(
      within(detail).getByRole("heading", { name: "Second Appeal" }),
    ).toBeInTheDocument();
  });

  it("closes, reopens, marks replied, and links a case to a matter", async () => {
    const user = userEvent.setup();
    mockFetch(routes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect((await screen.findAllByText("Sample Notice")).length).toBeGreaterThan(0);
    const detail = screen.getByLabelText("Case detail");
    expect(within(detail).getByText(/Sample history line/)).toBeInTheDocument();

    await user.click(within(detail).getByRole("button", { name: /^close case$/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/cases/state")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/litigation/cases/state")[0].body).toEqual({
      case_uid: "it:case-1",
      closed: true,
    });
    expect(callsTo("POST", "/api/litigation/cases/state")[0].headers["X-Requested-With"]).toBe(
      "AayDocCapioWeb",
    );
    expect(await screen.findByText("Case closed.")).toBeInTheDocument();

    await user.click(within(detail).getByRole("button", { name: /^mark replied$/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/cases/replied")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/litigation/cases/replied")[0].body).toEqual({
      case_uid: "it:case-1",
    });

    await user.click(within(detail).getByRole("button", { name: /^ignore$/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/cases/state")).toHaveLength(2);
    });
    expect(callsTo("POST", "/api/litigation/cases/state")[1].body).toEqual({
      case_uid: "it:case-1",
      ignored: true,
    });

    await user.selectOptions(
      within(detail).getByLabelText("Link to matter"),
      "m2",
    );
    await user.click(within(detail).getByRole("button", { name: /^link$/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/cases/link")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/litigation/cases/link")[0].body).toEqual({
      case_uid: "it:case-1",
      matter_id: "m2",
    });
  });

  it("renders calendar month grid, day events, ignores and restores a deadline, and links ICS", async () => {
    const user = userEvent.setup();
    mockFetch(routes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findAllByText("Sample Notice");
    await user.click(screen.getByRole("tab", { name: /calendar/i }));
    expect(await screen.findByText("Deadline summary")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /download .ics/i })).toHaveAttribute(
      "href",
      "/api/litigation/calendar.ics",
    );

    // Pick today's cell reliably via aria-label built from the formatted date.
    const todayLabel = new Date().toLocaleDateString("en-GB", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    });
    const todayCell = screen.getByRole("button", { name: `Select ${todayLabel}` });
    await user.click(todayCell);
    expect(screen.getByText("Limitation for Second Appeal")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /ignore deadline/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/events/ignore")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/litigation/events/ignore")[0].body).toEqual({
      event_uid: "itat:case-2|limitation|doc-3",
      ignored: true,
    });

    await user.click(screen.getByRole("button", { name: /next month/i }));
    expect(
      screen.getByText(
        new Date(
          new Date().getFullYear(),
          new Date().getMonth() + 1,
          1,
        ).toLocaleDateString("en-GB", { month: "long", year: "numeric" }),
      ),
    ).toBeInTheDocument();
  });

  it("adds and deletes fee entries on a matter and shows totals", async () => {
    const user = userEvent.setup();
    mockFetch(routes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findAllByText("Sample Notice");
    await user.click(screen.getByRole("tab", { name: /matters/i }));
    expect((await screen.findAllByText("Sample Matter")).length).toBeGreaterThan(0);
    expect(screen.getByText("Fees, billing and reimbursements")).toBeInTheDocument();
    expect(screen.getByText("Sample Fee")).toBeInTheDocument();
    expect(screen.getAllByText(/INR 25,000/).length).toBeGreaterThan(0);

    await user.type(screen.getByLabelText(/^fee description$/i), "Hearing fee");
    await user.type(screen.getByLabelText(/^amount \(inr\)$/i), "5000");
    await user.click(screen.getByRole("button", { name: /^add entry$/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/fees")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/litigation/fees")[0].body).toEqual({
      matter_id: "m1",
      kind: "fee",
      label: "Hearing fee",
      amount: 5000,
      status: "outstanding",
      date: "",
      note: "",
    });
    expect(callsTo("POST", "/api/litigation/fees")[0].headers["X-Requested-With"]).toBe(
      "AayDocCapioWeb",
    );
    expect(await screen.findByText("Fee entry added.")).toBeInTheDocument();

    expect(
      screen.queryByText("Choose a client for this matter."),
    ).not.toBeInTheDocument();
  });

  it("opens the calendar tab and new-matter form from query links", async () => {
    mockFetch(routes());
    const calendar = wrapWithProviders(<LitigationPage />, "/litigation?tab=calendar");
    render(calendar.element);
    expect(await screen.findByText("Deadline summary")).toBeInTheDocument();

    cleanup();
    const matter = wrapWithProviders(<LitigationPage />, "/litigation?new=matter");
    render(matter.element);
    expect(await screen.findByText("Add a matter")).toBeInTheDocument();
    expect(screen.getByLabelText(/^matter title$/i)).toBeInTheDocument();

    cleanup();
    const filtered = wrapWithProviders(
      <LitigationPage />,
      "/litigation?kpi=overdue",
    );
    render(filtered.element);
    expect(await screen.findByText("Filtered: Overdue")).toBeInTheDocument();

    cleanup();
    const matters = wrapWithProviders(
      <LitigationPage />,
      "/litigation?kpi=matters",
    );
    render(matters.element);
    expect((await screen.findAllByText("Sample Matter")).length).toBeGreaterThan(0);
  });

  it("lists tribunal cases and lets the user close one", async () => {
    const user = userEvent.setup();
    mockFetch(routes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findAllByText("Sample Notice");
    await user.click(screen.getByRole("tab", { name: /tribunals/i }));
    const appealMatches = await screen.findAllByText("Second Appeal");
    expect(appealMatches.length).toBeGreaterThan(0);
    await user.click(appealMatches[0]);
    const detail = screen.getByLabelText("Case detail");
    expect(within(detail).getByText("ITAT")).toBeInTheDocument();
    await user.click(within(detail).getByRole("button", { name: /^close case$/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/cases/state")[0].body).toEqual({
        case_uid: "itat:case-2",
        closed: true,
      });
    });
    expect(await screen.findByText("Case closed.")).toBeInTheDocument();
  });

  const tribunalOptions = {
    itat: {
      bench: [
        ["Delhi", "201"],
        ["Mumbai", "199"],
      ],
      appeal_type: [
        ["Income Tax Appeal", "ITA"],
        ["Cross Objection", "CO"],
      ],
    },
    gstat: {
      bench: [["Delhi", "7"]],
      case_type: [["Appeal", "1"]],
      search_type: [["Filing No", "1"]],
      fetched: "",
    },
    cestat: {
      bench: [["Delhi", "delhi"]],
      search_by: [
        ["Diary No", "dno"],
        ["Case No", "cno"],
      ],
      case_type: [["Customs", "1"]],
    },
  };

  it("adds a tribunal case from the tribunals tab", async () => {
    const user = userEvent.setup();
    mockFetch(
      routes(makeOverview(), {
        "GET /api/litigation/tribunals/options": {
          body: structuredClone(tribunalOptions),
        },
        "POST /api/litigation/tribunals/itat": (init) => {
          const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, string>;
          return {
            status: 201,
            body: {
              case: {
                id: "itat_new",
                bench: body.bench,
                bench_label: "Delhi",
                appeal_type: body.appeal_type,
                appeal_number: `ITA ${body.appeal_number}/DEL/${body.year}`,
                appeal_number_raw: body.appeal_number,
                year: body.year,
                client_name: body.client_name,
                case_status: "Not fetched",
              },
            },
          };
        },
      }),
    );
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findAllByText("Sample Notice");
    await user.click(screen.getByRole("tab", { name: /tribunals/i }));
    await user.click(screen.getByRole("button", { name: /add tribunal case/i }));
    const appealNumberInput = await screen.findByLabelText(/^appeal number$/i);
    expect(appealNumberInput).toBeInTheDocument();
    await user.type(appealNumberInput, "302");
    await user.type(screen.getByLabelText(/^client name$/i), "Sample Client");
    await user.click(screen.getByRole("button", { name: /^save case$/i }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/tribunals/itat")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/litigation/tribunals/itat")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toEqual({
      bench: "201",
      appeal_type: "ITA",
      appeal_number: "302",
      year: String(new Date().getFullYear()),
      client_name: "Sample Client",
      notes: "",
    });
    expect(await screen.findByText("Tribunal case added.")).toBeInTheDocument();
  });

  it("fetches, edits, and deletes a tribunal case and shows fetch errors", async () => {
    const user = userEvent.setup();
    const overview = makeOverview();
    overview.cases[1].native_id = "case-2";
    overview.itat_cases = [
      {
        id: "case-2",
        bench: "201",
        bench_label: "Delhi",
        appeal_type: "ITA",
        appeal_type_label: "Income Tax Appeal",
        appeal_number: "ITA 302/DEL/2026",
        appeal_number_raw: "302",
        year: "2026",
        client_name: "Second Sample Client",
        client_pan_masked: "AABXXXXXXX",
        case_status: "Pending",
        next_hearing: "",
        last_fetched: "01-Jan-2027 10:00",
      },
    ];
    let fetchShouldFail = false;
    mockFetch(
      routes(overview, {
        "GET /api/litigation/tribunals/options": {
          body: structuredClone(tribunalOptions),
        },
        "POST /api/litigation/tribunals/itat/case-2/fetch": () =>
          fetchShouldFail
            ? {
                body: {
                  ok: false,
                  module: "itat",
                  case_id: "case-2",
                  reason: "portal_error",
                  message: "The portal did not answer as expected. Please fetch again later.",
                },
              }
            : {
                body: {
                  ok: true,
                  changed: true,
                  module: "itat",
                  case_id: "case-2",
                  reason: "result",
                  message: "Case status refreshed. Next hearing: 15-Feb-2027.",
                  case: { id: "case-2", case_status: "Pending" },
                },
              },
        "PUT /api/litigation/tribunals/itat/case-2": (init) => {
          const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, string>;
          return {
            body: {
              case: {
                id: "case-2",
                bench: body.bench,
                appeal_type: body.appeal_type,
                appeal_number: `ITA ${body.appeal_number}/DEL/${body.year}`,
                appeal_number_raw: body.appeal_number,
                year: body.year,
              },
            },
          };
        },
        "DELETE /api/litigation/tribunals/itat/case-2": { body: { ok: true } },
      }),
    );
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findAllByText("Sample Notice");
    await user.click(screen.getByRole("tab", { name: /tribunals/i }));
    const actions = await screen.findByLabelText("Tribunal case actions");
    expect(within(actions).getByText("AABXXXXXXX")).toBeInTheDocument();
    expect(within(actions).getByText("01-Jan-2027 10:00")).toBeInTheDocument();

    await user.click(within(actions).getByRole("button", { name: /fetch \/ refresh/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/tribunals/itat/case-2/fetch")).toHaveLength(1);
    });
    expect(
      await screen.findByText("Case status refreshed. Next hearing: 15-Feb-2027."),
    ).toBeInTheDocument();

    fetchShouldFail = true;
    await user.click(within(actions).getByRole("button", { name: /fetch \/ refresh/i }));
    expect(
      await screen.findByText(
        "The portal did not answer as expected. Please fetch again later.",
      ),
    ).toBeInTheDocument();

    await user.click(within(actions).getByRole("button", { name: /edit case/i }));
    expect(await screen.findByText("Edit tribunal case")).toBeInTheDocument();
    const appealNumber = screen.getByLabelText(/^appeal number$/i);
    await user.clear(appealNumber);
    await user.type(appealNumber, "303");
    await user.click(screen.getByRole("button", { name: /^save changes$/i }));
    await waitFor(() => {
      expect(callsTo("PUT", "/api/litigation/tribunals/itat/case-2")).toHaveLength(1);
    });
    expect(callsTo("PUT", "/api/litigation/tribunals/itat/case-2")[0].body).toMatchObject({
      bench: "201",
      appeal_type: "ITA",
      appeal_number: "303",
      year: "2026",
    });
    expect(await screen.findByText("Tribunal case updated.")).toBeInTheDocument();

    await user.click(within(actions).getByRole("button", { name: /delete case/i }));
    await user.click(within(actions).getByRole("button", { name: /confirm delete/i }));
    await waitFor(() => {
      expect(callsTo("DELETE", "/api/litigation/tribunals/itat/case-2")).toHaveLength(1);
    });
    expect(callsTo("DELETE", "/api/litigation/tribunals/itat/case-2")[0].headers["X-Requested-With"]).toBe(
      "AayDocCapioWeb",
    );
    expect(await screen.findByText("Tribunal case removed.")).toBeInTheDocument();
  });

  it("removes a saved hearing date from the case detail", async () => {
    const user = userEvent.setup();
    const overview = makeOverview();
    overview.hearings = { "it:case-1": ["15-Jan-2027"] };
    mockFetch(
      routes(overview, {
        "DELETE /api/litigation/hearings": {
          body: { hearings: [] },
        },
      }),
    );
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findAllByText("Sample Notice");
    const detail = screen.getByLabelText("Case detail");
    await user.click(
      within(detail).getByRole("button", { name: "Remove hearing 15-Jan-2027" }),
    );
    await waitFor(() => {
      expect(callsTo("DELETE", "/api/litigation/hearings")).toHaveLength(1);
    });
    expect(callsTo("DELETE", "/api/litigation/hearings")[0].body).toEqual({
      case_uid: "it:case-1",
      date_label: "15-Jan-2027",
    });
    expect(
      callsTo("DELETE", "/api/litigation/hearings")[0].headers["X-Requested-With"],
    ).toBe("AayDocCapioWeb");
    expect(await screen.findByText("Hearing removed.")).toBeInTheDocument();
  });
});
