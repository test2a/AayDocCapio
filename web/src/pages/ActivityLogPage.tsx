import { useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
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

export function ActivityLogPage() {
  const queryClient = useQueryClient();
  const activityQuery = useActivity(200);

  const jobs = activityQuery.data?.jobs ?? [];
  const emailLog = activityQuery.data?.email_log ?? [];

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: queryKeys.activity(200) });
    void activityQuery.refetch();
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Activity Log</h1>
          <p className="text-sm text-muted-foreground">
            Recent download jobs and the email activity recorded on this server.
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
