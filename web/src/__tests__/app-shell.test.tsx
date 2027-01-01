import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "@/App";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
} from "@/test/mockApi";
import { useUiStore } from "@/store/ui-store";

beforeEach(() => {
  useUiStore.setState({ sidebarCollapsed: false, mobileNavOpen: false });
  window.localStorage.clear();
});

describe("app shell", () => {
  it("renders navigation items from /api/nav", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(
      await screen.findAllByRole("link", { name: /dashboard/i }, { timeout: 5000 }),
    ).not.toHaveLength(0);
    expect(screen.getAllByRole("link", { name: /settings/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /clients/i }).length).toBeGreaterThan(0);
  });

  it("does not put Downloads or Documents in the sidebar", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    await screen.findAllByRole("link", { name: /income tax/i });
    expect(screen.queryByRole("link", { name: /^downloads$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^documents$/i })).not.toBeInTheDocument();
  });

  it("opens the clients page from the nav", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    const clientsLink = (await screen.findAllByRole("link", { name: /clients/i }))[0];
    await user.click(clientsLink);

    expect(
      await screen.findByRole("heading", { name: /^clients$/i }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Sample Client")).toBeInTheDocument();
  });

  it("shows a placeholder page for other nav items", async () => {
    const user = userEvent.setup();
    mockFetch(
      defaultAuthenticatedRoutes({
        nav: {
          body: {
            items: [
              { id: "dashboard", label: "Dashboard", path: "/", icon: "layout-dashboard", available: true },
              { id: "reports", label: "Reports", path: "/reports", icon: "file-text", available: false },
              { id: "settings", label: "Settings", path: "/settings", icon: "settings", available: true },
            ],
          },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />);
    render(element);

    const reportsLink = (await screen.findAllByRole("link", { name: /reports/i }))[0];
    await user.click(reportsLink);

    expect(await screen.findByText(/not available in the web app yet/i)).toBeInTheDocument();
  });

  it("theme toggle persists the theme via /api/preferences", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    await screen.findByText(/welcome, alex morgan/i);
    await user.click(screen.getByRole("button", { name: /dark theme/i }));

    await waitFor(() => {
      const puts = callsTo("PUT", "/api/preferences");
      expect(puts.length).toBeGreaterThan(0);
      expect(puts[puts.length - 1]).toMatchObject({
        body: { theme: "dark" },
      });
    });
    expect(callsTo("PUT", "/api/preferences")[0].headers["X-Requested-With"]).toBe(
      "AayDocCapioWeb",
    );
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});
