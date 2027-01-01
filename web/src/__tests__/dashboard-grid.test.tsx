import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { DashboardPage } from "@/pages/DashboardPage";
import { PluginPage } from "@/pages/PluginPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
} from "@/test/mockApi";

beforeEach(() => {
  window.localStorage.clear();
});

function lastDashboardPut() {
  const puts = callsTo("PUT", "/api/preferences");
  const last = puts[puts.length - 1];
  const body = last?.body as { dashboard?: { widgets?: Array<Record<string, unknown>> } };
  return body?.dashboard?.widgets ?? [];
}

describe("dashboard layout", () => {
  it("can resize, reorder and remove widgets and saves the layout", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<DashboardPage profileName="Alex Morgan" />);
    render(element);

    await screen.findByText("Clients (sample)");
    await user.click(screen.getByRole("button", { name: /edit dashboard/i }));

    // Resize wider (default width 3 -> max 3 so use narrower first).
    await user.click(screen.getByRole("button", { name: /make clients \(sample\) narrower/i }));
    await waitFor(() => {
      const widgets = lastDashboardPut();
      expect(widgets.find((w) => w.id === "client-count")?.w).toBe(2);
    });

    // Make taller.
    await user.click(screen.getByRole("button", { name: /make sample widget taller/i }));
    await waitFor(() => {
      const widgets = lastDashboardPut();
      expect(widgets.find((w) => w.id === "sample-notice")?.h).toBe(3);
    });

    // Move sample widget up.
    await user.click(screen.getByRole("button", { name: /move sample widget up/i }));
    await waitFor(() => {
      const widgets = lastDashboardPut();
      const sample = widgets.find((w) => w.id === "sample-notice");
      const client = widgets.find((w) => w.id === "client-count");
      expect(Number(sample?.order)).toBeLessThan(Number(client?.order));
    });

    // Remove it.
    await user.click(screen.getByRole("button", { name: /remove sample widget/i }));
    await waitFor(() => {
      const widgets = lastDashboardPut();
      expect(widgets.find((w) => w.id === "sample-notice")?.hidden).toBe(true);
    });
    expect(screen.queryByTestId("widget-sample-notice")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /add sample widget/i })).toBeInTheDocument();

    // Add it back.
    await user.click(screen.getByRole("button", { name: /add sample widget/i }));
    expect(await screen.findByTestId("widget-sample-notice")).toBeInTheDocument();

    // Reset layout restores defaults.
    await user.click(screen.getByRole("button", { name: /reset layout/i }));
    await waitFor(() => {
      const widgets = lastDashboardPut();
      expect(widgets.find((w) => w.id === "client-count")?.w).toBe(3);
      expect(widgets.find((w) => w.id === "sample-notice")?.hidden).toBe(false);
    });
  });

  it("restores a saved layout from preferences on reload", async () => {
    const user = userEvent.setup();
    mockFetch(
      defaultAuthenticatedRoutes({
        preferences: {
          body: {
            profile: { id: "p1", name: "Alex Morgan" },
            theme: "system",
            default_page: "/",
            dashboard: {
              widgets: [
                { id: "client-count", w: 3, h: 4, order: 1, hidden: false },
                { id: "sample-notice", w: 2, h: 1, order: 0, hidden: true },
              ],
            },
          },
        },
      }),
    );
    const { element } = wrapWithProviders(<DashboardPage profileName="Alex Morgan" />);
    render(element);

    expect(await screen.findByText("Clients (sample)")).toBeInTheDocument();
    expect(screen.queryByTestId("widget-sample-notice")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /edit dashboard/i }));
    expect(screen.getByRole("button", { name: /add sample widget/i })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /add sample widget/i }));
    expect(await screen.findByTestId("widget-sample-notice")).toBeInTheDocument();
    await waitFor(() => {
      const widgets = lastDashboardPut();
      expect(widgets.find((w) => w.id === "sample-notice")?.hidden).toBe(false);
    });
  });

  it("renders a plugin widget from its data endpoint without a core component", async () => {
    const routes = defaultAuthenticatedRoutes({
      registry: {
        body: {
          version: 1,
          plugins: [{ id: "sample_notice", name: "Sample Notice", description: "" }],
          widgets: [
            {
              id: "sample-plugin-notice",
              title: "Sample plugin notice",
              description: "Added by a plugin",
              kind: "markdown",
              dataEndpoint: "/api/plugins/sample_notice/notice",
              defaultSize: { w: 3, h: 2 },
              minSize: { w: 2, h: 1 },
              order: 1,
              plugin: "sample_notice",
            },
          ],
        },
      },
    });
    routes["GET /api/plugins/sample_notice/notice"] = {
      body: {
        title: "Sample notice",
        markdown: "This card came from a plugin endpoint.",
        items: ["First item"],
      },
    };
    mockFetch(routes);
    const { element } = wrapWithProviders(<DashboardPage profileName="Alex Morgan" />);
    render(element);

    expect(await screen.findByText("Sample plugin notice")).toBeInTheDocument();
    expect(
      await screen.findByText("This card came from a plugin endpoint."),
    ).toBeInTheDocument();
    expect(screen.getByText("First item")).toBeInTheDocument();
  });

  it("renders a plugin navigation page from its data endpoint", async () => {
    const routes = defaultAuthenticatedRoutes();
    routes["GET /api/plugins/sample_notice/notice"] = {
      body: {
        title: "Sample notice",
        markdown: "This page came from a plugin endpoint.",
        items: ["Plugin item"],
      },
    };
    mockFetch(routes);
    const { element } = wrapWithProviders(
      <PluginPage
        item={{
          id: "sample-notice",
          label: "Sample Notice",
          path: "/sample-notice",
          icon: "file-text",
          available: true,
          dataEndpoint: "/api/plugins/sample_notice/notice",
          plugin: "sample_notice",
        }}
      />,
    );
    render(element);

    expect(await screen.findByRole("heading", { name: /sample notice/i })).toBeInTheDocument();
    expect(
      await screen.findByText("This page came from a plugin endpoint."),
    ).toBeInTheDocument();
    expect(screen.getByText("Plugin item")).toBeInTheDocument();
    expect(screen.getByText(/added by the sample_notice plugin/i)).toBeInTheDocument();
  });
});
