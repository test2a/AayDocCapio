import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  CalendarDays,
  Check,
  Clock3,
  Copy,
  FilePenLine,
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
  Settings,
  Users,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useHealth,
  useLitigation,
  useOverview,
  useRegistry,
} from "@/lib/hooks";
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

function isoDay(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function dayParts(iso: string): { day: string; month: string } {
  const [year, month, day] = iso.split("-").map(Number);
  if (!year || !month || !day) return { day: "--", month: "" };
  const date = new Date(year, month - 1, day);
  return {
    day: String(date.getDate()).padStart(2, "0"),
    month: date.toLocaleDateString("en-GB", { month: "short" }),
  };
}

function KpiCard({
  title,
  value,
  icon,
  isLoading,
  hint,
  to,
}: {
  title: string;
  value?: number | string;
  icon: ReactNode;
  isLoading: boolean;
  hint: string;
  to: string;
}) {
  return (
    <Link
      to={to}
      className="group rounded-xl border bg-card p-5 transition-[border-color,background-color] duration-150 hover:border-primary/40 hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-muted-foreground">{title}</p>
          {isLoading ? (
            <Skeleton className="mt-2 h-9 w-20" />
          ) : (
            <p className="mt-1 text-3xl font-semibold tracking-tight tabular-nums">
              {value ?? "—"}
            </p>
          )}
          <p className="mt-1 text-xs text-muted-foreground">{hint}</p>
        </div>
        <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary transition-colors group-hover:bg-primary group-hover:text-primary-foreground">
          {icon}
        </span>
      </div>
    </Link>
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
    <li className="flex items-center gap-2 rounded-lg border bg-background px-3 py-2">
      <Link2 className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate font-mono text-xs sm:text-sm">{url}</span>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={() => void copyUrl()}
        aria-label={copied ? `Copied ${url}` : `Copy ${url}`}
      >
        {copied ? (
          <>
            <Check className="size-4 text-success" aria-hidden="true" />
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

const QUICK_ACTIONS = [
  { to: "/income-tax?tab=downloads", label: "Start a download", icon: ListChecks },
  { to: "/litigation?tab=calendar", label: "Deadline calendar", icon: CalendarDays },
  { to: "/litigation/drafting", label: "Drafting workspace", icon: FilePenLine },
  { to: "/clients", label: "Manage clients", icon: Users },
];

const WORKSPACE_GROUPS = [
  {
    title: "Clients & mail",
    description: "Keep the client vault and outgoing mail in order.",
    items: [
      { to: "/clients", label: "Clients", description: "Manage the client vault", icon: Users },
      { to: "/mail", label: "Mail Docs", description: "Email documents to clients", icon: Mail },
    ],
  },
  {
    title: "Tax & compliance",
    description: "Returns, downloads, documents and notices across tax portals.",
    items: [
      { to: "/income-tax", label: "Income Tax", description: "Return status, challans, downloads and documents", icon: Landmark },
      { to: "/gst", label: "GST", description: "Returns, ledgers, downloads and documents", icon: Receipt },
      { to: "/tds", label: "TDS", description: "Challans, downloads and documents", icon: Percent },
    ],
  },
  {
    title: "Litigation & drafting",
    description: "Bring deadlines, matters and documents together.",
    items: [
      { to: "/litigation", label: "Litigation", description: "Cases, calendar, matters and fees", icon: Scale },
      { to: "/litigation/drafting", label: "Litigation drafting", description: "Templates, editor and preview", icon: FilePenLine },
    ],
  },
  {
    title: "Workspace",
    description: "Server activity, help and browser preferences.",
    items: [
      { to: "/activity", label: "Activity Log", description: "Recent jobs and email log", icon: Activity },
      { to: "/help", label: "Help", description: "Guides and security notes", icon: HelpCircle },
      { to: "/settings", label: "Settings", description: "Theme, default page and preferences", icon: Settings },
    ],
  },
];

export function DashboardPage({ profileName }: DashboardPageProps) {
  const overviewQuery = useOverview();
  const registryQuery = useRegistry();
  const healthQuery = useHealth();
  const litigationQuery = useLitigation();
  const overview = overviewQuery.data;
  const kpis = litigationQuery.data?.kpis;
  const widgets = useMemo(
    () => registryQuery.data?.widgets ?? [],
    [registryQuery.data],
  );

  const today = isoDay(new Date());
  const horizon = useMemo(() => {
    const date = new Date();
    date.setDate(date.getDate() + 7);
    return isoDay(date);
  }, []);

  const upcomingDeadlines = useMemo(() => {
    const events = litigationQuery.data?.events ?? [];
    return events
      .filter((event) => event.visible && event.date >= today && event.date <= horizon)
      .sort((a, b) => a.date.localeCompare(b.date) || a.kind.localeCompare(b.kind))
      .slice(0, 5);
  }, [litigationQuery.data?.events, today, horizon]);

  const caseById = useMemo(() => {
    const map = new Map<string, { label: string; module: string }>();
    for (const item of litigationQuery.data?.cases ?? []) {
      map.set(item.uid, {
        label: item.client_name || item.client_pan || item.title || "Case",
        module: item.module_label || item.module.toUpperCase(),
      });
    }
    return map;
  }, [litigationQuery.data?.cases]);

  const dateLabel = new Intl.DateTimeFormat("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(new Date());

  return (
    <div className="mx-auto w-full max-w-[1400px] space-y-7">
      <section className="overflow-hidden rounded-2xl bg-brand-panel px-6 py-7 text-brand-panel-foreground sm:px-8 sm:py-8">
        <div className="grid gap-7 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
          <div className="max-w-2xl">
            <p className="text-xs font-medium text-brand-panel-foreground/65">
              {dateLabel}
            </p>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">
              Dashboard
            </h1>
            <p className="mt-2 text-lg font-medium">
              Welcome, {profileName}
            </p>
            <p className="mt-2 text-pretty text-sm leading-relaxed text-brand-panel-foreground/75">
              An overview of this AayDocCapio server. Jump into a workspace or
              pick up the next deadline below.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 lg:justify-end">
            {QUICK_ACTIONS.map(({ to, label, icon: Icon }) => (
              <Link
                key={to}
                to={to}
                className="inline-flex items-center gap-2 rounded-lg border border-brand-panel-foreground/15 bg-brand-panel-foreground/[0.06] px-3 py-2 text-sm font-medium transition-colors hover:bg-brand-panel-foreground/[0.12] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-line"
              >
                <Icon className="size-4 text-brand-line" aria-hidden="true" />
                {label}
              </Link>
            ))}
          </div>
        </div>
      </section>

      {overviewQuery.isError ? (
        <Alert variant="destructive">
          <AlertTriangle aria-hidden="true" />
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

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Clients"
          value={overview?.client_count}
          isLoading={overviewQuery.isPending}
          icon={<Users className="size-5" aria-hidden="true" />}
          hint="Saved in the client vault"
          to="/clients"
        />
        <KpiCard
          title="Active jobs"
          value={overview?.active_jobs}
          isLoading={overviewQuery.isPending}
          icon={<ListChecks className="size-5" aria-hidden="true" />}
          hint="Open Activity Log for all jobs"
          to="/activity"
        />
        <KpiCard
          title="Queued jobs"
          value={overview?.queued_jobs}
          isLoading={overviewQuery.isPending}
          icon={<Clock3 className="size-5" aria-hidden="true" />}
          hint="Waiting for their turn"
          to="/activity"
        />
        <KpiCard
          title="Open cases"
          value={kpis?.open}
          isLoading={litigationQuery.isPending}
          icon={<Scale className="size-5" aria-hidden="true" />}
          hint="Litigation cases not closed"
          to="/litigation?kpi=open"
        />
        <KpiCard
          title="Due in 7 days"
          value={kpis?.due7}
          isLoading={litigationQuery.isPending}
          icon={<CalendarDays className="size-5" aria-hidden="true" />}
          hint="Reply and limitation dates"
          to="/litigation?kpi=due7"
        />
        <KpiCard
          title="Overdue cases"
          value={kpis?.overdue}
          isLoading={litigationQuery.isPending}
          icon={<AlertTriangle className="size-5" aria-hidden="true" />}
          hint="Missed milestones"
          to="/litigation?kpi=overdue"
        />
        <KpiCard
          title="Linked matters"
          value={kpis?.matters}
          isLoading={litigationQuery.isPending}
          icon={<Receipt className="size-5" aria-hidden="true" />}
          hint="Matters linked to cases and fees"
          to="/litigation?kpi=matters"
        />
        <KpiCard
          title="Fee outstanding"
          value={
            kpis
              ? `INR ${Math.round(kpis.fee_outstanding).toLocaleString("en-IN")}`
              : undefined
          }
          isLoading={litigationQuery.isPending}
          icon={<Landmark className="size-5" aria-hidden="true" />}
          hint="Billed fees still due"
          to="/litigation?kpi=fee_outstanding"
        />
      </div>

      <section aria-label="Workspaces" className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold tracking-tight">Workspaces</h2>
            <p className="text-sm text-muted-foreground">
              Jump straight to a workspace, like the hubs in the desktop app.
            </p>
          </div>
          <Link
            to="/help"
            className="inline-flex items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline"
          >
            How the web app works
            <ArrowUpRight className="size-3.5" aria-hidden="true" />
          </Link>
        </div>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {WORKSPACE_GROUPS.map((group) => (
            <Card key={group.title} className="h-full">
              <CardHeader className="pb-3">
                <CardTitle className="text-base">{group.title}</CardTitle>
                <CardDescription className="text-xs leading-relaxed">
                  {group.description}
                </CardDescription>
              </CardHeader>
              <CardContent className="p-2 pt-0">
                <ul>
                  {group.items.map(({ to, label, description, icon: Icon }) => (
                    <li key={to}>
                      <Link
                        to={to}
                        className="group flex items-start gap-3 rounded-lg px-3 py-2.5 transition-colors hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md bg-secondary text-secondary-foreground transition-colors group-hover:bg-primary group-hover:text-primary-foreground">
                          <Icon className="size-4" aria-hidden="true" />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-medium">{label}</span>
                          <span className="block text-xs leading-relaxed text-muted-foreground">
                            {description}
                          </span>
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)] xl:items-start">
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1.5">
                <CardTitle className="text-base">Recent activity</CardTitle>
                <CardDescription>
                  The latest download jobs on this server.
                </CardDescription>
              </div>
              <Button asChild variant="outline" size="sm">
                <Link to="/activity">
                  Open Activity Log
                  <ArrowUpRight aria-hidden="true" />
                </Link>
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {overviewQuery.isPending ? (
              <div className="space-y-2" aria-label="Loading recent activity">
                <Skeleton className="h-16 w-full" />
                <Skeleton className="h-16 w-full" />
              </div>
            ) : overview && overview.recent_jobs.length > 0 ? (
              <ul className="space-y-2.5">
                {overview.recent_jobs.slice(0, 5).map((job) => (
                  <li
                    key={job.id}
                    className="rounded-lg border bg-background px-3 py-2.5 text-sm"
                  >
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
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
                      <span className="sm:ml-auto text-muted-foreground tabular-nums">
                        {job.progress.done} of {job.progress.total} done (
                        {job.progress.percent}%)
                      </span>
                    </div>
                    <div
                      className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted"
                      role="progressbar"
                      aria-label={`Job progress ${job.progress.percent}%`}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={job.progress.percent}
                    >
                      <div
                        className={`h-full rounded-full transition-[width] duration-500 ${
                          job.status === "failed"
                            ? "bg-destructive"
                            : job.status === "completed"
                              ? "bg-success"
                              : "bg-primary"
                        }`}
                        style={{ width: `${Math.min(100, Math.max(0, job.progress.percent))}%` }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="rounded-lg border border-dashed px-4 py-8 text-center">
                <p className="text-sm text-muted-foreground">
                  No recent jobs yet. Start a download and it will appear here.
                </p>
                <Button asChild variant="outline" size="sm" className="mt-3">
                  <Link to="/income-tax?tab=downloads">Start a download</Link>
                </Button>
              </div>
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1.5">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <CalendarDays className="size-4 text-primary" aria-hidden="true" />
                    Upcoming deadlines
                  </CardTitle>
                  <CardDescription>
                    Reply dates, hearings and limitations in the next 7 days.
                  </CardDescription>
                </div>
                <Button asChild variant="outline" size="sm">
                  <Link to="/litigation?tab=calendar">
                    Calendar
                    <ArrowUpRight aria-hidden="true" />
                  </Link>
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {litigationQuery.isPending ? (
                <div className="space-y-2" aria-label="Loading deadlines">
                  <Skeleton className="h-12 w-full" />
                  <Skeleton className="h-12 w-full" />
                </div>
              ) : upcomingDeadlines.length > 0 ? (
                <ul className="space-y-2">
                  {upcomingDeadlines.map((event) => {
                    const parts = dayParts(event.date);
                    const item = caseById.get(event.case_uid);
                    return (
                      <li
                        key={event.eid}
                        className="flex items-start gap-3 rounded-lg border bg-background px-3 py-2.5"
                      >
                        <span className="flex w-12 shrink-0 flex-col items-center rounded-md bg-secondary px-2 py-1 text-center">
                          <span className="text-base font-semibold leading-tight tabular-nums">
                            {parts.day}
                          </span>
                          <span className="text-[10px] font-medium uppercase leading-tight text-muted-foreground">
                            {parts.month}
                          </span>
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-medium">
                            {event.title}
                          </span>
                          <span className="mt-0.5 block text-xs text-muted-foreground">
                            {item ? `${item.label} - ${item.module}` : event.module_label}
                          </span>
                        </span>
                        <Badge
                          variant={
                            event.kind === "reply_due"
                              ? "destructive"
                              : event.kind === "hearing"
                                ? "default"
                                : "warning"
                          }
                        >
                          {event.kind_label}
                        </Badge>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <div className="rounded-lg border border-dashed px-4 py-6 text-center">
                  <p className="text-sm text-muted-foreground">
                    {litigationQuery.isError
                      ? "Deadlines could not be loaded right now. Open Litigation to try again."
                      : "Nothing is due in the next seven days."}
                  </p>
                  <Button asChild variant="outline" size="sm" className="mt-3">
                    <Link to="/litigation">Open Litigation</Link>
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Server className="size-4 text-primary" aria-hidden="true" />
                Server & access
              </CardTitle>
              <CardDescription>Connection details for this server.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
                <span className="flex items-center gap-2">
                  Status
                  {overviewQuery.isPending ? (
                    <Skeleton className="h-5 w-16" />
                  ) : (
                    <Badge variant={overview ? "success" : "destructive"}>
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
        </div>
      </div>

      <section aria-label="Widgets" className="space-y-4">
        <h2 className="text-lg font-semibold tracking-tight">Widgets</h2>
        {registryQuery.isError ? (
          <Alert variant="warning">
            <AlertTriangle aria-hidden="true" />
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
