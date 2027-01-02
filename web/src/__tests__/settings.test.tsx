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
    expect(callsTo("POST", "/api/profile")[0].body).toEqual({
      name: "Jordan Sample",
    });
  });

  it("can save Clients and Downloads as the default page", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    const trigger = await screen.findByRole("combobox", {
      name: /default page/i,
    });
    await user.click(trigger);
    await user.click(await screen.findByRole("option", { name: /^downloads$/i }));

    expect(await screen.findByText("Default page saved.")).toBeInTheDocument();
    await waitFor(() => {
      const puts = callsTo("PUT", "/api/preferences");
      expect(
        puts.some(
          (call) =>
            (call.body as { default_page?: string })?.default_page ===
            "/downloads",
        ),
      ).toBe(true);
    });
  });

  it("shows server details and loaded plugins in Web & plugins", async () => {
    const user = userEvent.setup();
    mockFetch(
      defaultAuthenticatedRoutes({
        registry: {
          body: {
            version: 1,
            widgets: [],
            plugins: [
              {
                id: "sample_notice",
                name: "Sample Notice",
                description: "Example plugin",
              },
            ],
          },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Web & plugins");
    expect(
      await screen.findByText("Server and remote access"),
    ).toBeInTheDocument();
    expect(await screen.findByText("Sample Notice")).toBeInTheDocument();
    expect(
      screen.getByText(/http:\/\/127\.0\.0\.1:8765\//),
    ).toBeInTheDocument();
    expect(screen.getByText(/No plugins are enabled\./)).toBeInTheDocument();
  });

  it("shows the about section with version, auth mode and shortcuts", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "About");
    expect(await screen.findByText(/about this server/i)).toBeInTheDocument();
    expect(screen.getByText(/1\.2\.3/)).toBeInTheDocument();
    expect(screen.getByText("Keyboard shortcuts")).toBeInTheDocument();
    expect(screen.getByText(/Ctrl \/ Cmd \+ K/)).toBeInTheDocument();
    expect(
      screen.getByText(/take effect after Apply and restart server/i),
    ).toBeInTheDocument();
  });

  it("saves general toggles and a new output folder", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "General");
    const headless = await screen.findByLabelText(/Run in background/i);
    await user.click(headless);
    await user.click(
      screen.getByRole("button", { name: /save general settings/i }),
    );
    expect(await screen.findByText("General settings saved.")).toBeInTheDocument();
    expect(callsTo("PUT", "/api/settings/general")[0].body).toEqual({
      headless: false,
      auto_minimise: false,
      show_splash: true,
    });

    await user.type(
      screen.getByLabelText(/change output folder/i),
      "C:\\Sample\\Output",
    );
    await user.click(
      screen.getByRole("button", { name: /save output folder/i }),
    );
    expect(await screen.findByText("Output folder saved.")).toBeInTheDocument();
    expect(callsTo("PUT", "/api/settings/general")[1].body).toEqual({
      output_folder: "C:\\Sample\\Output",
    });
  });

  it("updates years and manages groups", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Years & groups");
    const firstYear = await screen.findByLabelText(/AY 2025-26/i);
    await user.click(firstYear);
    await user.click(screen.getByRole("button", { name: /save years/i }));
    expect(await screen.findByText("Assessment years saved.")).toBeInTheDocument();
    const yearsBody = callsTo("PUT", "/api/settings/assessment-years")[0]
      .body as { entries: Array<{ label: string; enabled: boolean }> };
    expect(
      yearsBody.entries.find((entry) => entry.label.includes("2025-26"))
        ?.enabled,
    ).toBe(false);

    await user.type(screen.getByLabelText(/new group name/i), "New Group");
    await user.click(screen.getByRole("button", { name: /add group/i }));
    expect(await screen.findByText('Group "New Group" added.')).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/groups")[0].body).toEqual({
      name: "New Group",
    });

    await user.click(
      screen.getAllByRole("button", { name: /^rename$/i })[0],
    );
    const renameInput = screen.getByLabelText("Rename Sample Group");
    await user.clear(renameInput);
    await user.type(renameInput, "Renamed Group");
    await user.click(screen.getByRole("button", { name: /^save$/i }));
    expect(
      await screen.findByText('Group renamed to "Renamed Group".'),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/groups/rename")[0].body).toEqual({
      old_name: "Sample Group",
      new_name: "Renamed Group",
    });

    await user.click(
      screen.getAllByRole("button", { name: /^delete$/i })[0],
    );
    await user.click(
      screen.getByRole("button", { name: /confirm delete/i }),
    );
    expect(
      await screen.findByText('Group "Sample Group" deleted.'),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/groups/delete")[0].body).toEqual({
      name: "Sample Group",
    });
  });

  it("saves web interface settings including the sample plugin", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Web & plugins");
    await user.click(await screen.findByLabelText(/Enable sample plugin/i));
    await user.click(
      screen.getByRole("button", { name: /save web interface settings/i }),
    );
    expect(
      await screen.findByText(/Web interface settings saved/i),
    ).toBeInTheDocument();
    expect(callsTo("PUT", "/api/settings/web")[0].body).toEqual({
      enabled: true,
      port: 8765,
      bind_mode: "localhost",
      access_mode: "open",
      plugins: ["sample_notice"],
    });
  });

  it("saves SMTP settings, templates and password changes", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Email");
    await user.type(await screen.findByLabelText(/^SMTP server$/i), "smtp.example.com");
    await user.type(screen.getByLabelText(/username \/ email/i), "firm@example.com");
    await user.type(screen.getByLabelText(/SMTP password/i), "sample-secret");
    await user.click(screen.getByRole("button", { name: /^add$/i }));
    await user.click(
      screen.getByRole("button", { name: /save email settings/i }),
    );
    expect(await screen.findByText("Email settings saved.")).toBeInTheDocument();
    const body = callsTo("PUT", "/api/settings/email")[0].body as {
      smtp_host: string;
      smtp_user: string;
      smtp_port: number;
      smtp_password: string;
      active_template: string;
      templates: Array<{ name: string }>;
    };
    expect(body.smtp_host).toBe("smtp.example.com");
    expect(body.smtp_user).toBe("firm@example.com");
    expect(body.smtp_port).toBe(587);
    expect(body.smtp_password).toBe("sample-secret");
    expect(body.active_template).toBe("Default");
    expect(body.templates.map((item) => item.name)).toEqual([
      "Default",
      "New Template",
    ]);
    expect(screen.queryByDisplayValue("sample-secret")).not.toBeInTheDocument();
  });

  it("saves auto-fetch settings and clears password warnings", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Auto-fetch");
    await user.click(
      await screen.findByLabelText(/Enable scheduled e-Proceedings auto-fetch/i),
    );
    await user.click(
      screen.getByRole("button", { name: /clear password warnings/i }),
    );
    expect(
      await screen.findByText("Password warnings cleared from all clients."),
    ).toBeInTheDocument();
    expect(
      callsTo("POST", "/api/settings/eproc-autofetch/clear-warnings"),
    ).toHaveLength(1);

    await user.click(
      screen.getByRole("button", { name: /save auto-fetch settings/i }),
    );
    expect(
      await screen.findByText("Auto-fetch settings saved."),
    ).toBeInTheDocument();
    const body = callsTo("PUT", "/api/settings/eproc-autofetch")[0].body as {
      enabled: boolean;
      run_time: string;
      active_days: number[];
      scope: string;
      clients_per_day: number;
      fetch_gst: boolean;
    };
    expect(body.enabled).toBe(true);
    expect(body.run_time).toBe("21:00");
    expect(body.active_days).toEqual([0, 1, 2, 3, 4, 5, 6]);
    expect(body.scope).toBe("all");
    expect(body.clients_per_day).toBe(20);
    expect(body.fetch_gst).toBe(true);
  });

  it("saves CalDAV and ntfy calendar settings", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Calendar");
    expect(await screen.findByText("Current calendar status")).toBeInTheDocument();
    await user.type(
      screen.getByLabelText(/Server address/i),
      "https://caldav.example.com",
    );
    await user.type(screen.getByLabelText(/^Username$/i), "firm@example.com");
    await user.type(
      screen.getByLabelText(/App password/i),
      "calendar-secret",
    );
    await user.type(
      screen.getByLabelText(/Calendar URL/i),
      "https://caldav.example.com/cal/",
    );
    await user.click(
      screen.getByRole("button", { name: /save caldav settings/i }),
    );
    expect(await screen.findByText("CalDAV settings saved.")).toBeInTheDocument();
    const caldavBody = callsTo("PUT", "/api/settings/calendar")[0].body as {
      caldav: Record<string, unknown>;
    };
    expect(caldavBody.caldav).toMatchObject({
      calendar_server_url: "https://caldav.example.com",
      calendar_username: "firm@example.com",
      calendar_password: "calendar-secret",
      calendar_url: "https://caldav.example.com/cal/",
      calendar_provider: "custom",
    });
    expect(
      (callsTo("PUT", "/api/settings/calendar")[0].body as Record<string, unknown>)
        .ntfy,
    ).toBeUndefined();

    await user.type(screen.getByLabelText(/^Topic$/i), "sample-topic");
    await user.click(
      screen.getByRole("button", { name: /save ntfy settings/i }),
    );
    expect(await screen.findByText("ntfy settings saved.")).toBeInTheDocument();
    const ntfyBody = callsTo("PUT", "/api/settings/calendar")[1].body as {
      ntfy: Record<string, unknown>;
    };
    expect(ntfyBody.ntfy.ntfy_topic).toBe("sample-topic");
    expect(ntfyBody.ntfy.ntfy_notify_days).toEqual([7, 1]);
    expect(
      screen.getByRole("button", { name: /save google calendar settings/i }),
    ).toBeInTheDocument();
  });

  it("saves AI helper settings and tests the saved connection", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "AI helper");
    expect(
      await screen.findByRole("heading", { name: "AI helper" }),
    ).toBeInTheDocument();
    await user.click(
      screen.getByLabelText(/Enable the AI drafting helper/i),
    );
    await user.type(screen.getByLabelText(/^Model$/i), "sample-model");
    await user.type(screen.getByLabelText(/^API key$/i), "sample-ai-key");
    await user.type(
      screen.getByLabelText(/Standing instructions/i),
      "Keep paragraphs short.",
    );
    await user.click(screen.getByRole("button", { name: /save AI settings/i }));

    expect(await screen.findByText("AI helper settings saved.")).toBeInTheDocument();
    const body = callsTo("PUT", "/api/settings/ai")[0].body as Record<string, unknown>;
    expect(body).toMatchObject({
      enabled: true,
      provider: "openai_compatible",
      base_url: "https://api.openai.com/v1",
      model: "sample-model",
      instructions: "Keep paragraphs short.",
      api_key: "sample-ai-key",
      clear_api_key: false,
    });
    expect(screen.queryByDisplayValue("sample-ai-key")).not.toBeInTheDocument();
    expect(
      screen.getByText(/The saved key is encrypted in the vault/i),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /test connection/i }));
    expect(
      await screen.findByText("AI helper connected successfully."),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/ai/test")).toHaveLength(1);
  });

  it("saves backup folder, schedule and inclusion settings", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Backup");
    expect(await screen.findByText("Backup status")).toBeInTheDocument();
    await user.type(
      screen.getByLabelText(/change backup folder/i),
      "C:\\Sample\\Backups",
    );
    await user.click(screen.getByLabelText(/Enable scheduled backups/i));
    const frequency = screen.getByRole("combobox", {
      name: /backup frequency/i,
    });
    await user.click(frequency);
    await user.click(await screen.findByRole("option", { name: /^daily$/i }));
    await user.click(screen.getByLabelText(/Include diagnostic logs/i));
    await user.click(
      screen.getByRole("button", { name: /save backup settings/i }),
    );
    expect(await screen.findByText("Backup settings saved.")).toBeInTheDocument();
    const body = callsTo("PUT", "/api/settings/backup")[0].body as Record<
      string,
      unknown
    >;
    expect(body.destination).toBe("C:\\Sample\\Backups");
    expect(body.enabled).toBe(true);
    expect(body.frequency).toBe("daily");
    expect(body.run_time).toBe("21:00");
    expect(body.include_logs).toBe(true);
    expect(body.max_size_mb).toBe(10240);
  });
});
