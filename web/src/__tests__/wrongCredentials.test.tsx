import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
} from "@/test/mockApi";
import type { WrongCredentialItem } from "@/types";

type Listener = (event: { data?: string; type?: string }) => void;

class MockEventSource {
  static instances: MockEventSource[] = [];

  readonly url: string;
  readonly withCredentials: boolean;
  readyState = 0;
  closed = false;
  onopen: Listener | null = null;
  onerror: Listener | null = null;
  onmessage: Listener | null = null;
  private listeners = new Map<string, Set<Listener>>();

  constructor(url: string, init?: { withCredentials?: boolean }) {
    this.url = url;
    this.withCredentials = Boolean(init?.withCredentials);
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: Listener) {
    const existing = this.listeners.get(type) ?? new Set<Listener>();
    existing.add(listener);
    this.listeners.set(type, existing);
  }

  removeEventListener(type: string, listener: Listener) {
    this.listeners.get(type)?.delete(listener);
  }

  close() {
    this.closed = true;
    this.readyState = 2;
  }

  private fire(type: string, event: { data?: string; type?: string }) {
    const payload = { ...event, type };
    this.listeners.get(type)?.forEach((listener) => listener(payload));
    const property =
      type === "message" ? this.onmessage : type === "open" ? this.onopen : this.onerror;
    property?.(payload);
  }

  emitOpen() {
    this.readyState = 1;
    this.fire("open", {});
  }

  emitData(data: unknown) {
    this.readyState = 1;
    this.fire("message", {
      data: typeof data === "string" ? data : JSON.stringify(data),
    });
  }
}

const wrongItems: WrongCredentialItem[] = [
  {
    client_id: "c1",
    name: "Sample Client",
    pan: "AABCP1234F",
    gst_username: "",
    tds_username: "",
    client_key: "AABCP1234F",
    portal: "income_tax",
    portal_label: "Income Tax",
    username: "AABCP1234F",
    flagged_at: "2027-01-01T10:00:00",
    last_attempt: "2027-01-02T09:00:00",
    reason: "The portal rejected the saved password.",
    legacy: false,
  },
  {
    client_id: "c2",
    name: "Second Sample Client",
    pan: "AAACT5678G",
    gst_username: "samplegst",
    tds_username: "",
    client_key: "GST:SAMPLEGST",
    portal: "gst",
    portal_label: "GST",
    username: "samplegst",
    flagged_at: "2027-01-01T11:00:00",
    last_attempt: "2027-01-02T10:00:00",
    reason: "Password changed on the portal.",
    legacy: false,
  },
];

beforeEach(() => {
  window.localStorage.clear();
  MockEventSource.instances = [];
  vi.stubGlobal("EventSource", MockEventSource);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("wrong credentials list", () => {
  it("lists rejected logins, links exports and opens the portal password field for edit", async () => {
    const user = userEvent.setup();
    mockFetch(
      defaultAuthenticatedRoutes({
        wrongCredentials: {
          body: { items: wrongItems, count: 2, client_count: 2 },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />, "/clients/wrong-credentials");
    render(element);

    expect(
      await screen.findByRole("heading", { name: "Wrong credentials" }),
    ).toBeInTheDocument();
    const table = await screen.findByRole("table", {
      name: /clients with rejected portal credentials/i,
    });
    expect(within(table).getByText("Sample Client")).toBeInTheDocument();
    expect(within(table).getByText("Second Sample Client")).toBeInTheDocument();
    expect(within(table).getByText("samplegst")).toBeInTheDocument();
    expect(
      within(table).getByText("Password changed on the portal."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /export csv/i }),
    ).toHaveAttribute("href", "/api/credentials/wrong/export?format=csv");
    expect(
      screen.getByRole("link", { name: /export xlsx/i }),
    ).toHaveAttribute("href", "/api/credentials/wrong/export?format=xlsx");

    const status = await screen.findByRole("status", {
      name: /wrong credentials warning/i,
    });
    expect(status).toHaveTextContent("2 wrong credential warnings");
    expect(
      within(status).getByRole("link", { name: /view wrong credentials/i }),
    ).toHaveAttribute("href", "/clients/wrong-credentials");

    await user.click(
      within(table).getByRole("button", {
        name: /edit password for second sample client/i,
      }),
    );
    expect(await screen.findByText("Edit client")).toBeInTheDocument();
    await waitFor(() => {
      expect(document.getElementById("client-gst-password")).toHaveFocus();
    });
  });

  it("clears selected flags with the selected client and portal entries", async () => {
    const user = userEvent.setup();
    mockFetch(
      defaultAuthenticatedRoutes({
        wrongCredentials: {
          body: { items: wrongItems, count: 2, client_count: 2 },
        },
        wrongCredentialsClear: {
          body: { ok: true, cleared: 1, skipped: [] },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />, "/clients/wrong-credentials");
    render(element);

    const table = await screen.findByRole("table");
    await user.click(
      within(table).getByRole("checkbox", {
        name: /select sample client income tax/i,
      }),
    );
    await user.click(screen.getByRole("button", { name: /clear flags/i }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/credentials/wrong/clear")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/credentials/wrong/clear")[0].body).toEqual({
      entries: [
        {
          client_id: "c1",
          client_key: "AABCP1234F",
          portal: "income_tax",
        },
      ],
    });
    expect(await screen.findByText(/cleared 1 warning/i)).toBeInTheDocument();
  });

  it("imports an updated list and shows safe row-level results", async () => {
    const user = userEvent.setup();
    mockFetch(
      defaultAuthenticatedRoutes({
        wrongCredentials: {
          body: { items: wrongItems, count: 2, client_count: 2 },
        },
        wrongCredentialsImport: {
          body: {
            updated: [
              {
                row: 2,
                client: "Sample Client",
                portal: "Income Tax",
                client_id: "c1",
                message: "Password updated.",
              },
            ],
            unmatched: [
              {
                row: 3,
                client: "Missing Client",
                portal: "GST",
                reason: "No client matched this row.",
              },
            ],
            invalid: [
              {
                row: 4,
                client: "Second Sample Client",
                portal: "TDS",
                reason: "New Password must be at least 4 characters.",
              },
            ],
            counts: { updated: 1, unmatched: 1, invalid: 1 },
          },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />, "/clients/wrong-credentials");
    render(element);

    await screen.findByRole("table");
    const input = screen.getByLabelText(/import wrong credentials file/i);
    const file = new File(["Portal,New Password\n"], "wrong-credentials.csv", {
      type: "text/csv",
    });
    await user.upload(input, file);

    await waitFor(() => {
      expect(callsTo("POST", "/api/credentials/wrong/import")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/credentials/wrong/import")[0].body).toEqual({
      file: { name: "wrong-credentials.csv", type: "text/csv", size: file.size },
    });
    expect(
      await screen.findByText("Updated 1, unmatched 1, invalid 1."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Row 2 — Sample Client \(Income Tax\)/)).toBeInTheDocument();
    expect(screen.getByText(/Row 3 — Missing Client \(GST\)/)).toBeInTheDocument();
    expect(
      screen.getByText(
        /Row 4 — Second Sample Client \(TDS\): New Password must be at least 4 characters\./,
      ),
    ).toBeInTheDocument();
  });
});

describe("wrong credentials notifications", () => {
  it("subscribes to the credential stream and opens the focused edit dialog from a failure toast", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/");
    render(element);

    await waitFor(() => {
      expect(
        MockEventSource.instances.some(
          (source) => source.url === "/api/credentials/events",
        ),
      ).toBe(true);
    });
    const source = MockEventSource.instances.find(
      (entry) => entry.url === "/api/credentials/events",
    );
    if (!source) throw new Error("credential stream was not subscribed");
    expect(source.withCredentials).toBe(true);

    act(() => {
      source.emitOpen();
      source.emitData({
        type: "credential_failure",
        client_id: "c1",
        client_key: "AABCP1234F",
        client_name: "Sample Client",
        portal: "gst",
        portal_label: "GST",
        flagged_at: "2027-01-01T10:00:00",
        last_attempt: "2027-01-02T09:00:00",
        reason: "The portal rejected the saved password.",
      });
    });

    expect(await screen.findByText("Sample Client — GST")).toBeInTheDocument();
    expect(
      screen.getByText(/The GST portal rejected the saved credentials/i),
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /update password/i }),
    );
    await waitFor(() => {
      expect(document.getElementById("client-gst-password")).toHaveFocus();
    });
  });

  it("clears a toast when the matching credential is cleared", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/");
    render(element);

    await waitFor(() => {
      expect(
        MockEventSource.instances.some(
          (entry) => entry.url === "/api/credentials/events",
        ),
      ).toBe(true);
    });
    const source = MockEventSource.instances.find(
      (entry) => entry.url === "/api/credentials/events",
    );
    if (!source) throw new Error("credential stream was not subscribed");

    act(() => {
      source.emitOpen();
      source.emitData({
        type: "credential_failure",
        client_id: "c1",
        client_key: "AABCP1234F",
        client_name: "Sample Client",
        portal: "income_tax",
        portal_label: "Income Tax",
      });
    });
    expect(await screen.findByText("Sample Client — Income Tax")).toBeInTheDocument();

    act(() => {
      source.emitData({
        type: "credential_cleared",
        client_id: "c1",
        client_key: "AABCP1234F",
        portal: "income_tax",
      });
    });
    await waitFor(() => {
      expect(
        screen.queryByText("Sample Client — Income Tax"),
      ).not.toBeInTheDocument();
    });
  });
});
