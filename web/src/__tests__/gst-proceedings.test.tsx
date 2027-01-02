import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { GstProceedingsPage } from "@/pages/GstProceedingsPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
  type MockHandler,
  type MockRoute,
} from "@/test/mockApi";
import type { GstProceedingCase, GstProceedingsResponse } from "@/types";

const GSTIN = "27AABCP1234F1Z5";

const openNotice: GstProceedingCase = {
  id: "case-open-1",
  client_key: "client-1",
  client_name: "Sample Client",
  gstin: GSTIN,
  trade_name: "Sample Trade",
  notice_type: "DRC-01",
  title: "DRC-01 Show cause notice",
  reference: "ZD0001234567890",
  description: "Short description of the GST notice.",
  section: "73",
  issued: "2026-01-05",
  issued_raw: "05-Jan-2026",
  due: "2026-01-20",
  due_raw: "20-Jan-2026",
  raw_status: "Open",
  status: "Open",
  responded: false,
  is_order: false,
  amount: "125000",
  amount_value: 125000,
  doc_id: "doc-1",
  app_def_id: "ADF-1234",
  case_id: "CASE-1001",
  order_id: "",
  reply_id: "",
  detail_url: "https://example.invalid/gst/detail/CASE-1001",
  arn: "AA270425000001",
  appln_cd: "",
  case_source: "portal",
  downloaded_at: "2026-01-06T10:00:00",
  legacy_ref_id: false,
  case_open: true,
  remanded: false,
  portal_closed: false,
  chain_key: "chain-1",
  detail_kind: "notice",
  hearing_date: "2026-01-15",
  reply_due_date: "2026-01-18",
  payment_due_date: "",
  order_date: "",
  period_from: "2025-04",
  period_to: "2025-09",
  case_tpe_cd: "",
  case_type_name: "",
  has_appeal_order: false,
  has_appeal: false,
  linked_case_ref: "",
  linked_order: null,
  chains: [
    {
      id: "case-open-1",
      title: "DRC-01 Show cause notice",
      reference: "ZD0001234567890",
      status: "Open",
      is_order: false,
      issued: "2026-01-05",
      case_open: true,
    },
    {
      id: "case-order-2",
      title: "DRC-01 Order",
      reference: "ZD0001234567891",
      status: "Closed",
      is_order: true,
      issued: "2026-02-01",
      case_open: false,
    },
  ],
  docs: [
    {
      id: "doc-row-1",
      kind: "notice",
      title: "Show cause notice",
      label: "Notice PDF",
      files: ["notice.pdf"],
    },
  ],
  history: [
    {
      key: "hist-1",
      case_id: "case-open-1",
      kind: "notice",
      title: "Notice issued",
      date_text: "05-Jan-2026",
      status: "Issued",
      files: ["timeline-notice.pdf"],
      parent: "",
      source: "portal",
      note: "Received on the portal.",
    },
  ],
  limitations: [
    {
      key: "lim-1",
      title: "Reply filing",
      provision: "Section 73(1)",
      due_date: "2026-01-20",
      status: "Due soon",
      elapsed_pct: 72,
      source_doc: "notice.pdf",
      basis: "30 days from issue",
    },
  ],
};

const closedOrder: GstProceedingCase = {
  id: "case-order-2",
  client_key: "client-1",
  client_name: "Sample Client",
  gstin: GSTIN,
  trade_name: "Sample Trade",
  notice_type: "DRC-07",
  title: "DRC-07 Demand order",
  reference: "ZD0001234567891",
  description: "",
  section: "73",
  issued: "2026-02-01",
  issued_raw: "01-Feb-2026",
  due: "2026-02-15",
  due_raw: "15-Feb-2026",
  raw_status: "Closed",
  status: "Closed",
  responded: true,
  is_order: true,
  amount: "50000",
  amount_value: 50000,
  doc_id: "doc-2",
  app_def_id: "ADF-5678",
  case_id: "CASE-2002",
  order_id: "ORD-2002",
  reply_id: "",
  detail_url: "",
  arn: "",
  appln_cd: "",
  case_source: "portal",
  downloaded_at: "2026-02-02T10:00:00",
  legacy_ref_id: false,
  case_open: false,
  remanded: false,
  portal_closed: true,
  chain_key: "chain-1",
  detail_kind: "order",
  hearing_date: "",
  reply_due_date: "",
  payment_due_date: "2026-03-02",
  order_date: "2026-02-01",
  period_from: "",
  period_to: "",
  case_tpe_cd: "",
  case_type_name: "",
  has_appeal_order: false,
  has_appeal: false,
  linked_case_ref: "",
  linked_order: null,
  chains: [],
  docs: [],
  history: [],
  limitations: [],
};

const sampleProceedings: GstProceedingsResponse = {
  cases: [openNotice, closedOrder],
  kpis: {
    total: 2,
    open: 1,
    orders: 1,
    files: 3,
    demand: 175000,
    notices: 1,
    limitations: 1,
    cases: 2,
    open_cases: 1,
    fresh_notices: 1,
    due7: 1,
    due15: 1,
    overdue: 0,
    under_appeal: 0,
    closed_by_order: 1,
    remanded: 0,
    replied: 0,
    overdue_limitations: 0,
  },
  notice_types: ["DRC-01", "DRC-07"],
};

const emptyProceedings: GstProceedingsResponse = {
  cases: [],
  kpis: {
    total: 0,
    open: 0,
    orders: 0,
    files: 0,
    demand: 0,
    notices: 0,
    limitations: 0,
    cases: 0,
    open_cases: 0,
    fresh_notices: 0,
    due7: 0,
    due15: 0,
    overdue: 0,
    under_appeal: 0,
    closed_by_order: 0,
    remanded: 0,
    replied: 0,
    overdue_limitations: 0,
  },
  notice_types: [],
};

function shiftedIso(days: number): string {
  const value = new Date();
  value.setDate(value.getDate() + days);
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

type ExtraRoutes = Record<string, MockRoute | MockHandler>;

async function renderPage(extra: ExtraRoutes = {}) {
  mockFetch({
    ...defaultAuthenticatedRoutes(),
    "GET /api/gst/proceedings": () => ({
      body: structuredClone(sampleProceedings),
    }),
    "POST /api/gst/proceedings/action": {
      body: { action: "close", changed: 1, message: "1 case closed" },
    },
    ...extra,
  });
  const { element } = wrapWithProviders(<GstProceedingsPage />, "/gst/proceedings");
  return render(element);
}

beforeEach(() => {
  window.localStorage.clear();
});

describe("gst proceedings page", () => {
  it("renders heading, KPIs, case rows and selects the first case", async () => {
    await renderPage();

    expect(
      await screen.findByRole("heading", { name: "GST Notices & Orders" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Track GST notices, replies, orders, appeals and limitation dates saved on this server.",
      ),
    ).toBeInTheDocument();

    const backLink = screen.getByRole("link", { name: "Back to GST" });
    expect(backLink.getAttribute("href")).toBe("/gst");

    const summary = await screen.findByRole("region", { name: "Summary" });
    expect(
      within(summary).getByRole("group", { name: "Total: 2" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Open cases: 1" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Fresh notices: 1" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Due in 7 days: 1" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Due in 15 days: 1" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Overdue: 0" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Orders: 1" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Demand: INR 1,75,000" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Attachments: 3" }),
    ).toBeInTheDocument();
    expect(
      within(summary).getByRole("group", { name: "Limitations: 1" }),
    ).toBeInTheDocument();

    const list = await screen.findByRole("region", { name: "Case list" });
    const noticeRow = within(list).getByRole("button", {
      name: /DRC-01 Show cause notice/i,
    });
    const orderRow = within(list).getByRole("button", {
      name: /DRC-07 Demand order/i,
    });
    expect(noticeRow).toHaveAttribute("aria-pressed", "true");
    expect(orderRow).toHaveAttribute("aria-pressed", "false");

    expect(within(list).getAllByText("Sample Client").length).toBeGreaterThan(0);
    expect(within(list).getAllByText(GSTIN).length).toBeGreaterThan(0);
    expect(within(list).getByText(/2 linked cases in this chain/i)).toBeInTheDocument();

    const detail = screen.getByRole("region", { name: "Case detail" });
    expect(
      within(detail).getByRole("heading", { name: "DRC-01 Show cause notice" }),
    ).toBeInTheDocument();
    expect(within(detail).getByText("CASE-1001")).toBeInTheDocument();

    await userEvent.setup().click(orderRow);
    expect(orderRow).toHaveAttribute("aria-pressed", "true");
    expect(noticeRow).toHaveAttribute("aria-pressed", "false");
    expect(
      within(detail).getByRole("heading", { name: "DRC-07 Demand order" }),
    ).toBeInTheDocument();
    expect(within(detail).getByText("CASE-2002")).toBeInTheDocument();
    expect(within(detail).getByText("ORD-2002")).toBeInTheDocument();
    expect(within(detail).getByText("PORTAL CLOSED")).toBeInTheDocument();
    expect(within(detail).getByText("CASE CLOSED")).toBeInTheDocument();
  });

  it("shows a deadline-sorted action queue, filters by KPI and opens the notice from the queue", async () => {
    const user = userEvent.setup();
    const fixture = structuredClone(sampleProceedings);
    fixture.cases[0].due = shiftedIso(3);
    fixture.cases[0].reply_due_date = "";
    fixture.cases[0].payment_due_date = "";
    await renderPage({
      "GET /api/gst/proceedings": { body: fixture },
    });

    const queue = await screen.findByRole("region", { name: "Action queue" });
    expect(within(queue).getByText("Due in 3d")).toBeInTheDocument();
    expect(within(queue).getByText(/DRC-01 · Section 73/)).toBeInTheDocument();
    expect(within(queue).getByText(/Sample Client/)).toBeInTheDocument();

    const summary = screen.getByRole("region", { name: "Summary" });
    const due7Card = within(summary).getByRole("group", {
      name: "Due in 7 days: 1",
    });
    await user.click(within(due7Card).getByRole("button"));
    expect(await screen.findByText("Filtered: Due in 7 days")).toBeInTheDocument();
    expect(screen.getByText(/Showing 1 of 2 cases/)).toBeInTheDocument();
    const list = screen.getByRole("region", { name: "Case list" });
    expect(
      within(list).queryByRole("button", { name: /DRC-07 Demand order/i }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Clear filter" }));
    expect(await screen.findByText(/Showing 2 of 2 cases/)).toBeInTheDocument();

    const detail = screen.getByRole("region", { name: "Case detail" });
    await user.click(
      within(list).getByRole("button", { name: /DRC-07 Demand order/i }),
    );
    expect(
      within(detail).getByRole("heading", { name: "DRC-07 Demand order" }),
    ).toBeInTheDocument();

    await user.click(
      within(queue).getByRole("button", {
        name: /open case for sample client - DRC-01/i,
      }),
    );
    expect(
      await within(detail).findByRole("heading", {
        name: "DRC-01 Show cause notice",
      }),
    ).toBeInTheDocument();
  });

  it("shows notice fields and status badges on the Overview tab and follows a chain link", async () => {
    const user = userEvent.setup();
    await renderPage();

    const detail = await screen.findByRole("region", { name: "Case detail" });
    const tabs = within(detail).getByRole("group", { name: "Case detail tabs" });
    expect(
      within(tabs).getByRole("button", { name: "Overview" }),
    ).toHaveAttribute("aria-pressed", "true");

    expect(within(detail).getByText("Sample Trade")).toBeInTheDocument();
    expect(within(detail).getByText("DRC-01")).toBeInTheDocument();
    expect(within(detail).getByText("73")).toBeInTheDocument();
    expect(within(detail).getByText("2026-01-05")).toBeInTheDocument();
    expect(within(detail).getByText("2026-01-20")).toBeInTheDocument();
    expect(within(detail).getByText("ZD0001234567890")).toBeInTheDocument();
    expect(within(detail).getByText("ADF-1234")).toBeInTheDocument();
    expect(within(detail).getByText("AA270425000001")).toBeInTheDocument();
    expect(
      within(detail).getByText("https://example.invalid/gst/detail/CASE-1001"),
    ).toBeInTheDocument();
    expect(within(detail).getByText("INR 1,25,000")).toBeInTheDocument();
    expect(within(detail).getByText("2025-04 to 2025-09")).toBeInTheDocument();
    expect(within(detail).getByText("2026-01-15")).toBeInTheDocument();
    expect(within(detail).getByText("2026-01-18")).toBeInTheDocument();
    expect(within(detail).getByText("CASE OPEN")).toBeInTheDocument();
    expect(within(detail).getByText(/linked cases in this chain/i)).toBeInTheDocument();

    const viewChain = within(detail).getByRole("button", {
      name: "View case DRC-01 Order",
    });
    await user.click(viewChain);

    expect(
      within(detail).getByRole("heading", { name: "DRC-07 Demand order" }),
    ).toBeInTheDocument();
    expect(within(detail).getByText("CASE-2002")).toBeInTheDocument();
    const list = screen.getByRole("region", { name: "Case list" });
    expect(
      within(list).getByRole("button", { name: /DRC-07 Demand order/i }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("shows timeline and document rows with download links", async () => {
    const user = userEvent.setup();
    await renderPage();

    const detail = await screen.findByRole("region", { name: "Case detail" });

    await user.click(within(detail).getByRole("button", { name: "Timeline" }));
    expect(
      within(detail).getByRole("button", { name: "Timeline" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(within(detail).getByText("Notice issued")).toBeInTheDocument();
    expect(within(detail).getByText(/05-Jan-2026/)).toBeInTheDocument();
    expect(within(detail).getByText("Received on the portal.")).toBeInTheDocument();
    expect(within(detail).getByText("Source: portal")).toBeInTheDocument();

    const timelineLink = within(detail).getByRole("link", {
      name: /download timeline-notice\.pdf/i,
    });
    const timelineHref = timelineLink.getAttribute("href") ?? "";
    expect(timelineHref).toContain("/api/gst/proceedings/file");
    expect(timelineHref).toContain("case_id=case-open-1");
    expect(timelineHref).toContain("path=timeline-notice.pdf");
    expect(timelineLink).toHaveAttribute("download");

    await user.click(within(detail).getByRole("button", { name: "Documents" }));
    expect(
      within(detail).getByRole("button", { name: "Documents" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(within(detail).getByText("Show cause notice")).toBeInTheDocument();
    expect(within(detail).getByText("Notice PDF")).toBeInTheDocument();

    const docLink = within(detail).getByRole("link", {
      name: /download notice\.pdf/i,
    });
    const docHref = docLink.getAttribute("href") ?? "";
    expect(docHref).toContain("/api/gst/proceedings/file");
    expect(docHref).toContain("case_id=case-open-1");
    expect(docHref).toContain("path=notice.pdf");
    expect(docLink).toHaveAttribute("download");
  });

  it("shows limitation rows and the disclaimer on the Limitations tab", async () => {
    const user = userEvent.setup();
    await renderPage();

    const detail = await screen.findByRole("region", { name: "Case detail" });
    await user.click(within(detail).getByRole("button", { name: "Limitations" }));

    expect(
      within(detail).getByText(
        "Computed guidance, not legal advice. Verify dates against the portal and the Act.",
      ),
    ).toBeInTheDocument();
    expect(within(detail).getByText("Reply filing")).toBeInTheDocument();
    expect(within(detail).getByText("Section 73(1)")).toBeInTheDocument();
    expect(within(detail).getByText("2026-01-20")).toBeInTheDocument();
    expect(within(detail).getByText("Due soon")).toBeInTheDocument();
    expect(within(detail).getByText("72%")).toBeInTheDocument();
    expect(within(detail).getByText("30 days from issue")).toBeInTheDocument();
    expect(within(detail).getByText("notice.pdf")).toBeInTheDocument();
    expect(
      within(detail).getByRole("progressbar", {
        name: "Elapsed time for Reply filing",
      }),
    ).toBeInTheDocument();
  });

  it("closes the selected case and shows the server message", async () => {
    const user = userEvent.setup();
    await renderPage();

    const detail = await screen.findByRole("region", { name: "Case detail" });
    await user.click(within(detail).getByRole("button", { name: "Close case" }));

    expect(await screen.findByText("1 case closed")).toBeInTheDocument();

    const posts = callsTo("POST", "/api/gst/proceedings/action");
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toEqual({
      action: "close",
      case_ids: ["case-open-1"],
    });
    expect(posts[0].headers["X-Requested-With"]).toBe("AayDocCapioWeb");

    await waitFor(() => {
      expect(callsTo("GET", "/api/gst/proceedings").length).toBeGreaterThanOrEqual(2);
    });
  });

  it("marks an open unreplied notice as replied and hides the action for a closed order", async () => {
    const user = userEvent.setup();
    await renderPage({
      "POST /api/gst/proceedings/action": {
        body: {
          action: "replied",
          changed: 1,
          message: "1 case marked as replied",
        },
      },
    });

    const detail = await screen.findByRole("region", { name: "Case detail" });
    const markReplied = within(detail).getByRole("button", {
      name: "Mark replied",
    });
    expect(markReplied).toBeEnabled();

    await user.click(markReplied);
    expect(await screen.findByText("1 case marked as replied")).toBeInTheDocument();

    const posts = callsTo("POST", "/api/gst/proceedings/action");
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toEqual({
      action: "replied",
      case_ids: ["case-open-1"],
    });
    expect(posts[0].headers["X-Requested-With"]).toBe("AayDocCapioWeb");

    const list = screen.getByRole("region", { name: "Case list" });
    await user.click(
      within(list).getByRole("button", { name: /DRC-07 Demand order/i }),
    );
    expect(
      within(detail).queryByRole("button", { name: "Mark replied" }),
    ).not.toBeInTheDocument();
    expect(
      within(detail).getByRole("button", { name: "Reopen case" }),
    ).toBeInTheDocument();
  });

  it("filters cases by search text, status and notice type", async () => {
    const user = userEvent.setup();
    await renderPage();

    const list = await screen.findByRole("region", { name: "Case list" });
    const detail = screen.getByRole("region", { name: "Case detail" });

    await user.type(screen.getByLabelText("Search cases"), "ZD0001234567891");
    expect(screen.getByText(/Showing 1 of 2 cases/)).toBeInTheDocument();
    expect(
      within(list).queryByRole("button", { name: /DRC-01 Show cause notice/i }),
    ).not.toBeInTheDocument();
    expect(
      within(list).getByRole("button", { name: /DRC-07 Demand order/i }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      within(detail).getByRole("heading", { name: "DRC-07 Demand order" }),
    ).toBeInTheDocument();

    await user.clear(screen.getByLabelText("Search cases"));
    await user.selectOptions(screen.getByLabelText("Status"), "Closed");
    expect(screen.getByText(/Showing 1 of 2 cases/)).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Notice type"), "DRC-01");
    expect(screen.getByText(/Showing 0 of 2 cases/)).toBeInTheDocument();
    expect(
      screen.getByText("No cases match the current filters."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Select a case to see its details."),
    ).toBeInTheDocument();
  });

  it("shows the empty state with download links", async () => {
    await renderPage({
      "GET /api/gst/proceedings": { body: structuredClone(emptyProceedings) },
    });

    expect(
      await screen.findByText("No GST proceedings have been downloaded yet."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Download GST documents" }),
    ).toHaveAttribute("href", "/gst?tab=downloads&docType=gst_proceedings");
    expect(
      screen.getByRole("link", { name: "Browse saved documents" }),
    ).toHaveAttribute("href", "/gst?tab=documents");
    expect(screen.getByRole("link", { name: "Back to GST" })).toHaveAttribute(
      "href",
      "/gst",
    );
  });

  it("shows an error state and retries loading the proceedings", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    await renderPage({
      "GET /api/gst/proceedings": () => {
        attempts += 1;
        if (attempts === 1) {
          return {
            status: 500,
            body: { detail: "The GST proceedings folder could not be read." },
          };
        }
        return { body: structuredClone(sampleProceedings) };
      },
    });

    expect(
      await screen.findByText("Could not load GST proceedings"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("The GST proceedings folder could not be read."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));
    const list = await screen.findByRole("region", { name: "Case list" });
    expect(
      within(list).getByRole("button", { name: /DRC-01 Show cause notice/i }),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(attempts).toBeGreaterThanOrEqual(2);
    });
  });

  it("shows GST sync updates with case links and starts a GST sync", async () => {
    const user = userEvent.setup();
    await renderPage({
      "GET /api/gst/proceedings/sync/history": {
        body: {
          active_job_id: "",
          runs: [
            {
              id: "run-gst-1",
              job_id: "job-sync-gst-1",
              module: "gst",
              started_at: "2026-01-02T09:00:00",
              finished_at: "2026-01-02T09:03:00",
              status: "completed",
              year_label: "2025-26",
              counts: {
                clients: 2,
                success: 2,
                partial: 0,
                empty: 0,
                failed: 0,
                updates: 1,
                new_cases: 1,
                updated_cases: 0,
              },
              clients: [],
              updates: [
                {
                  id: "case-open-1",
                  label: "DRC-01 Show cause notice",
                  change: "new",
                  changes: ["New case saved from portal"],
                },
              ],
              errors: [],
              successes: [
                {
                  client_id: "c2",
                  name: "Second Sample Client",
                  message: "1 new case found.",
                },
              ],
            },
          ],
        },
      },
    });

    expect(await screen.findByText("Sync GST notices")).toBeInTheDocument();
    const updateLink = await screen.findByRole("link", {
      name: "DRC-01 Show cause notice",
    });
    expect(updateLink).toHaveAttribute(
      "href",
      "/gst/proceedings?case=case-open-1",
    );
    expect(screen.getByRole("link", { name: "Updates (1)" })).toHaveAttribute(
      "href",
      "/gst/proceedings",
    );
    expect(screen.getByRole("link", { name: "Errors (0)" })).toHaveAttribute(
      "href",
      "/gst/proceedings?sync=errors",
    );

    await user.click(
      screen.getByRole("button", { name: /start GST notices sync/i }),
    );
    await waitFor(() => {
      expect(callsTo("POST", "/api/gst/proceedings/sync")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/gst/proceedings/sync")[0].body).toEqual({
      client_ids: ["c2", "c3"],
      year_label: "2025-26",
    });
  });
});
