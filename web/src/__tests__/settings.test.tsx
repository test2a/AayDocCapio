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

describe("settings page", () => {
  it("saves a new display name via /api/profile", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    const input = await screen.findByLabelText(/display name/i);
    await user.clear(input);
    await user.type(input, "Jordan Sample");
    await user.click(screen.getByRole("button", { name: /save display name/i }));

    expect(await screen.findByText("Display name saved.")).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("POST", "/api/profile")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/profile")[0].body).toEqual({ name: "Jordan Sample" });
  });

  it("can save Clients and Downloads as the default page", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    const trigger = await screen.findByRole("combobox", { name: /default page/i });
    await user.click(trigger);
    await user.click(await screen.findByRole("option", { name: /^downloads$/i }));

    expect(await screen.findByText("Default page saved.")).toBeInTheDocument();
    await waitFor(() => {
      const puts = callsTo("PUT", "/api/preferences");
      expect(puts.some((call) => (call.body as { default_page?: string })?.default_page === "/downloads")).toBe(true);
    });
  });

  it("shows the about section with version and auth mode", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    expect(await screen.findByText(/about this server/i)).toBeInTheDocument();
    expect(await screen.findByText(/1\.2\.3/)).toBeInTheDocument();
    expect(
      screen.getByText(/managed in the desktop app under settings/i),
    ).toBeInTheDocument();
  });
});
