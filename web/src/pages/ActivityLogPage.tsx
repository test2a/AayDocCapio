import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Copy, Pause, Play, RefreshCw } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";
import { queryKeys, useActivity } from "@/lib/hooks";
import type { JobSummary } from "@/types";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function formatStatus(status: string): string {
  if (!status) return "Not started";
  return status
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function statusVariant(
  status: string,
): "default" | "success" | "warning" | "destructive" | "secondary" {
  if (status === "completed") return "success";
  if (status === "failed") return "destructive";
  if (status === "queued" || status === "stopped") return "warning";
  if (status === "running") return "default";
  return "secondary";
}

function progressText(job: JobSummary): string {
  const percent = Math.max(0, Math.min(100, Math.round(job.progress.percent)));
  return `${job.progress.done} of ${job.progress.total} (${percent}%)`;
}

function appLogLineClass(line: string): string {
  const text = line.toLowerCase();
  if (text.includes("error") || text.includes("failed") || text.includes("timeout")) {
    return "text-destructive";
  }
  if (text.includes("warn")) return "text-amber-700 dark:text-amber-400";
  if (text.includes("done") || text.includes("success")) {
    return "text-emerald-700 dark:text-emerald-400";
  }
  return "";
}

export function ActivityLogPage() {
  const queryClient = useQueryClient();
  const activityQuery = useActivity(200);
  const refetch = activityQuery.refetch;
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">(
    "idle",
  );

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void refetch();
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [autoRefresh, refetch]);

  const jobs = activityQuery.data?.jobs ?? [];
  const emailLog = activityQuery.data?.email_log ?? [];
  const appLog = activityQuery.data?.app_log ?? [];

  function refresh() {
    setCopyState("idle");
    void queryClient.invalidateQueries({ queryKey: queryKeys.activity(200) });
    void activityQuery.refetch();
  }

  async function copyAppLog() {
    if (appLog.length === 0) return;
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("Clipboard is not available.");
      }
      await navigator.clipboard.writeText(appLog.join("\n"));
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Activity Log</h1>
          <p className="text-sm text-muted-foreground">
            Recent download jobs, the live server log and the email activity
            recorded on this server.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          onClick={refresh}
          disabled={activityQuery.isFetching}
          aria-label="Refresh activity log"
        >
          <RefreshCw aria-hidden="true" />
          Refresh
        </Button>
      </div>

      {activityQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading activity">
          <p className="text-sm text-muted-foreground">Loading activity…</p>
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-32 w-full" />
        </div>
      ) : activityQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load activity</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {errorText(
                activityQuery.error,
                "Something went wrong. Please try again.",
              )}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void activityQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <>
          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                Live server log
              </h2>
              <CardDescription>
                Recent lines from the app log on this server. The newest line is
                at the bottom and updates automatically while this page is open.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setAutoRefresh((value) => !value)}
                  aria-pressed={!autoRefresh}
                >
                  {autoRefresh ? (
                    <Pause aria-hidden="true" />
                  ) : (
                    <Play aria-hidden="true" />
                  )}
                  {autoRefresh ? "Pause auto-refresh" : "Resume auto-refresh"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void copyAppLog()}
                  disabled={appLog.length === 0}
                >
                  <Copy aria-hidden="true" />
                  {copyState === "copied"
                    ? "Copied"
                    : copyState === "failed"
                      ? "Could not copy"
                      : "Copy log"}
                </Button>
                <span className="text-sm text-muted-foreground" aria-live="polite">
                  {appLog.length} {appLog.length === 1 ? "line" : "lines"}
                  {autoRefresh ? " · Auto-refresh on" : " · Auto-refresh paused"}
                </span>
              </div>
              {appLog.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No server activity has been logged yet.
                </p>
              ) : (
                <div
                  role="log"
                  aria-label="Live server log"
                  tabIndex={0}
                  className="max-h-96 overflow-auto rounded-md border bg-muted/40 p-3 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {appLog.map((line, index) => (
                    <div
                      key={`${index}-${line}`}
                      className={`whitespace-pre-wrap break-words ${appLogLineClass(line)}`}
                    >
                      {line || " "}
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                Recent download jobs
              </h2>
              <CardDescription>
                The latest download jobs on this server and how far each one has
                reached.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {jobs.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No download jobs yet.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-md border">
                  <table className="w-full min-w-[760px] text-sm">
                    <caption className="sr-only">
                      Recent download jobs
                    </caption>
                    <thead className="bg-muted/50 text-left text-muted-foreground">
                      <tr>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Status
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Created
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Clients
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Progress
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Years
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Message
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {jobs.map((job) => (
                        <tr key={job.id} className="border-t align-top">
                          <td className="px-3 py-2">
                            <Badge variant={statusVariant(job.status)}>
                              {formatStatus(job.status)}
                            </Badge>
                          </td>
                          <td className="whitespace-nowrap px-3 py-2 font-mono text-xs text-muted-foreground">
                            {job.created_at || "-"}
                          </td>
                          <td className="px-3 py-2">
                            {job.client_count}{" "}
                            {job.client_count === 1 ? "client" : "clients"}
                          </td>
                          <td className="whitespace-nowrap px-3 py-2">
                            {progressText(job)}
                          </td>
                          <td className="px-3 py-2">
                            {job.year_labels.length > 0
                              ? job.year_labels.join(", ")
                              : "-"}
                          </td>
                          <td className="px-3 py-2">
                            {job.message || "-"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                Email activity
              </h2>
              <CardDescription>
                Messages sent from the Mail Docs page, newest first.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {emailLog.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No email activity has been logged yet.
                </p>
              ) : (
                <pre
                  aria-label="Email activity log"
                  tabIndex={0}
                  className="max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/40 p-3 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {emailLog.join("\n")}
                </pre>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
