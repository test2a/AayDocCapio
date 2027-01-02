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

async function openSection(
  user: ReturnType<typeof userEvent.setup>,
  label: string,
) {
  const button = await screen.findByRole("button", { name: label });
  await user.click(button);
}

describe("MCP server settings", () => {
  it("shows status, badges and client configuration snippet", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "MCP server");
    expect(
      await screen.findByText("MCP server (local AI tools)"),
    ).toBeInTheDocument();
    expect(screen.getByText("Stopped")).toBeInTheDocument();
    expect(screen.getByText("Port 8766")).toBeInTheDocument();
    expect(screen.getByText("0 connected clients")).toBeInTheDocument();
    expect(screen.getByText("Read-only")).toBeInTheDocument();
    expect(screen.getByText("PII sanitized")).toBeInTheDocument();
    expect(screen.getByText("Credentials blocked")).toBeInTheDocument();
    expect(
      screen.getByText("Loopback only (127.0.0.1)"),
    ).toBeInTheDocument();

    const pre = document.querySelector("pre");
    expect(pre?.textContent).toContain("<your MCP access token>");
    expect(pre?.textContent).toContain("/mcp");
    expect(screen.getByText(/Documentation\/MCP_SERVER\.md/)).toBeInTheDocument();
  });

  it("saves enabled, port and write settings via PUT /api/settings/mcp", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "MCP server");
    await user.click(await screen.findByLabelText(/Enable MCP server/i));
    const portInput = screen.getByLabelText(/^Port$/i);
    await user.clear(portInput);
    await user.type(portInput, "8790");
    await user.click(screen.getByLabelText(/Allow write actions/i));
    expect(
      screen.getByText(/AI clients will be able to request local tools/i),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /save mcp server settings/i }),
    );

    expect(
      await screen.findByText(
        "MCP server settings saved and applied: running on port 8790.",
      ),
    ).toBeInTheDocument();
    expect(callsTo("PUT", "/api/settings/mcp")).toHaveLength(1);
    expect(callsTo("PUT", "/api/settings/mcp")[0].body).toEqual({
      enabled: true,
      port: 8790,
      write_enabled: true,
      full_data_enabled: false,
      allow_credentials: false,
    });
    expect(await screen.findByText("Running")).toBeInTheDocument();
    expect(screen.getAllByText("Write actions allowed").length).toBeGreaterThan(0);
  });

  it("lets the user opt in to trusted-agent full data access", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "MCP server");
    await user.click(await screen.findByLabelText(/Enable MCP server/i));
    await user.click(
      screen.getByLabelText(/Trusted agent full data access/i),
    );
    expect(
      screen.getByText(/Tool results are returned without PII sanitization/i),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /save mcp server settings/i }),
    );

    expect(
      await screen.findByText(
        "MCP server settings saved and applied: running on port 8766.",
      ),
    ).toBeInTheDocument();
    expect(callsTo("PUT", "/api/settings/mcp")[0].body).toEqual({
      enabled: true,
      port: 8766,
      write_enabled: false,
      full_data_enabled: true,
      allow_credentials: false,
    });
    expect(
      (await screen.findAllByText("Raw data (full access)")).length,
    ).toBeGreaterThan(0);
  });

  it("lets the user opt in to MCP credential tools with a clear warning", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "MCP server");
    await user.click(await screen.findByLabelText(/Enable MCP server/i));
    await user.click(screen.getByLabelText(/Allow credential tools/i));
    expect(
      screen.getByText(
        /Tools can return saved portal passwords and update client credentials/i,
      ),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /save mcp server settings/i }),
    );

    expect(
      await screen.findByText(
        "MCP server settings saved and applied: running on port 8766.",
      ),
    ).toBeInTheDocument();
    expect(callsTo("PUT", "/api/settings/mcp")[0].body).toEqual({
      enabled: true,
      port: 8766,
      write_enabled: false,
      full_data_enabled: false,
      allow_credentials: true,
    });
    expect(
      (await screen.findAllByText("Credential tools enabled")).length,
    ).toBeGreaterThan(0);
  });

  it("regenerates the access token via POST /api/settings/mcp/rotate-token", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "MCP server");
    await user.click(
      await screen.findByRole("button", { name: /regenerate token/i }),
    );

    expect(
      await screen.findByText(/A new MCP access token was generated/i),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("POST", "/api/settings/mcp/rotate-token")).toHaveLength(1);
    });
  });
});
