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
};

const emptyLitigation: LitigationOverviewResponse = {
  matters: [],
  fees: [],
  hearings: {},
  history: {},
  itat_cases: [],
  gstat_cases: [],
  cestat_cases: [],
  case_matter_map: {},
  case_overrides: {},
  doc_overrides: {},
};

const sampleMailOptions: MailOptionsResponse = {
  years: ["2025-26", "2024-25"],
  templates: [
    { name: "Sample Template", subject: "Sample subject line" },
    { name: "Second Template", subject: "Second subject line" },
  ],
  active_template: "Sample Template",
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
  it("renders matters, fees, hearings and history with summary counts", async () => {
    mockFetch(litigationRoutes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: /litigation & drafting/i,
      }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Sample Matter")).toBeInTheDocument();
    expect(screen.getByText("Sample matter description")).toBeInTheDocument();
    expect(screen.getByText("Sample Fee")).toBeInTheDocument();
    expect(screen.getByText(/Outstanding: INR 25,000/)).toBeInTheDocument();
    expect(screen.getAllByText(/INR 25,000/).length).toBeGreaterThan(0);
    expect(screen.getByText(/ITAT 1, GSTAT 0, CESTAT 0/)).toBeInTheDocument();
    expect(await screen.findByText("10-Jan-2026")).toBeInTheDocument();
    expect(screen.getByText("Sample history line")).toBeInTheDocument();
  });

  it("adds a matter with the right body and CSRF header", async () => {
    const user = userEvent.setup();
    mockFetch(litigationRoutes());
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    await screen.findByText("Sample Matter");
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

    await screen.findByText("Sample Matter");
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

    expect(await screen.findByText("Sample history line")).toBeInTheDocument();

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

    await user.type(screen.getByLabelText(/^note$/i), "Sample note text");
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
    mockFetch(
      litigationRoutes({
        "GET /api/litigation": { body: structuredClone(emptyLitigation) },
      }),
    );
    const { element } = wrapWithProviders(<LitigationPage />);
    render(element);

    expect(
      await screen.findByText("No matters yet. Add a matter using the form below."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("No cases with hearings or notes are saved yet."),
    ).toBeInTheDocument();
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
    expect(await screen.findByText("Sample Matter")).toBeInTheDocument();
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
        /Configure SMTP in the desktop app under Settings > Email Settings before sending/i,
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Sample subject line/).length).toBeGreaterThan(0);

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
    expect(screen.getByText("client@example.com")).toBeInTheDocument();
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
    expect(screen.getByText("manager@example.com")).toBeInTheDocument();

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
    expect(screen.getByText("Running")).toBeInTheDocument();
    expect(screen.getByText("1 of 2 (50%)")).toBeInTheDocument();
    expect(screen.getByText("2026-01-01T09:00:00")).toBeInTheDocument();
    expect(screen.getByText("Downloading documents.")).toBeInTheDocument();
    expect(screen.getByText("2025-26")).toBeInTheDocument();
  });

  it("shows empty states when there are no jobs or email lines", async () => {
    mockFetch(
      activityRoutes({
        "GET /api/activity": { body: { email_log: [], jobs: [] } },
      }),
    );
    const { element } = wrapWithProviders(<ActivityLogPage />);
    render(element);

    expect(await screen.findByText("No download jobs yet.")).toBeInTheDocument();
    expect(
      screen.getByText("No email activity has been logged yet."),
    ).toBeInTheDocument();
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
      "GST",
      "TDS",
      "Litigation & Drafting",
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
  });
});
