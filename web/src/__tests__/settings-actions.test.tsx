import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "@/App";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  sampleSettings,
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

describe("settings actions", () => {
  it("restarts the web server from Web & plugins", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Web & plugins");
    await user.click(
      await screen.findByRole("button", { name: /apply and restart server/i }),
    );
    expect(
      await screen.findByText(/The server is restarting/i),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/web/restart")).toHaveLength(1);
  });

  it("sends a test email and imports email settings from JSON", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Email");
    const testButton = await screen.findByRole("button", {
      name: /send test email/i,
    });
    expect(
      screen.getByRole("link", { name: /export email settings/i }),
    ).toHaveAttribute(
      "href",
      "/api/settings/email/export?include_smtp=true&include_templates=true",
    );
    await user.type(screen.getByLabelText(/SMTP server/i), "smtp.example.com");
    await user.type(screen.getByLabelText(/Username \/ email/i), "firm@example.com");
    await user.click(testButton);
    expect(
      await screen.findByText(/Test email sent to firm@example.com/i),
    ).toBeInTheDocument();
    const testBody = callsTo("POST", "/api/settings/email/test")[0].body as Record<
      string,
      unknown
    >;
    expect(testBody.smtp_host).toBe("smtp.example.com");
    expect(testBody.smtp_user).toBe("firm@example.com");

    const file = new File(
      [
        JSON.stringify({
          smtp: { smtp_host: "smtp.example.com", smtp_user: "firm@example.com" },
          templates: [
            { name: "Default", subject: "Hello", body: "Body", docs: {} },
          ],
        }),
      ],
      "AayDocCapio_EmailSettings.json",
      { type: "application/json" },
    );
    await user.upload(
      screen.getByLabelText(/import email settings/i),
      file,
    );
    expect(await screen.findByText(/Imported SMTP settings/i)).toBeInTheDocument();
    const importBody = callsTo("POST", "/api/settings/email/import")[0]
      .body as Record<string, unknown>;
    expect(importBody.import_smtp).toBe(true);
    expect(importBody.import_templates).toBe(true);
    expect(
      (importBody.data as { smtp?: { smtp_host?: string } }).smtp?.smtp_host,
    ).toBe("smtp.example.com");
  });

  it("tests calendars and syncs them from the calendar settings page", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Calendar");
    await user.click(
      await screen.findByRole("button", { name: /^test connection$/i }),
    );
    expect(
      await screen.findByText(/Connected\. 1 calendar\(s\) found/i),
    ).toBeInTheDocument();
    const calendarButton = await screen.findByRole("button", {
      name: "Litigation",
    });
    await user.click(calendarButton);
    expect(screen.getByLabelText(/Calendar URL/i)).toHaveValue(
      "https://caldav.example.com/cal/",
    );

    await user.type(screen.getByLabelText(/^Topic$/i), "sample-topic");
    await user.click(
      screen.getByRole("button", { name: /send test notification/i }),
    );
    expect(
      await screen.findByText("Test notification sent."),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/calendar/ntfy/test")).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: /sync now/i }));
    expect(
      await screen.findByText(/CalDAV: 1 created, 0 updated, 0 removed/i),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/calendar/sync")).toHaveLength(1);
  });

  it("starts Google Calendar sign-in from the browser", async () => {
    const user = userEvent.setup();
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Calendar");
    await user.type(
      await screen.findByLabelText(/OAuth client ID/i),
      "sample-client-id",
    );
    await user.click(
      screen.getByRole("button", { name: /connect google account/i }),
    );
    expect(
      await screen.findByRole("link", { name: /open the google sign-in page/i }),
    ).toHaveAttribute(
      "href",
      "https://accounts.google.com/o/oauth2/v2/auth?state=sample-state",
    );
    expect(callsTo("POST", "/api/settings/calendar/google/connect/start")).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: /cancel sign-in/i }));
    expect(
      await screen.findByText("Google sign-in cancelled."),
    ).toBeInTheDocument();
  });

  it("runs, purges and restores backups from the backup settings page", async () => {
    const user = userEvent.setup();
    const configured = structuredClone(sampleSettings);
    configured.backup.destination_configured = true;
    configured.backup.destination_label = "backups";
    configured.backup.repository_exists = true;
    configured.backup.used_bytes = 2048;
    configured.backup.snapshot_count = 1;
    configured.backup.chain_count = 1;
    const routes = defaultAuthenticatedRoutes({
      settings: { body: configured },
    });
    routes["POST /api/settings/backup/run"] = {
      body: {
        ...structuredClone(configured),
        backup_result: {
          ok: true,
          cancelled: false,
          skipped: false,
          snapshot_id: "2027-01-02_100000_full_0001",
          filename: "2027-01-02_100000_full_0001.adcbak",
          backup_type: "full",
          size_bytes: 2048,
          file_count: 4,
          changed_files: 4,
          deleted_files: 0,
          total_files: 4,
          document_count: 1,
          client_count: 1,
          duration_s: 1.2,
          message: "Full backup complete: sample backup (2.0 KB, 4 files) in 1s",
          warnings: [],
          purge: {
            summary: "Nothing to purge.",
            freed_bytes: 0,
            deleted_snapshots: 0,
            deleted_chains: 0,
            warnings: [],
          },
        },
      },
    };
    mockFetch(routes);
    const { element } = wrapWithProviders(<App />, "/settings");
    render(element);

    await openSection(user, "Backup");
    expect(
      await screen.findByText(/1 snapshot\(s\) in 1 backup set\(s\)/i),
    ).toBeInTheDocument();
    await user.click(
      await screen.findByRole("button", { name: /run backup now/i }),
    );
    expect(
      await screen.findByText(/Full backup complete: sample backup/i),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/backup/run")[0].body).toEqual({
      forced_full: false,
    });

    await user.click(
      screen.getByRole("button", { name: /preview old backups to purge/i }),
    );
    expect(await screen.findByText(/Purge preview/i)).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /remove old backups/i }),
    );
    expect(
      await screen.findByText(/1 backup set\(s\), 1 file\(s\), freeing 2\.0 KB/i),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/backup/purge")).toHaveLength(1);

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /preview restore plan/i }),
      ).toBeEnabled();
    });
    await user.click(
      screen.getByRole("button", { name: /preview restore plan/i }),
    );
    expect(
      await screen.findByText(/Full snapshot 2027-01-02_100000_full_0001/i),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /restore selected backup/i }),
    );
    expect(
      await screen.findByText(/Restored 4 files from 2027-01-02_100000_full_0001/i),
    ).toBeInTheDocument();
    expect(callsTo("POST", "/api/settings/backup/restore")).toHaveLength(1);
  });
});
