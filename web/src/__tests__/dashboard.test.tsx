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

  it("renders the dashboard directly with a profile name", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<DashboardPage profileName="Alex Morgan" />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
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
