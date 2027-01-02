import { useMutation } from "@tanstack/react-query";
import { BookOpen, ExternalLink, RefreshCw } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import { useHealth } from "@/lib/hooks";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

interface HelpSection {
  id: string;
  title: string;
  intro: string;
  points: string[];
}

const helpSections: HelpSection[] = [
  {
    id: "getting-started",
    title: "Getting started",
    intro: "A short tour of the web interface and how it connects to the desktop app.",
    points: [
      "Sign in with the access token from desktop Settings or python -m server --show-token when token mode is on. Open mode does not ask for a token.",
      "Use the side menu to move between Clients, Income Tax, GST, TDS, Litigation & Drafting, Mail Docs, Activity Log, Help and Settings.",
      "Downloads and saved Documents live inside the Income Tax, GST and TDS workspaces as tabs.",
      "All data stays on this server. The web interface is a window into the same vault the desktop app uses.",
    ],
  },
  {
    id: "clients",
    title: "Clients",
    intro: "Keep the list of clients and their sign-in details on this server.",
    points: [
      "Use Add client to save a client by hand, or Import to bring in clients from an Excel or CSV file.",
      "Download template shows the expected columns for an import.",
      "Saved passwords and dates of birth are kept on the server and are never sent back to the browser.",
      "The Export button writes a file that includes saved passwords in plain text, so keep that file safe.",
    ],
  },
  {
    id: "downloads",
    title: "Downloads",
    intro: "Start download jobs inside the Income Tax, GST or TDS workspace and follow them while they run.",
    points: [
      "Open Income Tax, GST or TDS and choose its Downloads tab. Each tab lists the document types for that tax type.",
      "Pick at least one client, one year and one document type, then press Start downloads.",
      "Only one download runs at a time. A new job waits in the queue and starts when the current job finishes.",
      "Open a recent job to see its client rows, progress and live log. A running job can be stopped from the same card.",
      "Downloaded files are saved on this server, not in the browser.",
    ],
  },
  {
    id: "documents",
    title: "Documents",
    intro: "Browse and download files already saved on the server from inside each tax workspace.",
    points: [
      "Open Income Tax, GST or TDS and choose its Documents tab.",
      "Choose a client and then a folder to see the saved files for that year.",
      "Download saves a single file to this device. Download zip saves the whole folder as one archive.",
      "Convert changes a supported text file into its Excel and HTML copy.",
    ],
  },
  {
    id: "income-tax",
    title: "Income Tax",
    intro: "Check return filing status and saved challans for Income Tax work.",
    points: [
      "Choose a year to see return filing status for saved clients.",
      "The challan list shows saved challan files for Income Tax payments.",
      "Use the Downloads tab for Income Tax documents such as 26AS, AIS/TIS, filed returns and e-Proceedings, and the Documents tab to browse saved files.",
      "Return status and saved challan files are shown for the year you choose.",
      "Use Workspaces to open e-Proceedings or build a Computation of Income from saved documents.",
    ],
  },
  {
    id: "income-tax-proceedings",
    title: "Income Tax e-Proceedings",
    intro: "Review saved e-Proceedings cases in a case workspace.",
    points: [
      "Open e-Proceedings from the Income Tax page to see the saved cases and their documents.",
      "Download case documents to this device, and close or reopen a case when work is finished or resumes.",
      "Limitation dates shown in the workspace are computed guidance from saved dates and are not legal advice.",
    ],
  },
  {
    id: "computation",
    title: "Computation of Income",
    intro: "Build a computation of income from documents already saved on this server.",
    points: [
      "Computation of Income reads saved ITR JSON, 26AS / Form 168 and AIS files for the chosen client and year.",
      "Download the finished computation as an Excel file.",
      "The server uses saved date of birth and PAN while building the computation and never returns them to the browser.",
    ],
  },
  {
    id: "gst",
    title: "GST",
    intro: "View GST returns, ledgers and saved reports for a client.",
    points: [
      "Pick a client and a financial year to see GSTINs, returns and ledgers found on the server.",
      "Open a return to preview its saved files or download them to this device.",
      "Preview full year combines the saved periods for one return type into a single preview.",
      "Saved reports can be downloaded from the same page.",
      "Use the Downloads tab for GST documents and the Documents tab to browse saved files.",
    ],
  },
  {
    id: "gst-proceedings",
    title: "GST Notices & Orders",
    intro: "Track GST notices and orders for each client in a case workspace.",
    points: [
      "Open GST Notices & Orders from the GST page to see saved notices and orders.",
      "Mark a case as replied, or close and reopen cases as work progresses.",
      "Limitation guidance shown for cases is computed from saved dates and is not legal advice.",
    ],
  },
  {
    id: "tds",
    title: "TDS",
    intro: "Review TDS challan files saved on this server.",
    points: [
      "Choose a year or a client to narrow the list of saved TDS challans.",
      "The list shows the client, year, document type and file size.",
      "Use the download action on a row to save that file to this device.",
      "TDS challan generation remains in the desktop app.",
      "Use the Downloads tab for TDS/TCS challans and the Documents tab to browse saved files.",
    ],
  },
  {
    id: "litigation",
    title: "Litigation & Drafting",
    intro: "Track cases, matters, deadlines, hearings and fees for income tax, GST and tribunal work in one place.",
    points: [
      "The summary cards count total cases, open cases, overdue deadlines, deadlines due in 7 days, upcoming hearings, closed cases, linked matters and fees outstanding. Select a card to filter the case list.",
      "Dashboard lists every case from e-Proceedings, GST notices and tribunal records. Select a row to see its detail, timeline, history and actions such as close, reopen, ignore, mark replied, link to a matter, add a hearing date or add a note.",
      "Calendar shows reply deadlines, hearings and limitation dates in a month grid. Download .ics exports deadlines without client names by default.",
      "Matters groups linked cases with agreed, billed, received and outstanding fee amounts. Add or edit a matter and record fees, billing or reimbursements against it.",
      "Tribunals lists saved ITAT, GSTAT and CESTAT cases. Limitation dates and next milestones are computed guidance, not legal advice.",
    ],
  },
  {
    id: "litigation-drafting",
    title: "Litigation drafting workspace",
    intro: "Draft, review and export litigation documents linked to your cases and matters.",
    points: [
      "Open Litigation drafting from the Litigation page. Choose a template or start a blank draft, then link it to a case and matter so client details fill in.",
      "Use Split, Editor or Preview to work on the text and see the rendered preview side by side. Drag the pane dividers to resize the workspace.",
      "Save snapshots before large edits and restore an earlier version from the snapshot list.",
      "The right panel shows case sources and lets you insert standard clauses, add a hearing date or note, and run local checklist checks such as unresolved merge fields.",
      "Export a draft as Markdown or HTML, or print it from the browser. Drafts are saved on this server and contain no client passwords or dates of birth.",
    ],
  },
  {
    id: "mail-docs",
    title: "Mail Docs",
    intro: "Send saved documents to clients by email for a chosen year.",
    points: [
      "Pick a year and press Scan clients to see which clients have an email address and which documents were found.",
      "Tick the clients you want and press Send mail. Clients without an email address cannot be selected.",
      "The server uses the active email template for every message.",
      "Email sending only works after SMTP is set up under Settings > Email.",
      "SMTP settings, templates and the active template can be managed under Settings > Email in the web interface or in the desktop app.",
      "Every send is recorded in the email log on the Activity Log page.",
    ],
  },
  {
    id: "activity-log",
    title: "Activity Log",
    intro: "See recent download jobs and email activity on this server.",
    points: [
      "The download jobs table shows status, creation time, client count, progress, years and the latest message.",
      "The email activity pane lists messages sent from the Mail Docs page.",
      "Press Refresh to load the latest entries.",
    ],
  },
  {
    id: "dashboard",
    title: "Dashboard, layout and plugins",
    intro: "Arrange the Dashboard to show the cards you use most.",
    points: [
      "Use Edit dashboard on the Dashboard page to show, hide, resize and reorder cards.",
      "The KPI cards at the top of the Dashboard open the related workspace, such as Clients, Activity Log or Litigation filtered by open, due, overdue, matters or fees.",
      "Your layout is saved per profile on this server, so each profile keeps its own arrangement.",
      "A sample plugin is included. It is enabled under Settings > Web & plugins (or in the desktop app) and adds its own page and dashboard widget after the server restarts.",
    ],
  },
  {
    id: "settings",
    title: "Settings",
    intro: "Manage the server, shared vault and desktop app preferences from one page.",
    points: [
      "Profile & appearance sets your display name, theme and default start page for this browser profile, saved in web_preferences.json on the server.",
      "General sets desktop app behaviour (background browser, system tray and splash screen) and the output folder for downloaded documents. The folder must already exist on the server computer.",
      "Years & groups manages assessment/tax years and client groups. Renaming a group updates its clients; deleting a group only removes the label.",
      "Web & plugins controls browser access, port, network binding, sign-in mode and local plugins. Save changes, then use Apply and restart server. The access token is never shown on the web page; use desktop Settings or python -m server --show-token.",
      "Email configures SMTP settings, passwords, templates and the active template for Mail Docs. Saved passwords and secrets are never sent back to the browser.",
      "Auto-fetch configures scheduled e-Proceedings and tribunal collection, pacing, modules and password warnings.",
      "Calendar configures CalDAV, ntfy reminders and Google Calendar sync. Test connections, connect Google, and run Sync now from this page.",
      "Backup configures the backup folder, schedule, limits, inclusions and encryption. Run, verify, purge and restore backups from this page after reviewing the restore plan.",
    ],
  },
  {
    id: "remote-access",
    title: "Remote access and firewall",
    intro: "Reach the web interface from another device on the same network.",
    points: [
      "If another device cannot connect, allow the server port through Windows Firewall on this computer.",
      "The desktop app shows a warning before opening access on the local network. Only use this on a network you trust. Server access is also configured under Settings > Web & plugins.",
      "Open mode lets anyone on the allowed network use the page without a token. Token mode asks for the access token read from desktop Settings or python -m server --show-token; the token is never shown on the settings page.",
    ],
  },
  {
    id: "security",
    title: "Security notes",
    intro: "A few things to keep in mind while using the web interface.",
    points: [
      "Saved passwords and dates of birth are never returned to the page after they are saved.",
      "The client export file contains saved passwords in plain text. Keep export files somewhere safe and delete them when no longer needed.",
      "PAN is masked in job logs and progress rows so full identifiers stay out of plain logs.",
      "Keep the access token private when token mode is on, and sign out when using a shared computer.",
    ],
  },
];

const feedbackBase = "https://github.com/dkbholusaria/AayDocCapio/issues/new";

function feedbackUrl(template: string, title: string): string {
  const query = new URLSearchParams({ template, title });
  return `${feedbackBase}?${query.toString()}`;
}

export function HelpPage() {
  const healthQuery = useHealth();
  const health = healthQuery.data;
  const updateMutation = useMutation({
    mutationFn: () => api.checkUpdates(),
  });

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Help</h1>
        <p className="text-sm text-muted-foreground">
          Short notes on each part of the AayDocCapio web interface and how it
          works with the desktop app.
        </p>
      </div>

      {healthQuery.isPending ? (
        <div className="space-y-2" aria-label="Loading server details">
          <p className="text-sm text-muted-foreground">Loading server details…</p>
          <Skeleton className="h-24 w-full" />
        </div>
      ) : healthQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load server details</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {errorText(
                healthQuery.error,
                "Something went wrong. Please try again.",
              )}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void healthQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : health ? (
        <Card>
          <CardHeader>
            <h2 className="text-lg font-semibold leading-none tracking-tight">
              About AayDocCapio
            </h2>
            <CardDescription>
              Details from this server. The desktop app remains available and
              works alongside the web interface.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              <li>
                Version: <span className="font-mono">{health.version}</span>
              </li>
              <li>
                Sign-in mode:{" "}
                {health.auth_mode === "token" ? "Token required" : "Open"}
              </li>
              <li>
                Desktop app: The desktop app remains available and can be used at
                any time.
              </li>
              <li>
                Local network access:{" "}
                {health.lan
                  ? "Allowed on the local network."
                  : "Limited to this computer."}
              </li>
            </ul>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <h2 className="text-lg font-semibold leading-none tracking-tight">
            Help and support
          </h2>
          <CardDescription>
            Open the full user manual, check for a newer version, or send
            feedback. Never include passwords or client PANs in a bug report.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="outline" asChild>
              <a href="/api/help/manual" target="_blank" rel="noreferrer">
                <BookOpen aria-hidden="true" />
                Open user manual
              </a>
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={updateMutation.isPending}
              onClick={() => updateMutation.mutate()}
            >
              <RefreshCw aria-hidden="true" />
              {updateMutation.isPending ? "Checking..." : "Check for updates"}
            </Button>
            <Button type="button" variant="outline" asChild>
              <a
                href={feedbackUrl("bug_report.yml", "[Bug] ")}
                target="_blank"
                rel="noreferrer"
              >
                <ExternalLink aria-hidden="true" />
                Report a bug
              </a>
            </Button>
            <Button type="button" variant="outline" asChild>
              <a
                href={feedbackUrl("feature_request.yml", "[Feature] ")}
                target="_blank"
                rel="noreferrer"
              >
                <ExternalLink aria-hidden="true" />
                Request a feature
              </a>
            </Button>
          </div>
          {updateMutation.isSuccess ? (
            <Alert variant={updateMutation.data.update_available ? "default" : "success"}>
              <AlertTitle>{updateMutation.data.message}</AlertTitle>
              <AlertDescription>
                Current version: {updateMutation.data.current_version}.
                {updateMutation.data.update_available &&
                updateMutation.data.release_url ? (
                  <>
                    {" "}
                    <a
                      href={updateMutation.data.release_url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-primary underline underline-offset-4"
                    >
                      View the release
                    </a>
                  </>
                ) : null}
              </AlertDescription>
            </Alert>
          ) : null}
          {updateMutation.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not check for updates</AlertTitle>
              <AlertDescription>
                {errorText(
                  updateMutation.error,
                  "Something went wrong. Please try again.",
                )}
              </AlertDescription>
            </Alert>
          ) : null}
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        {helpSections.map((section) => (
          <Card key={section.id}>
            <CardHeader>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                {section.title}
              </h2>
              <CardDescription>{section.intro}</CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {section.points.map((point) => (
                  <li key={point}>{point}</li>
                ))}
              </ul>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
