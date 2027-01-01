import type { ReactNode } from "react";
import { Info, Users } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { OverviewResponse, WidgetDefinition } from "@/types";

export interface WidgetProps {
  widget: WidgetDefinition;
  overview?: OverviewResponse;
}

function WidgetCard({
  widget,
  children,
}: {
  widget: WidgetDefinition;
  children: ReactNode;
}) {
  return (
    <Card className="h-full">
      <CardHeader className="pb-2">
        <CardTitle className="text-base">{widget.title}</CardTitle>
        {widget.description ? (
          <CardDescription>{widget.description}</CardDescription>
        ) : null}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

export function StatWidget({
  widget,
  value = "—",
  hint,
}: WidgetProps & { value?: string; hint?: string }) {
  return (
    <WidgetCard widget={widget}>
      <p className="text-3xl font-semibold tracking-tight">{value}</p>
      {hint ? <p className="mt-1 text-sm text-muted-foreground">{hint}</p> : null}
    </WidgetCard>
  );
}

export function MarkdownWidget({
  widget,
  children,
}: WidgetProps & { children?: ReactNode }) {
  return (
    <WidgetCard widget={widget}>
      <div className="space-y-2 text-sm leading-relaxed text-foreground/90">
        {children ?? <p>{widget.description}</p>}
      </div>
    </WidgetCard>
  );
}

export function ClientCountWidget({ widget, overview }: WidgetProps) {
  return (
    <StatWidget
      widget={widget}
      value={overview ? String(overview.client_count) : "—"}
      hint={overview ? "Clients on this server" : "Loading…"}
    />
  );
}

export function QueueStatusWidget({ widget, overview }: WidgetProps) {
  const value = overview
    ? `${overview.active_jobs} active, ${overview.queued_jobs} queued`
    : "—";
  return (
    <StatWidget
      widget={widget}
      value={value}
      hint={overview ? "Background jobs right now" : "Loading…"}
    />
  );
}

export function RecentJobsWidget({ widget, overview }: WidgetProps) {
  const jobs = overview?.recent_jobs ?? [];
  return (
    <WidgetCard widget={widget}>
      {overview && jobs.length > 0 ? (
        <ul className="space-y-2 text-sm">
          {jobs.slice(0, 5).map((job) => (
            <li key={job.id} className="flex flex-wrap items-center gap-2">
              <span className="font-medium capitalize">{job.status}</span>
              <span className="text-muted-foreground">
                {job.client_count}{" "}
                {job.client_count === 1 ? "client" : "clients"} ·{" "}
                {job.progress.done} of {job.progress.total} done (
                {job.progress.percent}%)
              </span>
              <span className="font-mono text-xs text-muted-foreground">
                {job.created_at}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">
          {overview ? "No recent jobs yet." : "Loading…"}
        </p>
      )}
    </WidgetCard>
  );
}

export function ServerStatusWidget({ widget, overview }: WidgetProps) {
  return (
    <StatWidget
      widget={widget}
      value={overview ? `Version ${overview.app_version}` : "—"}
      hint={
        overview
          ? `Sign-in mode: ${overview.auth_mode === "token" ? "token required" : "open (no sign-in)"}`
          : "Loading…"
      }
    />
  );
}

export function SampleNoticeWidget({ widget, overview }: WidgetProps) {
  return (
    <MarkdownWidget widget={widget}>
      <p className="flex items-start gap-2">
        <Info className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
        <span>
          This is a sample widget from the widget registry. It shows live
          server data
          {overview ? (
            <>
              {" "}
              — currently <strong>{overview.client_count}</strong>{" "}
              {overview.client_count === 1 ? "client" : "clients"} and sign-in
              mode <strong>{overview.auth_mode}</strong>
            </>
          ) : (
            " once the server responds"
          )}
          .
        </span>
      </p>
      <p className="flex items-center gap-2 text-muted-foreground">
        <Users className="size-4 shrink-0" aria-hidden="true" />
        New widgets can be added without changing the dashboard layout.
      </p>
    </MarkdownWidget>
  );
}
