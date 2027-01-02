import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { GstPage } from "@/pages/GstPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  makeSampleJob,
  mockFetch,
  wrapWithProviders,
} from "@/test/mockApi";

const sampleOverview = {
  client_id: "c1",
  fy: "2025-26",
  fy_choices: ["2025-26", "2024-25"],
  gstins: ["27AABCP1234F1Z5"],
  returns: [
    {
      report_code: "GSTR-1",
      report_title: "GSTR-1 - Outward supplies",
      gstin: "27AABCP1234F1Z5",
      fy_key: "2025-26",
      period_key: "2025-04",
      period_label: "April 2025",
      status: "Filed",
      arn: "AA270425000001",
      filed_on: "2025-05-10",
      fetched_at: "2026-01-01T09:00:00",
      files: [
        {
          name: "GSTR1_April_2025.xlsx",
          rel_path: "GST/2025-26/GSTR1_April_2025.xlsx",
          format: "xlsx",
          size_label: "12.0 KB",
        },
      ],
    },
  ],
  ledgers: [
    {
      ledger_code: "GST_LEDGER_CASH",
      ledger_title: "Electronic Cash Ledger",
      gstin: "27AABCP1234F1Z5",
      start: "2025-04-01",
      end: "2025-04-30",
      status: "Downloaded",
      fetched_at: "2026-01-01T09:05:00",
      files: [
        {
          name: "Cash_Ledger_April_2025.xlsx",
          rel_path: "GST/2025-26/Cash_Ledger_April_2025.xlsx",
          format: "xlsx",
          size_label: "8.0 KB",
        },
      ],
    },
  ],
  reports: [
    {
      code: "gstr1_vs_gstr3b",
      title: "GSTR-1 vs GSTR-3B",
      description: "Compare outward supplies between GSTR-1 and GSTR-3B.",
      needs: ["GSTR-1", "GSTR-3B"],
      grain: "monthly",
    },
  ],
};

const samplePreview = {
  tables: [
    {
      name: "Outward supplies",
      headers: ["Section", "Taxable Value", "Tax"],
      rows: [
        { Section: "B2B", "Taxable Value": 100000, Tax: 18000 },
        { Section: "B2C", "Taxable Value": 50000, Tax: 9000 },
      ],
    },
  ],
};

beforeEach(() => {
  window.localStorage.clear();
});

async function renderGst(routes: Parameters<typeof mockFetch>[0] = {}) {
  mockFetch({
    ...defaultAuthenticatedRoutes(),
    "GET /api/gst/overview": { body: sampleOverview },
    "GET /api/gst/returns/preview": { body: samplePreview },
    ...routes,
  });
  const { element } = wrapWithProviders(<GstPage />);
  return render(element);
}

describe("gst page", () => {
  it("selects the first client and shows GST sections and quick links", async () => {
    await renderGst();

    expect(
      await screen.findByRole("heading", { name: "GST" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("GSTR-1 - Outward supplies"),
    ).toBeInTheDocument();
    expect(callsTo("GET", "/api/gst/overview").length).toBeGreaterThan(0);
    expect(
      screen.getByRole("combobox", { name: "Client" }).textContent,
    ).toContain("Sample Client");
    expect(
      screen.getByRole("combobox", { name: "Financial year" }).textContent,
    ).toContain("2025-26");

    const gstDocs = screen.getByRole("link", {
      name: /download gst documents/i,
    });
    expect(gstDocs.getAttribute("href")).toBe(
      "/gst?tab=downloads&docType=gst_proceedings",
    );
    const proceedings = screen.getByRole("link", {
      name: /open gst notices & orders/i,
    });
    expect(proceedings.getAttribute("href")).toBe("/gst/proceedings");
    const browse = screen.getByRole("link", {
      name: /browse saved documents/i,
    });
    expect(browse.getAttribute("href")).toBe("/gst?tab=documents");

    const returnsTab = screen.getByRole("button", { name: "Returns" });
    const ledgersTab = screen.getByRole("button", { name: "Ledgers" });
    const reconciliationTab = screen.getByRole("button", {
      name: "Reconciliation",
    });
    expect(returnsTab).toHaveAttribute("aria-pressed", "true");
    expect(ledgersTab).toHaveAttribute("aria-pressed", "false");
    expect(reconciliationTab).toHaveAttribute("aria-pressed", "false");
  });

  it("embeds GST downloads with only GST document types and a documents tab", async () => {
    const user = userEvent.setup();
    await renderGst();
    await screen.findByText("GSTR-1 - Outward supplies");

    await user.click(screen.getByRole("button", { name: "Downloads" }));
    expect(await screen.findByText(/start a new download/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^gst proceedings$/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/^26as\/form 168$/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/^tds\/tcs challans$/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Documents" }));
    expect(await screen.findByText("26AS.txt")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /download zip/i })).toBeInTheDocument();
  });

  it("shows return rows with file download links", async () => {
    await renderGst();
    await screen.findByText("GSTR-1 - Outward supplies");

    expect(screen.getByText("April 2025")).toBeInTheDocument();
    expect(screen.getByText("27AABCP1234F1Z5")).toBeInTheDocument();
    expect(screen.getByText("Filed")).toBeInTheDocument();
    expect(screen.getByText(/ARN: AA270425000001/)).toBeInTheDocument();

    const download = screen.getByRole("link", {
      name: /download gstr1_april_2025\.xlsx/i,
    });
    const href = download.getAttribute("href") ?? "";
    expect(href).toContain("/api/gst/file");
    expect(href).toContain("client_id=c1");
    expect(href).toContain("rel_path=");
    expect(download).toHaveAttribute("download");
  });

  it("shows ledger rows and download links when the Ledgers tab is opened", async () => {
    const user = userEvent.setup();
    await renderGst();
    await screen.findByText("GSTR-1 - Outward supplies");

    const ledgersTab = screen.getByRole("button", { name: "Ledgers" });
    await user.click(ledgersTab);
    expect(ledgersTab).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Returns" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    expect(await screen.findByText("Electronic Cash Ledger")).toBeInTheDocument();
    expect(screen.getByText("2025-04-01 to 2025-04-30")).toBeInTheDocument();
    expect(screen.getByText("Downloaded")).toBeInTheDocument();

    const download = screen.getByRole("link", {
      name: /download cash_ledger_april_2025\.xlsx/i,
    });
    const href = download.getAttribute("href") ?? "";
    expect(href).toContain("/api/gst/file");
    expect(href).toContain("client_id=c1");
    expect(href).toContain("rel_path=");
  });

  it("loads a preview table when Preview is clicked and closes it", async () => {
    const user = userEvent.setup();
    await renderGst();
    await screen.findByText("GSTR-1 - Outward supplies");

    const previewButton = screen.getByRole("button", {
      name: /preview gstr-1 - outward supplies for april 2025/i,
    });
    await user.click(previewButton);

    expect(await screen.findByText("Outward supplies")).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Taxable Value" }),
    ).toBeInTheDocument();
    expect(screen.getByText("B2B")).toBeInTheDocument();
    expect(screen.getByText("18000")).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("GET", "/api/gst/returns/preview")).toHaveLength(1);
    });

    await user.click(screen.getByRole("button", { name: /close preview/i }));
    expect(screen.queryByText("Outward supplies")).not.toBeInTheDocument();
  });

  it("loads a full-year preview for a return report and closes it", async () => {
    const user = userEvent.setup();
    await renderGst({
      "GET /api/gst/returns/preview-year": {
        body: {
          tables: [
            {
              name: "Full-year outward supplies",
              headers: ["Period", "Taxable Value"],
              rows: [{ Period: "Apr-Sep 2025", "Taxable Value": 450000 }],
            },
          ],
        },
      },
    });
    await screen.findByText("GSTR-1 - Outward supplies");

    expect(
      screen.getByRole("combobox", { name: "Full-year report" }),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "Preview full year" }),
    );

    expect(
      await screen.findByRole("heading", {
        name: /full-year preview: gstr-1 - outward supplies \(2025-26\)/i,
      }),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Full-year outward supplies"),
    ).toBeInTheDocument();
    expect(screen.getByText("Apr-Sep 2025")).toBeInTheDocument();
    expect(screen.getByText("450000")).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("GET", "/api/gst/returns/preview-year")).toHaveLength(1);
    });

    await user.click(
      screen.getByRole("button", { name: /close full-year preview/i }),
    );
    expect(
      screen.queryByText("Full-year outward supplies"),
    ).not.toBeInTheDocument();
  });

  it("shows an error and retries when the full-year preview fails", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    await renderGst({
      "GET /api/gst/returns/preview-year": () => {
        attempts += 1;
        if (attempts === 1) {
          return {
            status: 500,
            body: { detail: "Full-year preview could not be built." },
          };
        }
        return {
          body: {
            tables: [
              {
                name: "Full-year summary",
                headers: ["Period", "Taxable Value"],
                rows: [{ Period: "Apr-Sep 2025", "Taxable Value": 450000 }],
              },
            ],
          },
        };
      },
    });
    await screen.findByText("GSTR-1 - Outward supplies");

    await user.click(
      screen.getByRole("button", { name: "Preview full year" }),
    );
    expect(
      await screen.findByText("Could not load the full-year preview"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Full-year preview could not be built."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByText("Full-year summary"),
    ).toBeInTheDocument();
    expect(attempts).toBeGreaterThanOrEqual(2);
  });

  it("shows reconciliation reports with a download link", async () => {
    const user = userEvent.setup();
    await renderGst();
    await screen.findByText("GSTR-1 - Outward supplies");

    const reconciliationTab = screen.getByRole("button", {
      name: "Reconciliation",
    });
    await user.click(reconciliationTab);
    expect(reconciliationTab).toHaveAttribute("aria-pressed", "true");

    expect(screen.getByText("GSTR-1 vs GSTR-3B")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Compare outward supplies between GSTR-1 and GSTR-3B.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("GSTR-1")).toBeInTheDocument();
    expect(screen.getByText("GSTR-3B")).toBeInTheDocument();
    expect(
      screen.getByText(/needed returns must be downloaded first/i),
    ).toBeInTheDocument();

    const download = screen.getByRole("link", { name: /download excel/i });
    const href = download.getAttribute("href") ?? "";
    expect(href).toContain("/api/gst/reconciliation/download");
    expect(href).toContain("client_id=c1");
    expect(href).toContain("fy=2025-26");
    expect(href).toContain("report_code=gstr1_vs_gstr3b");
    expect(download).toHaveAttribute("download");
  });

  it("shows empty states for returns, ledgers and reconciliation", async () => {
    const user = userEvent.setup();
    await renderGst({
      "GET /api/gst/overview": {
        body: { ...sampleOverview, returns: [], ledgers: [], reports: [] },
      },
    });

    expect(
      await screen.findByText(
        "No GST returns are stored for this client yet.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Preview full year" }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Ledgers" }));
    expect(
      screen.getByText("No GST ledgers are stored for this client yet."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Reconciliation" }));
    expect(
      screen.getByText("No reconciliation reports are available yet."),
    ).toBeInTheDocument();
  });

  it("shows an empty clients state with a link to the Clients page", async () => {
    await renderGst({
      "GET /api/clients": { body: { clients: [] } },
    });

    expect(await screen.findByText("No clients yet")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /open clients/i });
    expect(link.getAttribute("href")).toBe("/clients");
    expect(callsTo("GET", "/api/gst/overview")).toHaveLength(0);
  });

  it("shows an error state and retries loading the overview", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    await renderGst({
      "GET /api/gst/overview": () => {
        attempts += 1;
        if (attempts === 1) {
          return {
            status: 500,
            body: { detail: "The GST folder could not be read." },
          };
        }
        return { body: sampleOverview };
      },
    });

    expect(
      await screen.findByText("Could not load GST data"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("The GST folder could not be read."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /try again/i }));
    expect(
      await screen.findByText("GSTR-1 - Outward supplies"),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(attempts).toBeGreaterThanOrEqual(2);
    });
  });

  it("validates GST fetch selection and posts the chosen report and period", async () => {
    const user = userEvent.setup();
    const job = makeSampleJob({
      id: "job-gst",
      kind: "gst_fetch",
      status: "completed",
      can_stop: false,
      message: "GST fetch finished.",
      progress: { done: 1, total: 1, percent: 100 },
      year_labels: ["2025-26"],
      doc_types: [{ id: "GSTR1", label: "GSTR-1" }],
      rows: [
        {
          id: "r1",
          client_id: "c1",
          name: "Sample Client",
          pan_masked: "AABXXXXXXX",
          year_label: "GSTR-1 - Apr-2025",
          status: "Saved (1 file(s))",
          terminal: true,
        },
      ],
      logs: [{ seq: 1, ts: "09:00:01", line: "GST fetch finished." }],
    });
    await renderGst({
      "POST /api/gst/fetch": { status: 201, body: { job } },
      "GET /api/jobs/job-gst": { body: { job } },
    });
    await screen.findByText("GSTR-1 - Outward supplies");

    const fetchButton = await screen.findByRole("button", {
      name: /fetch from portal/i,
    });
    expect(fetchButton).toBeDisabled();

    await user.click(
      await screen.findByLabelText(/gstr-1 \(gstr1\)/i),
    );
    expect(fetchButton).toBeEnabled();

    await user.click(
      screen.getByRole("combobox", { name: /period to fetch/i }),
    );
    await user.click(await screen.findByRole("option", { name: "Apr-2025" }));

    await user.click(fetchButton);

    await waitFor(() => {
      expect(callsTo("POST", "/api/gst/fetch")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/gst/fetch")[0];
    expect(call.body).toEqual({
      client_id: "c1",
      fy: "2025-26",
      report_codes: ["GSTR1"],
      full_year: false,
      period_keys: ["042025"],
    });
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(await screen.findByText("job-gst")).toBeInTheDocument();
  });

  it("shows GST fetch job progress, rows and logs and refreshes the overview", async () => {
    const user = userEvent.setup();
    const job = makeSampleJob({
      id: "job-gst-done",
      kind: "gst_fetch",
      status: "completed",
      can_stop: false,
      message: "GST fetch finished.",
      progress: { done: 2, total: 2, percent: 100 },
      year_labels: ["2025-26"],
      doc_types: [
        { id: "GSTR1", label: "GSTR-1" },
        { id: "CASH", label: "Electronic Cash Ledger" },
      ],
      rows: [
        {
          id: "r1",
          client_id: "c1",
          name: "Sample Client",
          pan_masked: "AABXXXXXXX",
          year_label: "GSTR-1 - Apr-2025",
          status: "Saved (1 file(s))",
          terminal: true,
        },
        {
          id: "r2",
          client_id: "c1",
          name: "Sample Client",
          pan_masked: "AABXXXXXXX",
          year_label: "Electronic Cash Ledger - Apr-2025",
          status: "Saved (1 file(s))",
          terminal: true,
        },
      ],
      logs: [
        {
          seq: 1,
          ts: "09:00:01",
          line: "Fetching GSTR-1 for Apr-2025 (1/2)...",
        },
        { seq: 2, ts: "09:00:02", line: "GST fetch finished." },
      ],
    });
    await renderGst({
      "POST /api/gst/fetch": { status: 201, body: { job } },
      "GET /api/jobs/job-gst-done": { body: { job } },
    });
    await screen.findByText("GSTR-1 - Outward supplies");
    const initialOverviewCalls = callsTo("GET", "/api/gst/overview").length;

    await user.click(await screen.findByLabelText(/gstr-1 \(gstr1\)/i));
    await user.click(
      await screen.findByLabelText(/electronic cash ledger \(cash\)/i),
    );
    await user.click(
      screen.getByRole("button", { name: /fetch from portal/i }),
    );

    await waitFor(() => {
      expect(callsTo("POST", "/api/gst/fetch")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/gst/fetch")[0].body).toEqual({
      client_id: "c1",
      fy: "2025-26",
      report_codes: ["GSTR1", "CASH"],
      full_year: true,
    });

    expect(await screen.findByText("job-gst-done")).toBeInTheDocument();
    expect(screen.getByText("Completed")).toBeInTheDocument();
    expect(screen.getByText(/2 of 2 done \(100%\)/)).toBeInTheDocument();
    expect(screen.getAllByText("Saved (1 file(s))")).toHaveLength(2);
    expect(screen.getByText("GSTR-1 - Apr-2025")).toBeInTheDocument();
    expect(
      screen.getByText("Electronic Cash Ledger - Apr-2025"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Fetching GSTR-1 for Apr-2025 (1/2)..."),
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(callsTo("GET", "/api/gst/overview").length).toBeGreaterThan(
        initialOverviewCalls,
      );
    });
  });
});
