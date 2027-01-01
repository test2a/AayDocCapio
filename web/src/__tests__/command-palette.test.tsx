import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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
  document.documentElement.dataset.theme = "light";
  document.documentElement.classList.remove("dark");
});

describe("command palette", () => {
  it("opens with Ctrl+K and navigates with the keyboard", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });

    const input = await screen.findByRole("combobox", {
      name: /search pages and actions/i,
    });
    expect(input).toHaveFocus();

    await user.type(input, "clients");
    const option = await screen.findByRole("option", { name: /clients/i });
    expect(option).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{Enter}");

    expect(
      await screen.findByRole("heading", { name: /^clients$/i }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: /search pages and actions/i })).not.toBeInTheDocument();
  });

  it("opens from the header button and jumps to the litigation calendar", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /search pages and actions/i }),
    );
    const input = await screen.findByRole("combobox", {
      name: /search pages and actions/i,
    });
    await user.type(input, "deadline calendar");
    await user.click(
      await screen.findByRole("option", { name: /litigation calendar/i }),
    );

    expect(await screen.findByText("Deadline summary")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 1, name: /litigation & drafting/i })).toBeInTheDocument();
  });

  it("finds a client by PAN and filters the Clients page", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /search pages and actions/i }),
    );
    const input = await screen.findByRole("combobox", {
      name: /search pages and actions/i,
    });
    await user.type(input, "AABCP1234F");
    const option = await screen.findByRole("option", { name: /sample client/i });
    expect(option).toHaveTextContent(/AABCP1234F/);
    await user.click(option);

    const searchInput = await screen.findByLabelText(/search clients/i);
    expect(searchInput).toHaveValue("Sample Client");
  });

  it("runs the theme action and closes with Escape", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /search pages and actions/i }),
    );
    const input = await screen.findByRole("combobox", {
      name: /search pages and actions/i,
    });
    await user.type(input, "dark theme");
    await user.click(
      await screen.findByRole("option", { name: /switch to dark theme/i }),
    );

    await waitFor(() => {
      const puts = callsTo("PUT", "/api/preferences");
      expect(puts.length).toBeGreaterThan(0);
      expect(puts[puts.length - 1]).toMatchObject({ body: { theme: "dark" } });
    });
    expect(screen.queryByRole("combobox", { name: /search pages and actions/i })).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /search pages and actions/i }),
    );
    expect(
      await screen.findByRole("combobox", { name: /search pages and actions/i }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(
        screen.queryByRole("combobox", { name: /search pages and actions/i }),
      ).not.toBeInTheDocument();
    });
  });
});
