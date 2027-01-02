import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { ComputationPage } from "@/pages/ComputationPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
  type MockHandler,
  type MockRoute,
} from "@/test/mockApi";

beforeEach(() => {
  window.localStorage.clear();
});

const clientsBody = {
  clients: [
    {
      id: "c1",
      name: "Sample Client",
      pan: "AABCP1234F",
      id_type: "PAN",
      email: "client@example.com",
      cc: "",
      group: "Sample Group",
      gst_username: "",
      tds_username: "",
      traces_username: "",
      enable_income_tax: true,
      enable_gst: false,
      enable_tds: false,
      credential_invalid: false,
      has_it_credential: true,
      has_birth_date: true,
      has_gst_credential: false,
      has_tds_credential: false,
      has_traces_credential: false,
    },
  ],
};

const optionsBody = {
  years: [
    { label: "AY 2025-26", year_type: "AY", value: "2025-26" },
    { label: "TY 2026-27", year_type: "TY", value: "2026-27" },
  ],
};

const computationBody = {
  available: true,
  client_id: "c1",
  client_name: "Sample Client",
  year_type: "AY",
  value: "2025-26",
  label: "AY 2025-26",
  coverage: {
    itr_found: true,
    itr_filings: ["ITR-1"],
    statement_found: true,
    statement_kind: "26AS",
    ais_found: true,
    tis_found: false,
    gaps: ["TIS was not found."],
    description: "ITR JSON, 26AS and AIS were found for this year.",
  },
  message: "",
  rows_a: [
    {
      section: "1",
      label: "Salary income",
      amount: 1200000,
      source: "ITR JSON",
    },
  ],
  rows_b: [
    {
      section: "2",
      label: "TDS deducted",
      amount: 50000,
      source: "26AS",
    },
  ],
  reconciliation: [
    {
      kind: "TDS",
      key: "salary_tds",
      label: "TDS on salary",
      itr_amount: 50000,
      source_amount: 52000,
      difference: -2000,
      state: "Mismatch",
    },
  ],
  ais_item_count: 3,
  gaps: ["AIS items are informational only."],
  download_url: "/api/income-tax/computation/download",
};

type ExtraRoutes = Record<string, MockRoute | MockHandler>;

function renderComputation(extra: ExtraRoutes = {}) {
  mockFetch({
    ...defaultAuthenticatedRoutes(),
    "GET /api/clients": { body: structuredClone(clientsBody) },
    "GET /api/income-tax/computation/options": {
      body: structuredClone(optionsBody),
    },
    "GET /api/income-tax/computation": {
      body: structuredClone(computationBody),
    },
    ...extra,
  });
  const { element, queryClient } = wrapWithProviders(<ComputationPage />);
  const utils = render(element);
  return { queryClient, ...utils };
}

describe("computation page", () => {
  it("renders heading and selectors, auto-selects the first client and year, and builds on Generate", async () => {
    const user = userEvent.setup();
    renderComputation();

    expect(
      screen.getByRole("heading", { name: "Computation of Income" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /back to income tax/i }),
    ).toHaveAttribute("href", "/income-tax");

    const clientSelect = await screen.findByRole("combobox", { name: "Client" });
    const yearSelect = await screen.findByRole("combobox", { name: "Year" });
    await waitFor(() => {
      expect(clientSelect).toHaveTextContent("Sample Client (AABCP1234F)");
    });
    await waitFor(() => {
      expect(yearSelect).toHaveTextContent("AY 2025-26");
    });

    // Nothing is requested until Generate is clicked.
    expect(callsTo("GET", "/api/income-tax/computation")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Generate" }));

    await waitFor(() => {
      expect(callsTo("GET", "/api/income-tax/computation")).toHaveLength(1);
    });

    expect(
      await screen.findByText(
        "ITR JSON, 26AS and AIS were found for this year.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Coverage" })).toBeInTheDocument();
    expect(screen.getByText("Salary income")).toBeInTheDocument();
    expect(screen.getByText("12,00,000")).toBeInTheDocument();
    expect(screen.getByText("TDS deducted")).toBeInTheDocument();
    expect(screen.getAllByText("50,000").length).toBeGreaterThan(0);
    expect(
      screen.getByText("3 AIS information items are included in the Excel export."),
    ).toBeInTheDocument();
    expect(screen.getByText("TIS was not found.")).toBeInTheDocument();
    expect(
      screen.getByText("AIS items are informational only."),
    ).toBeInTheDocument();

    const download = screen.getByRole("link", { name: /download excel/i });
    expect(download.getAttribute("href")).toContain(
      "/api/income-tax/computation/download",
    );
    expect(download).toHaveAttribute("download");

    // Sensitive client fields are never shown on this page.
    expect(screen.queryByText(/password/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/date of birth|\bdob\b/i)).not.toBeInTheDocument();
  });

  it("switches to the Part C tab and shows the reconciliation row and state", async () => {
    const user = userEvent.setup();
    renderComputation();

    await screen.findByText("Sample Client (AABCP1234F)", { exact: false });
    await user.click(screen.getByRole("button", { name: "Generate" }));
    await screen.findByText(
      "ITR JSON, 26AS and AIS were found for this year.",
    );

    const partA = screen.getByRole("button", { name: "Part A - Income" });
    const partB = screen.getByRole("button", { name: "Part B - Taxes" });
    const partC = screen.getByRole("button", { name: "Part C - Reconciliation" });
    expect(partA).toHaveAttribute("aria-pressed", "true");
    expect(partC).toHaveAttribute("aria-pressed", "false");

    await user.click(partC);

    expect(partC).toHaveAttribute("aria-pressed", "true");
    expect(partB).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("salary_tds")).toBeInTheDocument();
    expect(screen.getByText("TDS on salary")).toBeInTheDocument();
    expect(screen.getByText("Mismatch")).toBeInTheDocument();
    expect(screen.getByText("-2,000")).toBeInTheDocument();
    expect(screen.getByText("52,000")).toBeInTheDocument();
  });

  it("shows a warning and no download link or tables when the computation is unavailable", async () => {
    const user = userEvent.setup();
    renderComputation({
      "GET /api/income-tax/computation": {
        body: {
          ...structuredClone(computationBody),
          available: false,
          message: "No ITR JSON was found for this client and year.",
          rows_a: [],
          rows_b: [],
          reconciliation: [],
          ais_item_count: 0,
        },
      },
    });

    await screen.findByText("Sample Client (AABCP1234F)", { exact: false });
    await user.click(screen.getByRole("button", { name: "Generate" }));

    expect(
      await screen.findByText(
        "No ITR JSON was found for this client and year.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /download excel/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Part A - Income" }),
    ).not.toBeInTheDocument();
  });

  it("shows a plain error when the computation fails and Try again requests it again", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    const route: MockHandler = () => {
      attempts += 1;
      if (attempts === 1) {
        return {
          status: 500,
          body: { detail: "The saved ITR JSON could not be read." },
        };
      }
      return { body: structuredClone(computationBody) };
    };
    renderComputation({
      "GET /api/income-tax/computation": route,
    });

    await screen.findByText("Sample Client (AABCP1234F)", { exact: false });
    await user.click(screen.getByRole("button", { name: "Generate" }));

    expect(
      await screen.findByText("The saved ITR JSON could not be read."),
    ).toBeInTheDocument();
    expect(callsTo("GET", "/api/income-tax/computation")).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: /try again/i }));

    expect(
      await screen.findByText(
        "ITR JSON, 26AS and AIS were found for this year.",
      ),
    ).toBeInTheDocument();
    expect(callsTo("GET", "/api/income-tax/computation").length).toBeGreaterThanOrEqual(2);
    expect(attempts).toBeGreaterThanOrEqual(2);
  });

  it("links to Clients when there are no clients", async () => {
    renderComputation({
      "GET /api/clients": { body: { clients: [] } },
    });

    expect(await screen.findByText("No clients yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /open clients/i })).toHaveAttribute(
      "href",
      "/clients",
    );
  });

  it("explains when no year is enabled", async () => {
    renderComputation({
      "GET /api/income-tax/computation/options": { body: { years: [] } },
    });

    expect(await screen.findByText(/no year is enabled in desktop settings/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate" })).toBeDisabled();
  });
});
