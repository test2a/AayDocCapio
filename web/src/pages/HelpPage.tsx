import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";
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
      "Sign in with the access token shown in the desktop app when token mode is on. Open mode does not ask for a token.",
      "Use the side menu to move between Clients, Downloads, Documents, Income Tax, GST, TDS, Litigation & Drafting, Mail Docs, Activity Log and Help.",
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
    intro: "Start download jobs for one or more clients and follow them while they run.",
    points: [
      "Pick at least one client, one year and one document type, then press Start downloads.",
      "Only one download runs at a time. A new job waits in the queue and starts when the current job finishes.",
      "Open a recent job to see its client rows, progress and live log. A running job can be stopped from the same card.",
      "Downloaded files are saved on this server, not in the browser.",
    ],
  },
  {
    id: "documents",
    title: "Documents",
    intro: "Browse and download files already saved on the server.",
    points: [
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
      "Return status and saved challan files are shown for the year you choose.",
    ],
  },
  {
    id: "gst",
    title: "GST",
    intro: "View GST returns, ledgers and saved reports for a client.",
    points: [
      "Pick a client and a financial year to see GSTINs, returns and ledgers found on the server.",
      "Open a return to preview its saved files or download them to this device.",
      "Saved reports can be downloaded from the same page.",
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
    ],
  },
  {
    id: "litigation",
    title: "Litigation & Drafting",
    intro: "Track matters, fees, hearings and notes for tribunal and court work.",
    points: [
      "Add a matter by choosing a client and giving the matter a short title and description.",
      "Fees linked to a matter are listed under it with amount and status.",
      "Choose a case reference to see hearing dates and history, then add a hearing date or a note.",
      "The summary cards show the counts of matters, fee entries, hearings and tribunal cases.",
    ],
  },
  {
    id: "mail-docs",
    title: "Mail Docs",
    intro: "Send saved documents to clients by email for a chosen year.",
    points: [
      "Pick a year and press Scan clients to see which clients have an email address and which documents were found.",
      "Tick the clients you want and press Send mail. Clients without an email address cannot be selected.",
      "The server uses the active template from the desktop app for every message.",
      "Email sending only works after SMTP is set up in the desktop app under Settings > Email Settings.",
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
      "Your layout is saved per profile on this server, so each profile keeps its own arrangement.",
      "A sample plugin is included. It is enabled in the desktop app under Settings and adds its own page and dashboard widget when turned on.",
    ],
  },
  {
    id: "remote-access",
    title: "Remote access and firewall",
    intro: "Reach the web interface from another device on the same network.",
    points: [
      "If another device cannot connect, allow the server port through Windows Firewall on this computer.",
      "The desktop app shows a warning before opening access on the local network. Only use this on a network you trust.",
      "Open mode lets anyone on the allowed network use the page without a token. Token mode asks for the access token shown in the desktop app.",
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

export function HelpPage() {
  const healthQuery = useHealth();
  const health = healthQuery.data;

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
