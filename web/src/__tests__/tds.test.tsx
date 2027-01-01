import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { TdsPage } from "@/pages/TdsPage";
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

const tdsChallansBody = {
  challans: [
    {
      id: "tds-1",
      filename: "26Q_2025-26.pdf",
      client_id: "c1",
      client_label: "Sample Client (AABCP1234F)",
      client_name: "Sample Client",
      year: "2025-26",
      status: "Paid",
      doc_type: "tds_challan",
      payment_type: "TDS on salaries",
      size_label: "88 KB",
      modified: "2026-01-02T10:00:00",
      download_url: "/api/tds/challans/tds-1/download",
    },
    {
      id: "tds-2",
      filename: "26QB_2024-25.pdf",
      client_id: "c2",
      client_label: "Second Sample Client (AAACT5678G)",
      client_name: "Second Sample Client",
      year: "2024-25",
      status: "Pending",
      doc_type: "tds_challan",
      payment_type: "TDS on property",
      size_label: "64 KB",
      modified: "2025-12-15T10:00:00",
      download_url: "/api/tds/challans/tds-2/download",
    },
  ],
};

type ExtraRoutes = Record<string, MockRoute | MockHandler>;

async function renderTds(extra: ExtraRoutes = {}) {
  mockFetch({
    ...defaultAuthenticatedRoutes(),
    "GET /api/tds/challans": { body: structuredClone(tdsChallansBody) },
    ...extra,
  });
  const { element, queryClient } = wrapWithProviders(<TdsPage />);
  const utils = render(element);
  return { queryClient, ...utils };
}

describe("tds page", () => {
  it("renders the deductor workspace, quick action links and desktop-only note", async () => {
    await renderTds();

    expect(
      screen.getByRole("heading", { name: "TDS / TCS" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Deductor \(TAN\) workspace/)).toBeInTheDocument();
    expect(
      screen.getByText(
        "Generating new TDS/TCS challans is still desktop-only for now; use the desktop app under TDS to create a new challan.",
      ),
    ).toBeInTheDocument();

    expect(
      screen.getByRole("link", { name: "Download TDS/TCS Challans" }),
    ).toHaveAttribute("href", "/tds?tab=downloads&docType=tds_challans");
    expect(
      screen.getByRole("link", { name: "Browse saved documents" }),
    ).toHaveAttribute("href", "/tds?tab=documents");
  });

  it("embeds TDS downloads and documents tabs inside the workspace", async () => {
    const user = userEvent.setup();
    await renderTds();
    await screen.findByText("26Q_2025-26.pdf");

    await user.click(screen.getByRole("button", { name: "Downloads" }));
    expect(await screen.findByText(/start a new download/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^tds\/tcs challans$/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/^26as\/form 168$/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/^gst proceedings$/i)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Documents" }));
    expect(await screen.findByText("26AS.txt")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /download 26as\.txt/i })).toBeInTheDocument();
  });

  it("renders saved TDS/TCS challans with download links", async () => {
    await renderTds();

    expect(await screen.findByText("26Q_2025-26.pdf")).toBeInTheDocument();
    expect(screen.getByText("26QB_2024-25.pdf")).toBeInTheDocument();
    expect(screen.getByText("TDS on salaries")).toBeInTheDocument();
    expect(screen.getByText("TDS on property")).toBeInTheDocument();
    expect(screen.getByText("88 KB")).toBeInTheDocument();
    expect(screen.getAllByText("Paid").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Pending").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sample Client").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Second Sample Client").length).toBeGreaterThan(
      0,
    );

    const first = screen.getByRole("link", {
      name: /download 26q_2025-26\.pdf/i,
    });
    expect(first).toHaveAttribute("href", "/api/tds/challans/tds-1/download");
    expect(first).toHaveAttribute("download");

    const second = screen.getByRole("link", {
      name: /download 26qb_2024-25\.pdf/i,
    });
    expect(second).toHaveAttribute("href", "/api/tds/challans/tds-2/download");
  });

  it("shows an empty state when no TDS/TCS challans are saved", async () => {
    await renderTds({
      "GET /api/tds/challans": { body: { challans: [] } },
    });

    expect(
      await screen.findByText("No saved TDS/TCS challans were found."),
    ).toBeInTheDocument();
  });

  it("shows an error with a retry button that reloads", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    const route: MockHandler = () => {
      attempts += 1;
      if (attempts === 1) {
        return {
          status: 500,
          body: { detail: "The TDS challan folder could not be read." },
        };
      }
      return { body: structuredClone(tdsChallansBody) };
    };
    await renderTds({ "GET /api/tds/challans": route });

    expect(
      await screen.findByText(/could not load saved tds\/tcs challans/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText("The TDS challan folder could not be read."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /try again/i }));

    expect(await screen.findByText("26Q_2025-26.pdf")).toBeInTheDocument();
    expect(callsTo("GET", "/api/tds/challans").length).toBeGreaterThanOrEqual(
      2,
    );
  });

  it("requests fresh data when the client and year filters change", async () => {
    const user = userEvent.setup();
    await renderTds();
    await screen.findByText("26Q_2025-26.pdf");

    expect(callsTo("GET", "/api/tds/challans")).toHaveLength(1);

    await user.click(
      screen.getByRole("combobox", { name: /filter tds challans by client/i }),
    );
    await user.click(
      await screen.findByRole("option", { name: /second sample client/i }),
    );
    await waitFor(() => {
      expect(callsTo("GET", "/api/tds/challans").length).toBeGreaterThanOrEqual(
        2,
      );
    });

    await user.click(
      screen.getByRole("combobox", { name: /filter tds challans by year/i }),
    );
    await user.click(await screen.findByRole("option", { name: "2024-25" }));
    await waitFor(() => {
      expect(callsTo("GET", "/api/tds/challans").length).toBeGreaterThanOrEqual(
        3,
      );
    });
  });
});
