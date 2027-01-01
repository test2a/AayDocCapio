import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Info, Users } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { request } from "@/lib/api";
import type { OverviewResponse, PluginPageData, WidgetDefinition } from "@/types";

export interface WidgetProps {
  widget: WidgetDefinition;
  overview?: OverviewResponse;
}

export function WidgetCard({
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

/**
 * Generic renderer for registry widgets that carry a `dataEndpoint` (plugins
 * and future server widgets). The endpoint returns a small JSON object:
 * `{markdown}`, `{value, hint}` or `{items}`. No core frontend change is
 * needed to add a new widget of one of these kinds.
 */
export function PluginDataWidget({ widget }: WidgetProps) {
  const endpoint = widget.dataEndpoint ?? "";
  const query = useQuery({
    queryKey: ["plugin-widget", widget.id, endpoint],
    queryFn: () => request<PluginPageData>(endpoint),
    enabled: Boolean(endpoint),
    retry: false,
  });

  if (query.isPending) {
    return (
      <WidgetCard widget={widget}>
        <p className="text-sm text-muted-foreground">Loading...</p>
      </WidgetCard>
    );
  }
  if (query.isError) {
    return (
      <WidgetCard widget={widget}>
        <p className="text-sm text-destructive">
          This widget could not load its data.
        </p>
      </WidgetCard>
    );
  }
  const data = query.data ?? {};
  if (typeof data.markdown === "string" && data.markdown.trim()) {
    return (
      <MarkdownWidget widget={widget}>
        <p className="whitespace-pre-line">{data.markdown}</p>
        {Array.isArray(data.items) && data.items.length > 0 ? (
          <ul className="list-disc space-y-1 pl-5">
            {data.items.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        ) : null}
      </MarkdownWidget>
    );
  }
  if (data.value !== undefined && data.value !== null) {
    return (
      <StatWidget
        widget={widget}
        value={String(data.value)}
        hint={data.hint}
      />
    );
  }
  if (Array.isArray(data.items)) {
    return (
      <WidgetCard widget={widget}>
        {data.items.length > 0 ? (
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {data.items.map((item) => (
              <li key={item}>{String(item)}</li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">Nothing to show.</p>
        )}
      </WidgetCard>
    );
  }
  return (
    <WidgetCard widget={widget}>
      <p className="text-sm text-muted-foreground">
        {data.hint || "No data was returned by this widget."}
      </p>
    </WidgetCard>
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
