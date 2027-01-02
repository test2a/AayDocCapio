import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { IncomeTaxProceedingsPage } from "@/pages/IncomeTaxProceedingsPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
  type MockHandler,
  type MockRoute,
} from "@/test/mockApi";
import type { EprocProceedingsResponse } from "@/types";

beforeEach(() => {
  window.localStorage.clear();
});

function makeFixture(): EprocProceedingsResponse {
  return {
    cases: [
      {
        id: "case-1",
        pan: "AABCP1234F",
        name: "Sample Client",
        ays: ["2025-26"],
        case_open: true,
        remanded: false,
        assessee: {
          name: "Sample Client",
          pan: "AABCP1234F",
          email: "client@example.com",
          phone: "",
          ward: "Sample Ward",
          umbrella: "",
        },
        docs: [
          {
            id: "doc-1",
            kind: "notice",
            title: "Notice under section 143(2)",
            section: "143(2)",
            issued: "2025-12-01",
            served: "2025-12-03",
            reply_deadline: "2026-01-10",
            urg: "High",
            triggered_by: "",
            remands: "",
            parent: "",
            note: "Reply with supporting documents.",
            files: ["AY_2025_26/notice.pdf"],
            inferred: {},
            status: "Awaiting reply",
            responded: false,
            viewed_by_ao: "",
            responded_on: "",
            responses: [],
            din: "DIN1234567",
          },
          {
            id: "doc-2",
            kind: "reply",
            title: "Reply filed",
            section: "143(2)",
            issued: "2025-12-20",
            served: "",
            reply_deadline: "",
            urg: "",
            triggered_by: "",
            remands: "",
            parent: "doc-1",
            note: "Reply submitted with ledger copies.",
            files: ["AY_2025_26/reply.pdf"],
            inferred: {},
            status: "Filed",
            responded: true,
            viewed_by_ao: "Yes",
            responded_on: "2025-12-21",
            responses: [{ question: "Sample question", answer: "Sample answer" }],
            din: "",
          },
        ],
        appeals: [
          {
            id: "appeal-1",
            forum: "CIT(A)",
            against: "Order under section 143(3)",
            filed: "2025-12-15",
            status: "Pending",
            grounds: "Disallowance of expenses",
            steps: [
              { label: "Appeal filed", date: "2025-12-15", done: true },
              { label: "Hearing", date: "", done: false },
            ],
          },
        ],
        proc_name: "Assessment proceeding",
        year_label: "2025-26",
        downloaded_at: "2026-01-01T09:00:00",
        inferred_links: false,
        hearings: [
          {
            notice_ref: "doc-1",
            vc_datetime: "2026-01-05 11:00",
            status: "Scheduled",
            reason: "Reply hearing",
            request_date: "",
            itd_response_date: "",
            recording_url: "",
            join_link: "",
            vc_password: "",
            files: ["AY_2025_26/hearing.pdf"],
          },
        ],
        vc_requestable: false,
        owner: "Sample Owner",
        represented: true,
        limitations: [
          {
            key: "lim-1",
            title: "Completion of assessment",
            provision: "143(3)",
            due_date: "2026-03-31",
            status: "Open",
            elapsed_pct: 42,
            source_doc: "doc-1",
          },
        ],
        doc_counts: { notice: 1, reply: 1 },
        related_ids: ["case-2"],
      },
      {
        id: "case-2",
        pan: "AABCP1234F",
        name: "Sample Client",
        ays: ["2024-25"],
        case_open: false,
        remanded: false,
        assessee: {
          name: "Sample Client",
          pan: "AABCP1234F",
          email: "client@example.com",
          phone: "",
          ward: "Sample Ward",
          umbrella: "",
        },
        docs: [],
        appeals: [],
        proc_name: "Penalty proceeding",
        year_label: "2024-25",
        downloaded_at: "2025-12-20T09:00:00",
        inferred_links: false,
        hearings: [],
        vc_requestable: false,
        owner: "",
        represented: false,
        limitations: [],
        doc_counts: {},
        related_ids: ["case-1"],
      },
    ],
    kpis: {
      cases: 2,
      open_cases: 1,
      fresh_notices: 1,
      due7: 1,
      due15: 2,
      under_appeal: 1,
      closed_by_order: 1,
      remanded: 0,
      overdue_limitations: 1,
      awaiting_reply: 1,
    },
    radar: {
      notices_issued: { today: 1, d7: 2, d15: 3, d30: 4 },
      replies_due: { today: 0, d7: 1, d15: 1, d30: 2 },
      replies_filed: { today: 2, d7: 2, d15: 3, d30: 5 },
      orders_passed: { today: 0, d7: 0, d15: 1, d30: 1 },
    },
    sections: ["143(2)", "271(1)(c)"],
  };
}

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
    "GET /api/income-tax/proceedings": {
      body: structuredClone(makeFixture()),
    },
    ...extra,
  });
  const { element } = wrapWithProviders(
    <IncomeTaxProceedingsPage />,
    "/income-tax/proceedings",
  );
  return render(element);
}

describe("income tax e-Proceedings page", () => {
  it("renders heading, summary cards, case list and selects the first case", async () => {
    await renderPage();

    expect(
      await screen.findByRole("heading", { level: 1, name: "e-Proceedings" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Track Income Tax notices, replies, appeals and limitation dates saved on this server.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /back to income tax/i }),
    ).toHaveAttribute("href", "/income-tax");

    const firstButton = await screen.findByRole("button", {
      name: /assessment proceeding/i,
    });

    expect(within(screen.getByLabelText("Cases")).getByText("2")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Open cases")).getByText("1")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Fresh notices")).getByText("1")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Due in 7 days")).getByText("1")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Due in 15 days")).getByText("2")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Under appeal")).getByText("1")).toBeInTheDocument();
    expect(
      within(screen.getByLabelText("Overdue limitations")).getByText("1"),
    ).toBeInTheDocument();
    const secondButton = screen.getByRole("button", {
      name: /penalty proceeding/i,
    });
    expect(firstButton).toHaveAttribute("aria-pressed", "true");
    expect(secondButton).toHaveAttribute("aria-pressed", "false");

    const detail = screen.getByRole("region", { name: "Case details" });
    expect(
      within(detail).getByRole("heading", { level: 2, name: "Sample Client" }),
    ).toBeInTheDocument();
    expect(within(detail).getAllByText("AABCP1234F").length).toBeGreaterThan(0);
    expect(within(detail).getAllByText("2025-26").length).toBeGreaterThan(0);
    expect(
      within(detail).getByRole("button", { name: "Close case" }),
    ).toBeInTheDocument();
    expect(within(detail).getByText("2026-01-05 11:00")).toBeInTheDocument();
    expect(within(detail).getByText("Reply hearing")).toBeInTheDocument();
    expect(
      within(detail).getByRole("link", { name: /download hearing\.pdf/i }),
    ).toBeInTheDocument();
  });

  it("switches the selected case when another case is clicked", async () => {
    const user = userEvent.setup();
    await renderPage();

    const secondButton = await screen.findByRole("button", {
      name: /penalty proceeding/i,
    });
    await user.click(secondButton);

    await waitFor(() => {
      expect(secondButton).toHaveAttribute("aria-pressed", "true");
    });
    expect(
      screen.getByRole("button", { name: /assessment proceeding/i }),
    ).toHaveAttribute("aria-pressed", "false");

    const detail = screen.getByRole("region", { name: "Case details" });
    expect(within(detail).getByText(/Penalty proceeding/)).toBeInTheDocument();
    expect(within(detail).getAllByText(/2024-25/).length).toBeGreaterThan(0);
    expect(
      within(detail).getByRole("button", { name: "Reopen case" }),
    ).toBeInTheDocument();
    expect(
      within(detail).queryByRole("button", { name: "Close case" }),
    ).not.toBeInTheDocument();
  });

  it("shows a deadline-sorted action queue, filters cases by KPI and opens a notice from the queue", async () => {
    const user = userEvent.setup();
    const fixture = makeFixture();
    fixture.cases[0].docs[0].status = "Open";
    fixture.cases[0].docs[0].reply_deadline = shiftedIso(3);
    fixture.cases[0].limitations[0].status = "Overdue";
    await renderPage({
      "GET /api/income-tax/proceedings": { body: fixture },
    });

    const queue = await screen.findByRole("region", { name: "Action queue" });
    expect(within(queue).getByText("Due in 3d")).toBeInTheDocument();
    expect(
      within(queue).getByText(/Assessment proceeding · Section 143\(2\)/),
    ).toBeInTheDocument();
    expect(within(queue).getByText(/Deadline:/)).toBeInTheDocument();

    const due7Card = screen.getByLabelText("Due in 7 days");
    await user.click(within(due7Card).getByRole("button"));
    expect(await screen.findByText("Filtered: Due in 7 days")).toBeInTheDocument();
    expect(screen.getByText(/1 of 2 cases/)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /penalty proceeding/i }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Clear filter" }));
    expect(await screen.findByText(/2 of 2 cases/)).toBeInTheDocument();

    const overdueCard = screen.getByLabelText("Overdue limitations");
    await user.click(within(overdueCard).getByRole("button"));
    expect(await screen.findByText("Filtered: Overdue limitations")).toBeInTheDocument();
    expect(screen.getByText(/1 of 2 cases/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear filter" }));

    await user.click(
      within(queue).getByRole("button", {
        name: /open case for sample client - assessment proceeding/i,
      }),
    );
    expect(
      await screen.findByRole("button", { name: "Documents" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      await screen.findByText("Notice under section 143(2)"),
    ).toBeInTheDocument();
  });

  it("shows document details and encoded download links", async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.click(
      await screen.findByRole("button", { name: "Documents" }),
    );

    expect(
      await screen.findByText("Notice under section 143(2)"),
    ).toBeInTheDocument();
    expect(screen.getByText("Reply filed")).toBeInTheDocument();
    expect(screen.getByText("Awaiting reply")).toBeInTheDocument();
    expect(screen.getByText("Filed")).toBeInTheDocument();

    const link = screen.getByRole("link", { name: /download notice\.pdf/i });
    expect(link).toHaveAttribute("download");
    const href = link.getAttribute("href") ?? "";
    expect(href).toContain("/api/income-tax/proceedings/file");
    expect(href).toContain(`case_id=${encodeURIComponent("case-1")}`);
    expect(href).toContain(
      `path=${encodeURIComponent("AY_2025_26/notice.pdf")}`,
    );

    await user.click(
      screen.getByRole("button", {
        name: /show details for notice under section 143\(2\)/i,
      }),
    );
    expect(await screen.findByText("DIN1234567")).toBeInTheDocument();
    expect(screen.getByText("2025-12-03")).toBeInTheDocument();
    expect(
      screen.getByText("Reply with supporting documents."),
    ).toBeInTheDocument();
  });

  it("shows appeals and limitations data", async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.click(await screen.findByRole("button", { name: "Appeals" }));

    expect(await screen.findByText("CIT(A)")).toBeInTheDocument();
    expect(screen.getByText("Against: Order under section 143(3)")).toBeInTheDocument();
    expect(screen.getByText("Disallowance of expenses")).toBeInTheDocument();
    expect(screen.getByText("Appeal filed")).toBeInTheDocument();
    expect(screen.getByText("Hearing")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Limitations" }));

    expect(
      await screen.findByText("Computed guidance, not legal advice."),
    ).toBeInTheDocument();
    expect(screen.getByText("Completion of assessment")).toBeInTheDocument();
    expect(screen.getByText("143(3)")).toBeInTheDocument();
    expect(screen.getByText("2026-03-31")).toBeInTheDocument();
    expect(screen.getByText("42%")).toBeInTheDocument();
    expect(
      screen.getByRole("progressbar", {
        name: /completion of assessment elapsed/i,
      }),
    ).toHaveAttribute("aria-valuenow", "42");
  });

  it("closes a case, sends the CSRF header and shows success feedback", async () => {
    const user = userEvent.setup();
    let closed = false;
    const getRoute: MockHandler = () => {
      const fixture = makeFixture();
      fixture.cases[0].case_open = !closed;
      return { body: fixture };
    };
    const postRoute: MockHandler = (init) => {
      const body = JSON.parse(String(init?.body ?? "{}")) as {
        case_id?: string;
        closed?: boolean;
      };
      closed = Boolean(body.closed);
      return {
        body: { ok: true, case_id: body.case_id ?? "case-1", closed },
      };
    };

    await renderPage({
      "GET /api/income-tax/proceedings": getRoute,
      "POST /api/income-tax/proceedings/case": postRoute,
    });

    const closeButton = await screen.findByRole("button", {
      name: "Close case",
    });
    await user.click(closeButton);

    expect(await screen.findByText("Case closed.")).toBeInTheDocument();
    await waitFor(() => {
      expect(
        callsTo("POST", "/api/income-tax/proceedings/case"),
      ).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/income-tax/proceedings/case")[0];
    expect(call.body).toEqual({ case_id: "case-1", closed: true });
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");

    expect(
      await screen.findByRole("button", { name: "Reopen case" }),
    ).toBeInTheDocument();
    expect(
      callsTo("GET", "/api/income-tax/proceedings").length,
    ).toBeGreaterThanOrEqual(2);
  });

  it("shows proceedings sync history tabs, links updates to cases and starts a sync", async () => {
    const user = userEvent.setup();
    const syncHistory = {
      active_job_id: "",
      runs: [
        {
          id: "run-2",
          job_id: "job-sync-2",
          module: "it",
          started_at: "2026-01-02T09:00:00",
          finished_at: "2026-01-02T09:05:00",
          status: "completed",
          year_label: "2025-26",
          counts: {
            clients: 2,
            success: 1,
            partial: 0,
            empty: 0,
            failed: 1,
            updates: 2,
            new_cases: 1,
            updated_cases: 1,
          },
          clients: [],
          updates: [
            {
              id: "case-1",
              label: "Assessment proceeding",
              change: "new",
              changes: ["Notice under section 143(2)"],
            },
            {
              id: "case-2",
              label: "Penalty proceeding",
              change: "updated",
              changes: ["Hearing date changed"],
            },
          ],
          errors: [
            {
              client_id: "c3",
              name: "Third Sample Client",
              message: "Sign-in details could not be verified.",
            },
          ],
          successes: [
            {
              client_id: "c1",
              name: "Sample Client",
              message: "2 cases checked, 2 updates found.",
            },
          ],
        },
        {
          id: "run-1",
          job_id: "job-sync-1",
          module: "it",
          started_at: "2026-01-01T09:00:00",
          finished_at: "2026-01-01T09:02:00",
          status: "stopped",
          year_label: "2024-25",
          counts: {
            clients: 2,
            success: 0,
            partial: 0,
            empty: 0,
            failed: 0,
            updates: 0,
            new_cases: 0,
            updated_cases: 0,
          },
          clients: [],
          updates: [],
          errors: [],
          successes: [],
        },
      ],
    };

    await renderPage({
      "GET /api/income-tax/proceedings/sync/history": {
        body: syncHistory,
      },
    });

    expect(await screen.findByText("Sync e-Proceedings")).toBeInTheDocument();
    expect(
      await screen.findByText(/clients in this sync \(2 of 2\)/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("checkbox", { name: /^Sample Client/ }),
    ).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: /^Third Sample Client/ }),
    ).toBeChecked();
    expect(await screen.findByText("1 synced")).toBeInTheDocument();
    expect(screen.getByText("1 failed")).toBeInTheDocument();
    expect(screen.getByText("2 updated")).toBeInTheDocument();

    const updateLink = screen.getByRole("link", {
      name: "Assessment proceeding",
    });
    expect(updateLink).toHaveAttribute(
      "href",
      "/income-tax/proceedings?case=case-1",
    );
    expect(screen.getByText("New")).toBeInTheDocument();
    expect(screen.getByText("Updated")).toBeInTheDocument();

    const changelogLink = screen.getByRole("link", { name: "Changelog (2)" });
    expect(changelogLink).toHaveAttribute(
      "href",
      "/income-tax/proceedings?sync=changelog",
    );
    await user.click(changelogLink);
    expect(
      screen.getByText(/2024-25 \| 0 synced \| 0 failed \| 0 updated/i),
    ).toBeInTheDocument();
    expect(screen.getByText("Stopped")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Changelog (2)" }),
    ).toHaveAttribute("aria-current", "page");

    await user.click(screen.getByRole("link", { name: "Errors (1)" }));
    expect(
      screen.getByText("Sign-in details could not be verified."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: "Failures (2)" }));
    expect(screen.getByText(/status: Stopped/i)).toBeInTheDocument();
    expect(screen.getByText(/status: Completed/i)).toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: "Success (1)" }));
    expect(
      screen.getByText("2 cases checked, 2 updates found."),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /start e-Proceedings sync/i }),
    );

    await waitFor(() => {
      expect(
        callsTo("POST", "/api/income-tax/proceedings/sync"),
      ).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/income-tax/proceedings/sync")[0];
    expect(call.body).toEqual({
      client_ids: ["c1", "c3"],
      year_label: "2025-26",
    });
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(await screen.findByText("Current sync")).toBeInTheDocument();
    expect(
      screen.getByRole("progressbar", { name: /e-Proceedings sync progress/i }),
    ).toHaveAttribute("aria-valuenow", "0");
  });

  it("shows the empty state with a link to download e-Proceedings", async () => {
    await renderPage({
      "GET /api/income-tax/proceedings": {
        body: {
          cases: [],
          kpis: {
            cases: 0,
            open_cases: 0,
            fresh_notices: 0,
            due7: 0,
            due15: 0,
            under_appeal: 0,
            closed_by_order: 0,
            remanded: 0,
            overdue_limitations: 0,
          },
          radar: {},
          sections: [],
        },
      },
    });

    expect(
      await screen.findByText(/no e-Proceedings cases have been downloaded yet/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Download e-Proceedings" }),
    ).toHaveAttribute("href", "/income-tax?tab=downloads&docType=e_proceedings");
  });

  it("shows an error state with a Try again button that reloads", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    const route: MockHandler = () => {
      attempts += 1;
      if (attempts === 1) {
        return {
          status: 500,
          body: { detail: "The e-Proceedings folder could not be read." },
        };
      }
      return { body: structuredClone(makeFixture()) };
    };

    await renderPage({
      "GET /api/income-tax/proceedings": route,
    });

    expect(
      await screen.findByText(/could not load e-Proceedings/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText("The e-Proceedings folder could not be read."),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByText("Assessment proceeding")).toBeInTheDocument();
    expect(
      callsTo("GET", "/api/income-tax/proceedings").length,
    ).toBeGreaterThanOrEqual(2);
  });
});
