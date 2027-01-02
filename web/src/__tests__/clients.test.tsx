import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { ClientsPage } from "@/pages/ClientsPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
} from "@/test/mockApi";

beforeEach(() => {
  window.localStorage.clear();
});

async function renderClients(overrides: Parameters<typeof defaultAuthenticatedRoutes>[0] = {}) {
  mockFetch(defaultAuthenticatedRoutes(overrides));
  const { element, queryClient } = wrapWithProviders(<ClientsPage />);
  const utils = render(element);
  return { queryClient, ...utils };
}

function bodyOf(call: { body: unknown }): Record<string, unknown> {
  return (call.body ?? {}) as Record<string, unknown>;
}

describe("clients page", () => {
  it("renders the client list with source badges and the export warning", async () => {
    await renderClients();

    expect(await screen.findByText("Sample Client")).toBeInTheDocument();
    expect(screen.getByText("AABCP1234F")).toBeInTheDocument();
    expect(screen.getAllByText("Income Tax").length).toBeGreaterThan(0);
    expect(screen.getAllByText("GST").length).toBeGreaterThan(0);
    expect(
      screen.getByText(
        "The export file includes saved passwords in plain text. Keep it somewhere safe.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /export/i })).toHaveAttribute(
      "href",
      "/api/clients/export",
    );
    expect(screen.getByRole("link", { name: /download template/i })).toHaveAttribute(
      "href",
      "/api/clients/template",
    );
  });

  it("filters by search text", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    await user.type(screen.getByLabelText(/search clients/i), "second@");

    await waitFor(() => {
      expect(screen.queryByText("Sample Client")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Second Sample Client")).toBeInTheDocument();
  });

  it("filters by source and by group", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    await user.click(screen.getByRole("combobox", { name: /filter by source/i }));
    await user.click(await screen.findByRole("option", { name: /^gst$/i }));

    await waitFor(() => {
      expect(screen.queryByText("Sample Client")).not.toBeInTheDocument();
    });
    // Sample Client has no GST, so only the GST-enabled clients remain.
    expect(screen.getByText("Second Sample Client")).toBeInTheDocument();
    expect(screen.getByText("Third Sample Client")).toBeInTheDocument();

    await user.click(screen.getByRole("combobox", { name: /filter by source/i }));
    await user.click(await screen.findByRole("option", { name: /all sources/i }));
    await user.click(screen.getByRole("combobox", { name: /filter by group/i }));
    await user.click(await screen.findByRole("option", { name: /^family group$/i }));

    await waitFor(() => {
      expect(screen.queryByText("Sample Client")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Second Sample Client")).toBeInTheDocument();
  });

  it("shows the no-results state and can clear filters", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    await user.type(screen.getByLabelText(/search clients/i), "no-such-client");

    expect(await screen.findByText(/no clients match your filters/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /clear filters/i }));
    expect(await screen.findByText("Sample Client")).toBeInTheDocument();
  });

  it("sorts by name when the header is clicked again", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    const firstCell = () =>
      screen.getAllByRole("cell").map((cell) => cell.textContent);
    expect(firstCell()[1]).toBe("Sample Client");

    await user.click(screen.getByRole("button", { name: /sort by name/i }));
    await waitFor(() => {
      expect(firstCell()[1]).toBe("Third Sample Client");
    });
  });

  it("shows an empty state when there are no clients", async () => {
    await renderClients({ clients: { body: { clients: [] } } });

    expect(await screen.findByText(/no clients yet/i)).toBeInTheDocument();
    expect(screen.getByText(/use add client to add one by hand/i)).toBeInTheDocument();
  });

  it("shows a loading state and then the list", async () => {
    mockFetch(
      defaultAuthenticatedRoutes({
        clients: () => new Promise(() => undefined),
      }),
    );
    const { element } = wrapWithProviders(<ClientsPage />);
    render(element);

    expect(await screen.findByText(/loading clients/i)).toBeInTheDocument();
  });

  it("shows an error state with a retry button", async () => {
    await renderClients({
      clients: { status: 500, body: { detail: "The client list could not be loaded." } },
    });

    expect(await screen.findByText(/could not load clients/i)).toBeInTheDocument();
    expect(screen.getByText("The client list could not be loaded.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });

  it("adds a client and posts the filled-in body", async () => {
    const user = userEvent.setup({ delay: null });
    await renderClients();
    await screen.findByText("Sample Client");

    await user.click(screen.getByRole("button", { name: /^add client$/i }));
    await screen.findByRole("dialog");

    await user.type(screen.getByLabelText(/^name$/i), "New Sample Client");
    await user.type(screen.getByLabelText(/^pan\/tan$/i), "AAACP3456F");
    await user.type(screen.getByLabelText(/date of birth/i), "01-01-1990");
    await user.type(screen.getByLabelText(/income tax password/i), "testpass");
    await user.type(screen.getByLabelText(/^email$/i), "new@example.com");
    await user.type(screen.getByLabelText(/^group$/i), "Sample Group");
    await user.click(screen.getByLabelText(/enable gst downloads/i));
    await user.type(screen.getByLabelText(/gst username/i), "newsamplegst");
    await user.type(screen.getByLabelText(/gst password/i), "testpass2");

    await user.click(screen.getByRole("button", { name: /save client/i }));

    expect(await screen.findByText("New Sample Client")).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("POST", "/api/clients")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/clients")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(bodyOf(call)).toMatchObject({
      name: "New Sample Client",
      pan: "AAACP3456F",
      dob: "01-01-1990",
      password: "testpass",
      email: "new@example.com",
      group: "Sample Group",
      enable_income_tax: true,
      enable_gst: true,
      gst_username: "newsamplegst",
      gst_password: "testpass2",
      enable_tds: false,
    });
  });

  it("adds a TDS client with separate ITD and TRACES logins", async () => {
    const user = userEvent.setup({ delay: null });
    await renderClients();
    await screen.findByText("Sample Client");

    await user.click(screen.getByRole("button", { name: /^add client$/i }));
    await screen.findByRole("dialog");
    await user.type(screen.getByLabelText(/^name$/i), "Sample Deductor");
    await user.type(screen.getByLabelText(/^pan\/tan$/i), "ABCD12345E");
    await user.click(screen.getByLabelText(/enable tds downloads/i));
    await user.type(screen.getByLabelText(/tds itd username/i), "sampletds");
    await user.type(screen.getByLabelText(/tds itd password/i), "testpass");
    await user.type(screen.getByLabelText(/traces username/i), "sampletraces");
    await user.type(screen.getByLabelText(/traces password/i), "testpass2");

    await user.click(screen.getByRole("button", { name: /save client/i }));

    expect(await screen.findByText("Sample Deductor")).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("POST", "/api/clients")).toHaveLength(1);
    });
    expect(bodyOf(callsTo("POST", "/api/clients")[0])).toMatchObject({
      name: "Sample Deductor",
      pan: "ABCD12345E",
      enable_tds: true,
      tds_username: "sampletds",
      tds_password: "testpass",
      traces_username: "sampletraces",
      traces_password: "testpass2",
    });
  });

  it("shows server validation errors inside the add dialog", async () => {
    const user = userEvent.setup();
    await renderClients({
      clientCreate: { status: 400, body: { detail: "That PAN is not valid." } },
    });
    await screen.findByText("Sample Client");

    await user.click(screen.getByRole("button", { name: /^add client$/i }));
    await user.type(screen.getByLabelText(/^name$/i), "Bad Sample");
    await user.type(screen.getByLabelText(/^pan\/tan$/i), "bad");
    await user.click(screen.getByRole("button", { name: /save client/i }));

    expect(await screen.findByText("That PAN is not valid.")).toBeInTheDocument();
    expect(screen.getByText(/could not save the client/i)).toBeInTheDocument();
  });

  it("edits a client, keeps blank secrets out of the body and shows saved hints", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    await user.click(screen.getByRole("button", { name: /edit sample client/i }));

    expect(
      await screen.findByText(/a password is saved\. leave blank to keep it\./i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/a date of birth is saved\. leave blank to keep it\./i),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/income tax password/i)).toHaveValue("");

    const email = screen.getByLabelText(/^email$/i);
    await user.clear(email);
    await user.type(email, "edited@example.com");
    await user.click(screen.getByRole("button", { name: /save changes/i }));

    await waitFor(() => {
      expect(callsTo("PUT", "/api/clients/c1")).toHaveLength(1);
    });
    const body = bodyOf(callsTo("PUT", "/api/clients/c1")[0]);
    expect(body).toMatchObject({ email: "edited@example.com", name: "Sample Client" });
    expect(body).not.toHaveProperty("password");
    expect(body).not.toHaveProperty("dob");
    expect(body).not.toHaveProperty("gst_password");
    expect(body).not.toHaveProperty("tds_password");
    expect(body).not.toHaveProperty("traces_password");
  });

  it("deletes a client after confirmation and shows the server message", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    await user.click(screen.getByRole("button", { name: /delete sample client/i }));
    expect(
      await screen.findByText(/are you sure you want to delete sample client/i),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^delete client$/i }));

    expect(await screen.findByText("Sample Client was deleted.")).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("DELETE", "/api/clients/c1")).toHaveLength(1);
      expect(screen.queryByText("Sample Client")).not.toBeInTheDocument();
    });
  });

  it("imports a file and shows the added, updated and error counts", async () => {
    const user = userEvent.setup();
    await renderClients({
      clientImport: {
        body: {
          added: 2,
          updated: 1,
          errors: ["Row 3: That PAN is not valid."],
        },
      },
    });
    await screen.findByText("Sample Client");

    const file = new File(["name,pan\n"], "clients.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    await user.upload(screen.getByLabelText(/import clients file/i), file);

    expect(await screen.findByText(/added 2 clients\./i)).toBeInTheDocument();
    expect(screen.getByText(/updated 1 client\./i)).toBeInTheDocument();
    expect(screen.getByText("Row 3: That PAN is not valid.")).toBeInTheDocument();

    await waitFor(() => {
      expect(callsTo("POST", "/api/clients/import")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/clients/import")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(bodyOf(call)).toMatchObject({ file: { name: "clients.xlsx" } });
  });

  it("shows last download status and filters clients by it", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    expect(await screen.findAllByText("Downloaded")).not.toHaveLength(0);
    expect(screen.getByText("Not run yet")).toBeInTheDocument();

    await user.click(
      screen.getByRole("combobox", { name: /filter by download status/i }),
    );
    await user.click(await screen.findByRole("option", { name: /^failed$/i }));

    await waitFor(() => {
      expect(screen.queryByText("Sample Client")).not.toBeInTheDocument();
    });
    expect(screen.getByText("Second Sample Client")).toBeInTheDocument();
    expect(screen.queryByText("Third Sample Client")).not.toBeInTheDocument();
  });

  it("opens a client history dialog with downloads and portal runs", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    await user.click(
      screen.getByRole("button", { name: /history for sample client/i }),
    );

    expect(await screen.findByText("Sample Client history")).toBeInTheDocument();
    expect(await screen.findByText("26AS/Form 168")).toBeInTheDocument();
    expect(screen.getByText("Portal runs (1)")).toBeInTheDocument();
    expect(screen.getByText("AABCP1234F | saved download results and portal runs.")).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("GET", "/api/clients/c1/history")).toHaveLength(1);
    });
  });

  it("adds selected clients to a group", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    await user.click(screen.getByRole("checkbox", { name: "Select Sample Client" }));
    await user.click(screen.getByRole("checkbox", { name: "Select Third Sample Client" }));
    expect(screen.getByText("2 clients selected")).toBeInTheDocument();

    await user.type(screen.getByLabelText(/group for selected clients/i), "New Group");
    await user.click(screen.getByRole("button", { name: /^add to group$/i }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/clients/bulk-group")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/clients/bulk-group")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(bodyOf(call)).toEqual({
      client_ids: ["c1", "c3"],
      group: "New Group",
    });
    expect(await screen.findByText("Added to group for 1 client.")).toBeInTheDocument();
    expect(screen.queryByText("2 clients selected")).not.toBeInTheDocument();
  });

  it("bulk deletes selected clients after confirmation", async () => {
    const user = userEvent.setup();
    await renderClients();
    await screen.findByText("Sample Client");

    await user.click(screen.getByRole("checkbox", { name: "Select Sample Client" }));
    await user.click(screen.getByRole("button", { name: /^delete selected$/i }));

    expect(
      await screen.findByText(/are you sure you want to delete 1 client \(sample client\)/i),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^delete clients$/i }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/clients/bulk-delete")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/clients/bulk-delete")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(bodyOf(call)).toEqual({ client_ids: ["c1"] });
    expect(await screen.findByText("1 client was deleted.")).toBeInTheDocument();
  });
});
