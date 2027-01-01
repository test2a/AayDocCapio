import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { IncomeTaxPage } from "@/pages/IncomeTaxPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  makeSampleJob,
  mockFetch,
  wrapWithProviders,
  type MockHandler,
  type MockRoute,
} from "@/test/mockApi";

beforeEach(() => {
  window.localStorage.clear();
});

const returnStatusBody = {
  years: ["2025-26", "2024-25"],
  rows: [
    {
      pan: "AABCP1234F",
      client_id: "c1",
      name: "Sample Client",
      year: "2025-26",
      status: "Filed",
      status_date: "2025-09-10",
      filing_date: "2025-09-05",
      ack_no: "123456789012345",
      section: "139(1)",
      revised_section: "",
      refund_status: "Refund paid",
    },
  ],
};

const challansBody = {
  challans: [
    {
      id: "ch-1",
      filename: "26QB_2025-26.pdf",
      client_id: "c1",
      client_label: "Sample Client (AABCP1234F)",
      client_name: "Sample Client",
      year: "2025-26",
      status: "Paid",
      doc_type: "challan",
      payment_type: "Self assessment tax",
      size_label: "120 KB",
      modified: "2026-01-01T09:00:00",
      download_url: "/api/income-tax/challans/ch-1/download",
    },
  ],
};

type ExtraRoutes = Record<string, MockRoute | MockHandler>;

async function renderIncomeTax(extra: ExtraRoutes = {}, initialPath = "/") {
  mockFetch({
    ...defaultAuthenticatedRoutes(),
    "GET /api/income-tax/return-status": {
      body: structuredClone(returnStatusBody),
    },
    "GET /api/income-tax/challans": { body: structuredClone(challansBody) },
    ...extra,
  });
  const { element, queryClient } = wrapWithProviders(<IncomeTaxPage />, initialPath);
  const utils = render(element);
  return { queryClient, ...utils };
}

describe("income tax page", () => {
  it("renders return status rows and quick action links", async () => {
    await renderIncomeTax();

    expect(await screen.findByText("123456789012345")).toBeInTheDocument();
    expect(screen.getAllByText("Sample Client").length).toBeGreaterThan(0);
    expect(screen.getAllByText("AABCP1234F").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2025-26").length).toBeGreaterThan(0);
    expect(screen.getByText("Filed")).toBeInTheDocument();
    expect(screen.getByText("Filed on 2025-09-05")).toBeInTheDocument();
    expect(screen.getByText("Status date 2025-09-10")).toBeInTheDocument();
    expect(screen.getByText("139(1)")).toBeInTheDocument();
    expect(screen.getByText("Refund paid")).toBeInTheDocument();

    expect(
      screen.getByRole("link", { name: "Download 26AS / Form 168" }),
    ).toHaveAttribute("href", "/income-tax?tab=downloads&docType=26as");
    expect(
      screen.getByRole("link", { name: "Download Filed Returns" }),
    ).toHaveAttribute("href", "/income-tax?tab=downloads&docType=filed_returns");
    expect(
      screen.getByRole("link", { name: "Download AIS/TIS" }),
    ).toHaveAttribute("href", "/income-tax?tab=downloads&docType=ais_tis");
    expect(
      screen.getByRole("link", { name: "Download e-Proceedings" }),
    ).toHaveAttribute("href", "/income-tax?tab=downloads&docType=e_proceedings");
    expect(
      screen.getByRole("link", { name: "Download Tax Challans" }),
    ).toHaveAttribute("href", "/income-tax?tab=downloads&docType=challans");
    expect(
      screen.getByRole("link", { name: "Download Filed IT Forms" }),
    ).toHaveAttribute("href", "/income-tax?tab=downloads&docType=filed_forms");
    expect(
      screen.getByRole("link", { name: "Browse saved documents" }),
    ).toHaveAttribute("href", "/income-tax?tab=documents");
    expect(
      screen.getByRole("link", { name: "Open e-Proceedings" }),
    ).toHaveAttribute("href", "/income-tax/proceedings");
    expect(
      screen.getByRole("link", { name: "Computation of Income" }),
    ).toHaveAttribute("href", "/income-tax/computation");
  });

  it("runs a live return status check for selected clients", async () => {
    const user = userEvent.setup();
    const job = makeSampleJob({
      id: "job-rs",
      kind: "return_status",
      status: "completed",
      message: "Return status check finished.",
      can_stop: false,
      client_count: 1,
      year_labels: ["2025-26"],
      doc_types: [{ id: "return_status", label: "Return Status" }],
      progress: { done: 1, total: 1, percent: 100 },
      rows: [
        {
          id: "c1::2025-26",
          client_id: "c1",
          name: "Sample Client",
          pan_masked: "AABXXXXXXX",
          year_label: "2025-26",
          status: "ITR processed (10-Sep-2025)",
          terminal: true,
        },
      ],
      logs: [
        { seq: 1, ts: "09:00:01", line: "Checked AABXXXXXXX: ITR processed." },
      ],
    });
    await renderIncomeTax({
      "POST /api/income-tax/return-status/check": {
        status: 201,
        body: { job },
      },
      "GET /api/jobs/job-rs": { body: { job } },
    });

    await screen.findByText("123456789012345");
    await user.click(await screen.findByLabelText(/^Sample Client/i));
    await user.click(
      screen.getByRole("button", { name: /^check return status$/i }),
    );

    await waitFor(() => {
      expect(
        callsTo("POST", "/api/income-tax/return-status/check"),
      ).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/income-tax/return-status/check")[0];
    expect(call.body).toEqual({ client_ids: ["c1"], year: "2025-26" });
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(await screen.findAllByText(/ITR processed/)).not.toHaveLength(0);
    expect(screen.getByText("job-rs")).toBeInTheDocument();
    expect(screen.getByText("Checked AABXXXXXXX: ITR processed.")).toBeInTheDocument();
  });

  it("embeds scoped Income Tax downloads and documents tabs", async () => {
    const user = userEvent.setup();
    await renderIncomeTax();

    await screen.findByText("123456789012345");
    await user.click(screen.getByRole("button", { name: "Downloads" }));

    expect(await screen.findByText(/start a new download/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^26as\/form 168$/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^e-proceedings$/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/^gst proceedings$/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/^tds\/tcs challans$/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Documents" }));
    expect(await screen.findByText("26AS.txt")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /download 26as\.txt/i })).toBeInTheDocument();
  });

  it("opens the Downloads tab from a query link with a preset document type", async () => {
    await renderIncomeTax({}, "/income-tax?tab=downloads&docType=ais_tis");

    expect(await screen.findByText(/start a new download/i)).toBeInTheDocument();
    expect(await screen.findByLabelText(/^ais\/tis$/i)).toBeChecked();
    expect(screen.queryByLabelText(/^gst proceedings$/i)).not.toBeInTheDocument();
  });

  it("shows saved challans with a download link", async () => {
    await renderIncomeTax();

    expect(await screen.findByText("26QB_2025-26.pdf")).toBeInTheDocument();
    expect(screen.getByText("Self assessment tax")).toBeInTheDocument();
    expect(screen.getByText("120 KB")).toBeInTheDocument();

    const download = screen.getByRole("link", {
      name: /download 26qb_2025-26\.pdf/i,
    });
    expect(download).toHaveAttribute(
      "href",
      "/api/income-tax/challans/ch-1/download",
    );
    expect(download).toHaveAttribute("download");
  });

  it("shows empty states when nothing is saved", async () => {
    await renderIncomeTax({
      "GET /api/income-tax/return-status": {
        body: { years: [], rows: [] },
      },
      "GET /api/income-tax/challans": { body: { challans: [] } },
    });

    expect(
      await screen.findByText(/no return status has been saved yet/i),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("No saved Income Tax challans were found."),
    ).toBeInTheDocument();
  });

  it("shows a return status error with a retry button that reloads", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    const route: MockHandler = () => {
      attempts += 1;
      if (attempts === 1) {
        return {
          status: 500,
          body: { detail: "Return status is not available right now." },
        };
      }
      return { body: structuredClone(returnStatusBody) };
    };
    await renderIncomeTax({
      "GET /api/income-tax/return-status": route,
    });

    expect(
      await screen.findByText(/could not load return status/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Return status is not available right now."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /try again/i }));

    expect(await screen.findByText("123456789012345")).toBeInTheDocument();
    expect(
      callsTo("GET", "/api/income-tax/return-status").length,
    ).toBeGreaterThanOrEqual(2);
  });

  it("shows a saved challans error with a retry button that reloads", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    const route: MockHandler = () => {
      attempts += 1;
      if (attempts === 1) {
        return {
          status: 500,
          body: { detail: "The challan folder could not be read." },
        };
      }
      return { body: structuredClone(challansBody) };
    };
    await renderIncomeTax({
      "GET /api/income-tax/challans": route,
    });

    expect(
      await screen.findByText(/could not load saved challans/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText("The challan folder could not be read."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /try again/i }));

    expect(await screen.findByText("26QB_2025-26.pdf")).toBeInTheDocument();
    expect(
      callsTo("GET", "/api/income-tax/challans").length,
    ).toBeGreaterThanOrEqual(2);
  });

  it("requests fresh data when the year and client filters change", async () => {
    const user = userEvent.setup();
    await renderIncomeTax();
    await screen.findByText("123456789012345");
    await screen.findByText("26QB_2025-26.pdf");

    expect(callsTo("GET", "/api/income-tax/return-status")).toHaveLength(1);
    await user.click(
      screen.getByRole("combobox", { name: /filter return status by year/i }),
    );
    await user.click(await screen.findByRole("option", { name: "2024-25" }));
    await waitFor(() => {
      expect(
        callsTo("GET", "/api/income-tax/return-status").length,
      ).toBeGreaterThanOrEqual(2);
    });

    expect(callsTo("GET", "/api/income-tax/challans")).toHaveLength(1);
    await user.click(
      screen.getByRole("combobox", { name: /filter challans by client/i }),
    );
    await user.click(
      await screen.findByRole("option", { name: /second sample client/i }),
    );
    await waitFor(() => {
      expect(
        callsTo("GET", "/api/income-tax/challans").length,
      ).toBeGreaterThanOrEqual(2);
    });
  });
});
