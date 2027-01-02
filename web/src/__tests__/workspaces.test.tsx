import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LitigationPage } from "@/pages/LitigationPage";
import { MailDocsPage } from "@/pages/MailDocsPage";
import { ActivityLogPage } from "@/pages/ActivityLogPage";
import { HelpPage } from "@/pages/HelpPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  makeSampleJob,
  mockFetch,
  wrapWithProviders,
  type MockHandler,
  type MockRoute,
} from "@/test/mockApi";
import type { Job, JobSummary, LitigationOverviewResponse, MailOptionsResponse, MailScanResponse, MailSendResponse } from "@/types";

const emptyFeeTotals = {
  fee: 0,
  billing: 0,
  reimbursement: 0,
  agreed: 0,
  billed: 0,
  received: 0,
  outstanding: 0,
  reimbursed: 0,
};

const sampleCase = {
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
  issued: "01-Jan-2026",
  due: "31-Jan-2026",
  issued_date: "2026-01-01",
  due_date: "2026-01-31",
  limitation: "",
  limitation_date: "",
  has_limitation: false,
  is_open: true,
};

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
  fees: [
    {
      id: "f1",
      matter_id: "m1",
      kind: "fee",
      label: "Sample Fee",
      amount: 25000,
      status: "outstanding",
      date: "02-Jan-2026",
      note: "Sample fee note",
    },
  ],
  fee_totals: {
    m1: { ...emptyFeeTotals, fee: 25000, billed: 25000, outstanding: 25000 },
  },
  all_fee_totals: {
    ...emptyFeeTotals,
    fee: 25000,
    billed: 25000,
    outstanding: 25000,
  },
  hearings: { "it:case-1": ["10-Jan-2026"] },
  history: {
    "it:case-1": [
      { ts: "01-Jan-2026 10:00", action: "note", label: "Sample history line" },
    ],
  },
  itat_cases: [{ id: "itat-1" }],
  gstat_cases: [],
  cestat_cases: [],
  case_matter_map: { "it:case-1": "m1" },
  case_overrides: {},
  doc_overrides: {},
  cases: [sampleCase],
  events: [
    {
      eid: "it:case-1|reply_due|doc-1",
      case_uid: "it:case-1",
      module: "it",
      module_label: "Income Tax",
      kind: "reply_due",
      kind_label: "Reply due",
      title: "Reply due for Sample Notice",
      date: "2026-01-31",
      state: "pending",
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
    fee_outstanding: 25000,
    module_counts: { it: 1 },
  },
  breakdown: {
    module_counts: { it: 1 },
    under_appeal: 0,
    matters: 1,
    ignored: 0,
    linked_cases: 1,
  },
  module_labels: { it: "Income Tax", gst: "GST" },
  event_kind_labels: { reply_due: "Reply due", hearing: "Hearing" },
};

const emptyLitigation: LitigationOverviewResponse = {
  matters: [],
  fees: [],
  fee_totals: {},
  all_fee_totals: { ...emptyFeeTotals },
  hearings: {},
  history: {},
  itat_cases: [],
  gstat_cases: [],
  cestat_cases: [],
  case_matter_map: {},
  case_overrides: {},
  doc_overrides: {},
  cases: [],
  events: [],
  kpis: {
    total: 0,
    open: 0,
    overdue: 0,
    due7: 0,
    hearing: 0,
    closed: 0,
    matters: 0,
    linked_cases: 0,
    ignored: 0,
    under_appeal: 0,
    fee_outstanding: 0,
    module_counts: {},
  },
  breakdown: {
    module_counts: {},
    under_appeal: 0,
    matters: 0,
    ignored: 0,
    linked_cases: 0,
  },
  module_labels: {},
  event_kind_labels: {},
};

const sampleMailOptions: MailOptionsResponse = {
  years: ["2025-26", "2024-25"],
  templates: [
    { name: "Sample Template", subject: "Sample subject line" },
    { name: "Second Template", subject: "Second subject line" },
  ],
  active_template: "Sample Template",
  active_template_subject: "Sample subject line",
  active_template_body: "Dear {client_name},\n\nSample body for {ay}.\n\n{firm_name}",
  smtp_configured: false,
  firm_name: "Sample Firm",
};

const sampleScan: MailScanResponse = {
  year_label: "2025-26",
  clients: [
    {
      client_id: "c1",
      pan: "AABCP1234F",
      name: "Sample Client",
      email: "client@example.com",
      cc: "",
      has_email: true,
      attachments: [
        { name: "26AS_SampleClient_2025-26.txt", size_label: "1.0 KB" },
      ],
    },
    {
      client_id: "c3",
      pan: "AABCT9012H",
      name: "Third Sample Client",
      email: "",
      cc: "",
      has_email: false,
      attachments: [],
    },
  ],
};

const sampleSendResult: MailSendResponse = {
  results: [
    {
      client_id: "c1",
      name: "Sample Client",
      status: "sent",
      message: "Sent to client@example.com.",
    },
    {
      client_id: "c2",
      name: "Second Sample Client",
      status: "failed",
      message: "Mailbox unavailable.",
    },
  ],
  sent: 1,
  failed: 1,
};

function summaryFromJob(overrides: Partial<Job> = {}): JobSummary {
  const job = makeSampleJob(overrides);
  const summary: JobSummary = { ...job };
  delete summary.logs;
  return summary;
}

type Routes = Record<string, MockRoute | MockHandler>;

function litigationRoutes(overrides: Routes = {}): Routes {
  return {
    ...defaultAuthenticatedRoutes(),
    "GET /api/litigation": { body: structuredClone(sampleLitigation) },
    "POST /api/litigation/matters": (init) => {
      const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, string>;
      return {
        status: 201,
        body: {
          matter: {
            id: "m-new",
            client_pan: body.client_pan ?? "",
            client_name: body.client_name ?? "",
            title: body.title ?? "",
            description: body.description ?? "",
            created: "01-Jan-2026 12:00",
          },
        },
      };
    },
    "POST /api/litigation/hearings": { body: { hearings: ["10-Jan-2026", "15-Feb-2026"] } },
    "POST /api/litigation/notes": {
      body: {
        history: [
          { ts: "01-Jan-2026 12:00", action: "note", label: "Sample note text" },
        ],
      },
    },
    ...overrides,
  };
}

function mailRoutes(overrides: Routes = {}): Routes {
  return {
    ...defaultAuthenticatedRoutes(),
    "GET /api/mail/options": { body: structuredClone(sampleMailOptions) },
    "POST /api/mail/scan": { body: structuredClone(sampleScan) },
    "POST /api/mail/send": { body: structuredClone(sampleSendResult) },
    ...overrides,
  };
}

function activityRoutes(overrides: Routes = {}): Routes {
  return {
    ...defaultAuthenticatedRoutes(),
    "GET /api/activity": {
      body: {
        email_log: [
          "01-Jan-2026 10:00 Sent mail to Sample Client",
          "02-Jan-2026 11:00 Sent mail to Second Sample Client",
        ],
        app_log: [
          "[01-Jan-2026 10:00] [Web] Server started.",
          "[01-Jan-2026 10:01] [Download] Done for Sample Client.",
        ],
        jobs: [summaryFromJob()],
      },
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

describe("litigation page", () => {
  it("renders KPIs, case detail, and matters with fees", async () => {
    const user = userEvent.setup();
    mockFetch(litigationRoutes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: /litigation & drafting/i,
      }),
    ).toBeInTheDocument();
    expect((await screen.findAllByText("Sample Notice")).length).toBeGreaterThan(0);
    expect(screen.getByText(/Sample history line/)).toBeInTheDocument();
    expect(screen.getByText("Portfolio mix")).toBeInTheDocument();
    expect(screen.getAllByText("Total cases").length).toBeGreaterThan(0);
    expect(screen.queryByText("Deadline summary")).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /matters/i }));
    expect((await screen.findAllByText("Sample Matter")).length).toBeGreaterThan(0);
    expect(screen.getByText("Sample Fee")).toBeInTheDocument();
    expect(screen.getByText(/Sample matter description/)).toBeInTheDocument();
    expect(screen.getAllByText(/INR 25,000/).length).toBeGreaterThan(0);
  });

  it("adds a matter with the right body and CSRF header", async () => {
    const user = userEvent.setup();
    mockFetch(litigationRoutes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findAllByText("Sample Notice");
    await user.click(screen.getByRole("tab", { name: /matters/i }));
    const newMatterButtons = await screen.findAllByRole("button", { name: /new matter/i });
    await user.click(newMatterButtons[0]);
    await user.selectOptions(screen.getByLabelText(/^client$/i), "c1");
    await user.type(screen.getByLabelText(/^matter title$/i), "Sample New Matter");
    await user.type(
      screen.getByLabelText(/^description$/i),
      "Sample matter details",
    );
    await user.click(screen.getByRole("button", { name: /add matter/i }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/matters")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/litigation/matters")[0].body).toEqual({
      client_pan: "AABCP1234F",
      client_name: "Sample Client",
      title: "Sample New Matter",
      description: "Sample matter details",
    });
    expect(
      callsTo("POST", "/api/litigation/matters")[0].headers["X-Requested-With"],
    ).toBe("AayDocCapioWeb");
    expect(await screen.findByText("Matter added.")).toBeInTheDocument();
  });

  it("validates the add matter form before sending", async () => {
    const user = userEvent.setup();
    mockFetch(litigationRoutes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findAllByText("Sample Notice");
    await user.click(screen.getByRole("tab", { name: /matters/i }));
    const newMatterButtons = await screen.findAllByRole("button", { name: /new matter/i });
    await user.click(newMatterButtons[0]);
    await user.click(screen.getByRole("button", { name: /add matter/i }));
    expect(
      await screen.findByText("Enter a matter title."),
    ).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^matter title$/i), "Sample New Matter");
    await user.click(screen.getByRole("button", { name: /add matter/i }));
    expect(
      await screen.findByText("Choose a client for this matter."),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/litigation/matters")).toHaveLength(0);
  });

  it("adds a hearing and a note for the selected case", async () => {
    const user = userEvent.setup();
    mockFetch(litigationRoutes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect(await screen.findByText(/Sample history line/)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/^hearing date$/i), "15-Feb-2026");
    await user.click(screen.getByRole("button", { name: /^add hearing$/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/hearings")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/litigation/hearings")[0].body).toEqual({
      case_uid: "it:case-1",
      date_label: "15-Feb-2026",
    });
    expect(await screen.findByText("Hearing added.")).toBeInTheDocument();

    await user.type(screen.getByLabelText(/^case note$/i), "Sample note text");
    await user.click(screen.getByRole("button", { name: /^add note$/i }));
    await waitFor(() => {
      expect(callsTo("POST", "/api/litigation/notes")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/litigation/notes")[0].body).toEqual({
      case_uid: "it:case-1",
      note: "Sample note text",
    });
    expect(await screen.findByText("Note added.")).toBeInTheDocument();
  });

  it("shows empty states when there are no matters or cases", async () => {
    const user = userEvent.setup();
    mockFetch(
      litigationRoutes({
        "GET /api/litigation": { body: structuredClone(emptyLitigation) },
      }),
    );
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect(
      await screen.findByText(
        "No litigation cases have been downloaded yet. Download e-Proceedings or GST notices to populate the hub.",
      ),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /matters/i }));
    const emptyMatters = await screen.findAllByText(
      "No matters yet. Add a matter using New matter.",
    );
    expect(emptyMatters.length).toBeGreaterThan(0);
  });

  it("shows a server error with a Try again button", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    mockFetch(
      litigationRoutes({
        "GET /api/litigation": () => {
          attempts += 1;
          if (attempts === 1) {
            return {
              status: 500,
              body: { detail: "Litigation store is unavailable." },
            };
          }
          return { body: structuredClone(sampleLitigation) };
        },
      }),
    );
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect(
      await screen.findByText("Litigation store is unavailable."),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /try again/i }));
    expect((await screen.findAllByText("Sample Matter")).length).toBeGreaterThan(0);
  });
});

describe("mail docs page", () => {
  it("warns when SMTP is not configured, scans clients and keeps send disabled", async () => {
    const user = userEvent.setup();
    mockFetch(mailRoutes());
    const { element } = wrapWithProviders(<MailDocsPage />);
    render(element);

    expect(
      await screen.findByText(
        /Configure SMTP under Settings >\s*Email before sending/i,
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Sample subject line/).length).toBeGreaterThan(0);
    expect(
      screen.getByLabelText("Active email template body"),
    ).toHaveTextContent("Sample body for {ay}.");

    const scanButton = await screen.findByRole("button", { name: /scan clients/i });
    await waitFor(() => expect(scanButton).toBeEnabled());
    await user.click(scanButton);

    await waitFor(() => {
      expect(callsTo("POST", "/api/mail/scan")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/mail/scan")[0].body).toEqual({
      year_label: "2025-26",
    });
    expect(callsTo("POST", "/api/mail/scan")[0].headers["X-Requested-With"]).toBe(
      "AayDocCapioWeb",
    );

    expect(await screen.findByText("Sample Client")).toBeInTheDocument();
    expect(screen.getByText("AABCP1234F")).toBeInTheDocument();
    expect(screen.getByLabelText("Email for Sample Client")).toHaveValue(
      "client@example.com",
    );
    expect(screen.getByLabelText("CC for Sample Client")).toHaveValue("");
    expect(
      screen.getByText("26AS_SampleClient_2025-26.txt"),
    ).toBeInTheDocument();
    expect(screen.getByText("No email address")).toBeInTheDocument();
    expect(
      screen.getByRole("checkbox", { name: /select third sample client/i }),
    ).toBeDisabled();

    const sendButton = screen.getByRole("button", { name: /send mail/i });
    expect(sendButton).toBeDisabled();
    await user.click(
      screen.getByRole("checkbox", { name: /select sample client/i }),
    );
    expect(sendButton).toBeDisabled();
    expect(callsTo("POST", "/api/mail/send")).toHaveLength(0);
  });

  it("sends selected clients when SMTP is configured and shows results", async () => {
    const user = userEvent.setup();
    const scanWithTwoEmails: MailScanResponse = {
      ...structuredClone(sampleScan),
      clients: [
        structuredClone(sampleScan.clients[0]),
        {
          client_id: "c2",
          pan: "AAACT5678G",
          name: "Second Sample Client",
          email: "second@example.com",
          cc: "manager@example.com",
          has_email: true,
          attachments: [],
        },
      ],
    };
    mockFetch(
      mailRoutes({
        "GET /api/mail/options": {
          body: { ...structuredClone(sampleMailOptions), smtp_configured: true },
        },
        "POST /api/mail/scan": { body: scanWithTwoEmails },
      }),
    );
    const { element } = wrapWithProviders(<MailDocsPage />);
    render(element);

    expect(
      screen.queryByText(/Email is not set up yet/i),
    ).not.toBeInTheDocument();
    const scanButton = await screen.findByRole("button", { name: /scan clients/i });
    await waitFor(() => expect(scanButton).toBeEnabled());
    await user.click(scanButton);

    expect(await screen.findByText("Second Sample Client")).toBeInTheDocument();
    expect(screen.getByLabelText("Email for Second Sample Client")).toHaveValue(
      "second@example.com",
    );
    expect(screen.getByLabelText("CC for Second Sample Client")).toHaveValue(
      "manager@example.com",
    );

    await user.click(
      screen.getByRole("checkbox", { name: /select sample client/i }),
    );
    await user.click(
      screen.getByRole("checkbox", { name: /select second sample client/i }),
    );

    const sendButton = screen.getByRole("button", { name: /send mail/i });
    expect(sendButton).toBeEnabled();
    await user.click(sendButton);

    await waitFor(() => {
      expect(callsTo("POST", "/api/mail/send")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/mail/send")[0].body).toEqual({
      year_label: "2025-26",
      client_ids: ["c1", "c2"],
    });
    expect(callsTo("POST", "/api/mail/send")[0].headers["X-Requested-With"]).toBe(
      "AayDocCapioWeb",
    );

    expect(await screen.findByText("1 sent, 1 failed.")).toBeInTheDocument();
    expect(screen.getByText("Sent to client@example.com.")).toBeInTheDocument();
    expect(screen.getByText("Mailbox unavailable.")).toBeInTheDocument();
    expect(screen.getAllByText("Sent").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Failed").length).toBeGreaterThan(0);
  });

  it("sends edited recipient and cc overrides and enables a typed email", async () => {
    const user = userEvent.setup();
    const scanWithBlankEmail: MailScanResponse = {
      ...structuredClone(sampleScan),
      clients: [
        structuredClone(sampleScan.clients[0]),
        structuredClone(sampleScan.clients[1]),
      ],
    };
    mockFetch(
      mailRoutes({
        "GET /api/mail/options": {
          body: { ...structuredClone(sampleMailOptions), smtp_configured: true },
        },
        "POST /api/mail/scan": { body: scanWithBlankEmail },
      }),
    );
    const { element } = wrapWithProviders(<MailDocsPage />);
    render(element);

    const scanButton = await screen.findByRole("button", { name: /scan clients/i });
    await waitFor(() => expect(scanButton).toBeEnabled());
    await user.click(scanButton);

    expect(await screen.findByText("Sample Client")).toBeInTheDocument();
    const thirdCheckbox = screen.getByRole("checkbox", {
      name: /select third sample client/i,
    });
    expect(thirdCheckbox).toBeDisabled();
    await user.type(
      screen.getByLabelText("Email for Third Sample Client"),
      "third@example.com",
    );
    expect(thirdCheckbox).toBeEnabled();

    const emailInput = screen.getByLabelText("Email for Sample Client");
    await user.clear(emailInput);
    await user.type(emailInput, "updated@example.com");
    const ccInput = screen.getByLabelText("CC for Sample Client");
    await user.type(ccInput, "audit@example.com; review@example.com");

    await user.click(
      screen.getByRole("checkbox", { name: /select sample client/i }),
    );
    await user.click(screen.getByRole("button", { name: /send mail/i }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/mail/send")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/mail/send")[0].body).toEqual({
      year_label: "2025-26",
      client_ids: ["c1"],
      overrides: [
        {
          client_id: "c1",
          email: "updated@example.com",
          cc: "audit@example.com; review@example.com",
        },
      ],
    });
  });

  it("validates recipient addresses before sending", async () => {
    const user = userEvent.setup();
    mockFetch(
      mailRoutes({
        "GET /api/mail/options": {
          body: { ...structuredClone(sampleMailOptions), smtp_configured: true },
        },
      }),
    );
    const { element } = wrapWithProviders(<MailDocsPage />);
    render(element);

    const scanButton = await screen.findByRole("button", { name: /scan clients/i });
    await waitFor(() => expect(scanButton).toBeEnabled());
    await user.click(scanButton);
    expect(await screen.findByText("Sample Client")).toBeInTheDocument();

    await user.click(
      screen.getByRole("checkbox", { name: /select sample client/i }),
    );
    const emailInput = screen.getByLabelText("Email for Sample Client");
    await user.clear(emailInput);
    await user.type(emailInput, "not-an-email");
    await user.click(screen.getByRole("button", { name: /send mail/i }));
    expect(
      await screen.findByText("Enter a valid email address for Sample Client."),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/mail/send")).toHaveLength(0);
  });

  it("shows an empty state when the scan finds no matching clients", async () => {
    const user = userEvent.setup();
    mockFetch(
      mailRoutes({
        "POST /api/mail/scan": {
          body: { year_label: "2025-26", clients: [] },
        },
      }),
    );
    const { element } = wrapWithProviders(<MailDocsPage />);
    render(element);

    const scanButton = await screen.findByRole("button", { name: /scan clients/i });
    await waitFor(() => expect(scanButton).toBeEnabled());
    await user.click(scanButton);

    expect(
      await screen.findByText(/No matching clients were found for this year/i),
    ).toBeInTheDocument();
  });

  it("shows a server error when the scan fails", async () => {
    const user = userEvent.setup();
    mockFetch(
      mailRoutes({
        "POST /api/mail/scan": {
          status: 400,
          body: { detail: "Could not scan mail for this year." },
        },
      }),
    );
    const { element } = wrapWithProviders(<MailDocsPage />);
    render(element);

    const scanButton = await screen.findByRole("button", { name: /scan clients/i });
    await waitFor(() => expect(scanButton).toBeEnabled());
    await user.click(scanButton);

    expect(
      await screen.findByText("Could not scan mail for this year."),
    ).toBeInTheDocument();
  });
});

describe("activity log page", () => {
  it("renders download jobs and email log lines", async () => {
    mockFetch(activityRoutes());
    const { element } = wrapWithProviders(<ActivityLogPage />);
    render(element);

    expect(
      await screen.findByRole("heading", { level: 1, name: /activity log/i }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/Sent mail to Sample Client/)).toBeInTheDocument();
    const logPane = screen.getByLabelText("Email activity log");
    expect(logPane).toHaveTextContent("Sent mail to Second Sample Client");
    expect(
      screen.getByRole("heading", { name: /live server log/i }),
    ).toBeInTheDocument();
    const liveLog = screen.getByLabelText("Live server log");
    expect(liveLog).toHaveTextContent("Server started.");
    expect(liveLog).toHaveTextContent("Done for Sample Client.");
    expect(screen.getByText(/2 lines/)).toBeInTheDocument();
    expect(screen.getByText("Running")).toBeInTheDocument();
    expect(screen.getByText("1 of 2 (50%)")).toBeInTheDocument();
    expect(screen.getByText("2026-01-01T09:00:00")).toBeInTheDocument();
    expect(screen.getByText("Downloading documents.")).toBeInTheDocument();
    expect(screen.getByText("2025-26")).toBeInTheDocument();
  });

  it("shows empty states when there are no jobs, live log lines or email lines", async () => {
    mockFetch(
      activityRoutes({
        "GET /api/activity": {
          body: { email_log: [], app_log: [], jobs: [] },
        },
      }),
    );
    const { element } = wrapWithProviders(<ActivityLogPage />);
    render(element);

    expect(await screen.findByText("No download jobs yet.")).toBeInTheDocument();
    expect(
      screen.getByText("No server activity has been logged yet."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("No email activity has been logged yet."),
    ).toBeInTheDocument();
  });

  it("pauses and resumes auto-refresh for the live log", async () => {
    const user = userEvent.setup();
    mockFetch(activityRoutes());
    const { element } = wrapWithProviders(<ActivityLogPage />);
    render(element);

    await screen.findByText("Running");
    await user.click(
      screen.getByRole("button", { name: /pause auto-refresh/i }),
    );
    expect(
      screen.getByRole("button", { name: /resume auto-refresh/i }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Auto-refresh paused/)).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /resume auto-refresh/i }),
    );
    expect(
      screen.getByRole("button", { name: /pause auto-refresh/i }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Auto-refresh on/)).toBeInTheDocument();
  });

  it("refreshes activity when Refresh is pressed", async () => {
    const user = userEvent.setup();
    mockFetch(activityRoutes());
    const { element } = wrapWithProviders(<ActivityLogPage />);
    render(element);

    await screen.findByText("Running");
    const before = callsTo("GET", "/api/activity").length;

    await user.click(
      screen.getByRole("button", { name: /refresh activity log/i }),
    );
    await waitFor(() => {
      expect(callsTo("GET", "/api/activity").length).toBeGreaterThan(before);
    });
  });
});

describe("help page", () => {
  it("renders key section headings and the version from health", async () => {
    mockFetch(
      defaultAuthenticatedRoutes({
        health: {
          body: {
            status: "ok",
            app: "AayDocCapio",
            version: "4.5.6",
            frontend_built: true,
            auth_mode: "token",
            lan: true,
          },
        },
      }),
    );
    const { element } = wrapWithProviders(<HelpPage />);
    render(element);

    expect(
      screen.getByRole("heading", { level: 1, name: /^help$/i }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: /about aaydoccapio/i,
      }),
    ).toBeInTheDocument();
    expect(await screen.findByText("4.5.6")).toBeInTheDocument();
    expect(screen.getByText(/Token required/)).toBeInTheDocument();

    const sectionTitles = [
      "Getting started",
      "Clients",
      "Downloads",
      "Documents",
      "Income Tax",
      "Income Tax e-Proceedings",
      "Computation of Income",
      "GST",
      "GST Notices & Orders",
      "TDS",
      "Litigation & Drafting",
      "Litigation drafting workspace",
      "Mail Docs",
      "Activity Log",
      "Dashboard, layout and plugins",
      "Remote access and firewall",
      "Security notes",
    ];
    for (const title of sectionTitles) {
      expect(
        screen.getByRole("heading", { level: 2, name: title }),
      ).toBeInTheDocument();
    }

    expect(
      screen.getAllByText(/saved passwords in plain text/i).length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText(/not legal advice/i).length).toBeGreaterThan(0);
  });

  it("links the user manual and reports an available update", async () => {
    const user = userEvent.setup();
    const routes = defaultAuthenticatedRoutes();
    routes["GET /api/system/updates"] = {
      body: {
        current_version: "4.5.6",
        latest_version: "4.6.0",
        update_available: true,
        release_url: "https://example.com/releases/v4.6.0",
        status: "available",
        message: "Version 4.6.0 is available.",
      },
    };
    mockFetch(routes);
    const { element } = wrapWithProviders(<HelpPage />);
    render(element);

    expect(
      await screen.findByRole("link", { name: /open user manual/i }),
    ).toHaveAttribute("href", "/api/help/manual");
    expect(
      screen.getByRole("link", { name: /report a bug/i }).getAttribute("href"),
    ).toContain("template=bug_report.yml");
    await user.click(
      screen.getByRole("button", { name: /check for updates/i }),
    );
    expect(
      await screen.findByText("Version 4.6.0 is available."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /view the release/i }),
    ).toHaveAttribute("href", "https://example.com/releases/v4.6.0");
    expect(callsTo("GET", "/api/system/updates")).toHaveLength(1);
  });
});
