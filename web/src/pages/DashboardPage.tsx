import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  Check,
  Clock3,
  Copy,
  FolderOpen,
  HelpCircle,
  Landmark,
  Link2,
  ListChecks,
  Mail,
  MonitorSmartphone,
  Percent,
  Receipt,
  Scale,
  Server,
  Users,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useHealth, useOverview, useRegistry } from "@/lib/hooks";
import { DashboardGrid } from "@/widgets/DashboardGrid";

interface DashboardPageProps {
  profileName: string;
}

function formatJobStatus(status: string): string {
  if (!status) return "Not started";
  return status
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function jobStatusVariant(
  status: string,
): "default" | "success" | "warning" | "destructive" | "secondary" {
  if (status === "completed") return "success";
  if (status === "failed") return "destructive";
  if (status === "queued" || status === "stopped") return "warning";
  if (status === "running") return "default";
  return "secondary";
}

function KpiCard({
  title,
  value,
  icon,
  isLoading,
}: {
  title: string;
  value?: number;
  icon: ReactNode;
  isLoading: boolean;
}) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">{title}</CardTitle>
        <span className="text-primary">{icon}</span>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <Skeleton className="h-9 w-20" />
        ) : (
          <p className="text-3xl font-semibold tracking-tight">{value ?? "—"}</p>
        )}
      </CardContent>
    </Card>
  );
}

function UrlRow({ url }: { url: string }) {
  const [copied, setCopied] = useState(false);

  async function copyUrl() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <li className="flex items-center gap-2 rounded-md border bg-background px-3 py-2">
      <Link2 className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate font-mono text-sm">{url}</span>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={() => void copyUrl()}
        aria-label={copied ? `Copied ${url}` : `Copy ${url}`}
      >
        {copied ? (
          <>
            <Check className="size-4 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
            Copied
          </>
        ) : (
          <>
            <Copy className="size-4" aria-hidden="true" />
            Copy
          </>
        )}
      </Button>
    </li>
  );
}

const WORKSPACES = [
  { to: "/clients", label: "Clients", description: "Manage the client vault", icon: Users },
  { to: "/downloads", label: "Downloads", description: "Run document download jobs", icon: ListChecks },
  { to: "/documents", label: "Documents", description: "Browse and download saved files", icon: FolderOpen },
  { to: "/income-tax", label: "Income Tax", description: "Return status and challans", icon: Landmark },
  { to: "/gst", label: "GST", description: "Returns, ledgers and reconciliation", icon: Receipt },
  { to: "/tds", label: "TDS", description: "Saved TDS/TCS challans", icon: Percent },
  { to: "/litigation", label: "Litigation", description: "Matters, hearings and notes", icon: Scale },
  { to: "/mail", label: "Mail Docs", description: "Email documents to clients", icon: Mail },
  { to: "/activity", label: "Activity Log", description: "Recent jobs and email log", icon: Activity },
  { to: "/help", label: "Help", description: "Guides and security notes", icon: HelpCircle },
];

export function DashboardPage({ profileName }: DashboardPageProps) {
  const overviewQuery = useOverview();
  const registryQuery = useRegistry();
  const healthQuery = useHealth();
  const overview = overviewQuery.data;
  const widgets = useMemo(
    () => registryQuery.data?.widgets ?? [],
    [registryQuery.data],
  );

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
        <p className="text-sm text-muted-foreground">
          An overview of this AayDocCapio server.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Welcome, {profileName}</CardTitle>
          <CardDescription>
            You are signed in to this server. Use the menu on the left to
            move around.
          </CardDescription>
        </CardHeader>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Workspaces</CardTitle>
          <CardDescription>
            Jump straight to a workspace, like the hubs in the desktop app.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {WORKSPACES.map(({ to, label, description, icon: Icon }) => (
              <Link
                key={to}
                to={to}
                className="flex items-start gap-3 rounded-md border bg-background p-3 transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-accent text-accent-foreground">
                  <Icon className="size-5" aria-hidden="true" />
                </span>
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{label}</span>
                  <span className="block text-xs text-muted-foreground">{description}</span>
                </span>
              </Link>
            ))}
          </div>
        </CardContent>
      </Card>

      {overviewQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load the overview</AlertTitle>
          <AlertDescription>
            {overviewQuery.error instanceof Error
              ? overviewQuery.error.message
              : "Something went wrong. Please try again."}{" "}
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="ml-2"
              onClick={() => void overviewQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard
          title="Clients"
          value={overview?.client_count}
          isLoading={overviewQuery.isPending}
          icon={<Users className="size-5" aria-hidden="true" />}
        />
        <KpiCard
          title="Active jobs"
          value={overview?.active_jobs}
          isLoading={overviewQuery.isPending}
          icon={<ListChecks className="size-5" aria-hidden="true" />}
        />
        <KpiCard
          title="Queued jobs"
          value={overview?.queued_jobs}
          isLoading={overviewQuery.isPending}
          icon={<Clock3 className="size-5" aria-hidden="true" />}
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent activity</CardTitle>
          <CardDescription>
            The latest download jobs on this server.{" "}
            <Link to="/downloads" className="underline underline-offset-4">
              Open Downloads
            </Link>
          </CardDescription>
        </CardHeader>
        <CardContent>
          {overviewQuery.isPending ? (
            <Skeleton className="h-10 w-full" aria-label="Loading recent activity" />
          ) : overview && overview.recent_jobs.length > 0 ? (
            <ul className="space-y-2">
              {overview.recent_jobs.slice(0, 5).map((job) => (
                <li
                  key={job.id}
                  className="flex flex-wrap items-center gap-2 rounded-md border bg-background px-3 py-2 text-sm"
                >
                  <Badge variant={jobStatusVariant(job.status)}>
                    {formatJobStatus(job.status)}
                  </Badge>
                  <span className="font-mono text-xs text-muted-foreground">
                    {job.created_at}
                  </span>
                  <span>
                    {job.client_count}{" "}
                    {job.client_count === 1 ? "client" : "clients"}
                  </span>
                  <span className="text-muted-foreground">
                    {job.year_labels.join(", ") || "No years"}
                  </span>
                  <span className="ml-auto text-muted-foreground">
                    {job.progress.done} of {job.progress.total} done (
                    {job.progress.percent}%)
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">
              No recent jobs yet. Start a download from the Downloads page and
              it will appear here.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Server className="size-5 text-primary" aria-hidden="true" />
            Server
          </CardTitle>
          <CardDescription>Connection details for this server.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
            <span className="flex items-center gap-2">
              Status
              {overviewQuery.isPending ? (
                <Skeleton className="h-5 w-16" />
              ) : (
                <Badge variant="success">
                  {overview ? "Running" : "Not responding"}
                </Badge>
              )}
            </span>
            <span className="text-muted-foreground">
              App version{" "}
              <span className="font-medium text-foreground">
                {overview?.app_version ?? healthQuery.data?.version ?? "—"}
              </span>
            </span>
            <span className="text-muted-foreground">
              Sign-in mode{" "}
              <span className="font-medium text-foreground">
                {overview
                  ? overview.auth_mode === "token"
                    ? "Token required"
                    : "Open (no sign-in)"
                  : "—"}
              </span>
            </span>
          </div>

          {overview && overview.lan_urls.length > 0 ? (
            <Alert variant="warning">
              <AlertTriangle aria-hidden="true" />
              <AlertTitle>Reachable on your local network</AlertTitle>
              <AlertDescription>
                Other devices on this network can open the web address
                below while the server is running. Only share it with
                people you trust on this network.
              </AlertDescription>
            </Alert>
          ) : null}

          {overviewQuery.isPending ? (
            <div className="space-y-2" aria-label="Loading server details">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : overview ? (
            <div className="space-y-4">
              {overview.lan_urls.length > 0 ? (
                <div>
                  <h3 className="mb-2 flex items-center gap-2 text-sm font-medium">
                    <MonitorSmartphone className="size-4 text-primary" aria-hidden="true" />
                    On other devices on this network
                  </h3>
                  <ul className="space-y-2">
                    {overview.lan_urls.map((url) => (
                      <UrlRow key={url} url={url} />
                    ))}
                  </ul>
                </div>
              ) : null}
              {overview.local_urls.length > 0 ? (
                <div>
                  <h3 className="mb-2 text-sm font-medium">On this computer</h3>
                  <ul className="space-y-2">
                    {overview.local_urls.map((url) => (
                      <UrlRow key={url} url={url} />
                    ))}
                  </ul>
                </div>
              ) : null}
              {overview.lan_urls.length === 0 && overview.local_urls.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No web addresses were reported by the server.
                </p>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>

      <section aria-label="Widgets" className="space-y-4">
        <h2 className="text-lg font-semibold tracking-tight">Widgets</h2>
        {registryQuery.isError ? (
          <Alert variant="warning">
            <AlertTitle>Widgets could not be loaded</AlertTitle>
            <AlertDescription>
              The widget list could not be loaded from the server. The rest
              of the dashboard is unaffected.
            </AlertDescription>
          </Alert>
        ) : (
          <DashboardGrid
            widgets={widgets}
            overview={overview}
            isLoading={registryQuery.isPending}
          />
        )}
      </section>
    </div>
  );
}
