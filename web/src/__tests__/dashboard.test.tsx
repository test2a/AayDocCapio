import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "@/App";
import { DashboardPage } from "@/pages/DashboardPage";
import {
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
} from "@/test/mockApi";
import { useUiStore } from "@/store/ui-store";

beforeEach(() => {
  useUiStore.setState({ sidebarCollapsed: false, mobileNavOpen: false });
  window.localStorage.clear();
});

describe("dashboard", () => {
  it("renders overview data, server card and sample widgets", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();

    // KPI cards (7 also appears in the sample widgets below)
    expect((await screen.findAllByText("7")).length).toBeGreaterThan(0);
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();

    // Server card
    expect(screen.getByText("Running")).toBeInTheDocument();
    expect(screen.getAllByText(/1\.2\.3/).length).toBeGreaterThan(0);
    expect(screen.getByText("http://192.168.1.20:8765/")).toBeInTheDocument();
    expect(screen.getByText(/reachable on your local network/i)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /copy http:\/\/192\.168\.1\.20:8765\//i }),
    ).toBeInTheDocument();

    // Registry widgets
    expect(screen.getByText("Clients (sample)")).toBeInTheDocument();
    expect(screen.getByText("Sample Widget")).toBeInTheDocument();
  });

  it("shows recent jobs from the overview", async () => {
    mockFetch(
      defaultAuthenticatedRoutes({
        overview: {
          body: {
            client_count: 3,
            active_jobs: 1,
            queued_jobs: 0,
            recent_jobs: [
              {
                id: "job-9",
                kind: "download",
                status: "completed",
                created_at: "2026-01-01T09:00:00",
                started_at: "2026-01-01T09:00:01",
                finished_at: "2026-01-01T09:05:00",
                queue_position: null,
                client_count: 2,
                year_labels: ["2025-26"],
                doc_types: [{ id: "computation", label: "Computation" }],
                progress: { done: 2, total: 2, percent: 100 },
                message: "Finished.",
                error: "",
                rows: [],
                output_dir: "C:\\Sample\\Downloads",
                can_stop: false,
              },
            ],
            app_version: "1.2.3",
            auth_mode: "open",
            lan_urls: [],
            local_urls: ["http://127.0.0.1:8765/"],
          },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText(/recent activity/i)).toBeInTheDocument();
    expect(await screen.findByText("2026-01-01T09:00:00")).toBeInTheDocument();
    expect(screen.getByText(/2 of 2 done \(100%\)/)).toBeInTheDocument();
  });

  it("links every KPI card to the matching workspace or filtered view", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    await screen.findByText(/welcome, alex morgan/i);

    expect(
      screen.getByRole("link", { name: /clients.*saved in the client vault/i }),
    ).toHaveAttribute("href", "/clients");
    expect(
      screen.getByRole("link", { name: /active jobs.*open activity log/i }),
    ).toHaveAttribute("href", "/activity");
    expect(
      screen.getByRole("link", { name: /queued jobs.*waiting for their turn/i }),
    ).toHaveAttribute("href", "/activity");
    expect(
      screen.getByRole("link", { name: /open cases/i }),
    ).toHaveAttribute("href", "/litigation?kpi=open");
    expect(
      screen.getByRole("link", { name: /due in 7 days/i }),
    ).toHaveAttribute("href", "/litigation?kpi=due7");
    expect(
      screen.getByRole("link", { name: /overdue cases/i }),
    ).toHaveAttribute("href", "/litigation?kpi=overdue");
    expect(
      screen.getByRole("link", { name: /linked matters/i }),
    ).toHaveAttribute("href", "/litigation?kpi=matters");
    expect(
      screen.getByRole("link", { name: /fee outstanding/i }),
    ).toHaveAttribute("href", "/litigation?kpi=fee_outstanding");
    expect(
      screen.getByRole("link", { name: /start a download/i }),
    ).toHaveAttribute("href", "/income-tax?tab=downloads");
  });

  it("renders the dashboard directly with a profile name", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<DashboardPage profileName="Alex Morgan" />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
  });

  it("shows the next seven days of litigation deadlines", async () => {
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    const iso = `${tomorrow.getFullYear()}-${String(tomorrow.getMonth() + 1).padStart(2, "0")}-${String(tomorrow.getDate()).padStart(2, "0")}`;
    mockFetch(
      defaultAuthenticatedRoutes({
        litigation: {
          body: {
            matters: [],
            fees: [],
            fee_totals: {},
            all_fee_totals: {},
            hearings: {},
            history: {},
            itat_cases: [],
            gstat_cases: [],
            cestat_cases: [],
            case_matter_map: {},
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
                matter_id: "",
                closed: false,
                replied: false,
                ignored: false,
                issued: "01-Jan-2027",
                due: iso,
                issued_date: "2027-01-01",
                due_date: iso,
                limitation: "",
                limitation_date: "",
                has_limitation: false,
                is_open: true,
              },
            ],
            events: [
              {
                eid: "it:case-1|reply_due|doc-1",
                case_uid: "it:case-1",
                module: "it",
                module_label: "Income Tax",
                kind: "reply_due",
                kind_label: "Reply due",
                title: "Reply to Sample Notice",
                date: iso,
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
              due7: 1,
              hearing: 0,
              closed: 0,
              matters: 0,
              linked_cases: 0,
              ignored: 0,
              under_appeal: 0,
              fee_outstanding: 0,
              module_counts: { it: 1 },
            },
            breakdown: {
              module_counts: { it: 1 },
              under_appeal: 0,
              matters: 0,
              ignored: 0,
              linked_cases: 0,
            },
            module_labels: { it: "Income Tax" },
            event_kind_labels: { reply_due: "Reply due" },
          },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText("Upcoming deadlines")).toBeInTheDocument();
    expect(await screen.findByText("Reply to Sample Notice")).toBeInTheDocument();
    expect(screen.getByText("Sample Client - Income Tax")).toBeInTheDocument();
    expect(screen.getAllByText("Reply due").length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: /drafting workspace/i })).toHaveAttribute(
      "href",
      "/litigation/drafting",
    );
  });

  it("does not show the LAN warning when there are no LAN urls", async () => {
    mockFetch(
      defaultAuthenticatedRoutes({
        overview: {
          body: {
            client_count: 1,
            active_jobs: 0,
            queued_jobs: 0,
            recent_jobs: [],
            app_version: "1.2.3",
            auth_mode: "open",
            lan_urls: [],
            local_urls: ["http://127.0.0.1:8765/"],
          },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
    expect(screen.queryByText(/reachable on your local network/i)).not.toBeInTheDocument();
  });
});
