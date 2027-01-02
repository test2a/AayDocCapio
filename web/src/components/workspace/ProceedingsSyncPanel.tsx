import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  CircleAlert,
  CircleCheck,
  History,
  RefreshCw,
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
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ApiError, api } from "@/lib/api";
import {
  queryKeys,
  useClients,
  useGstProceedingsSync,
  useIncomeTaxProceedingsSync,
  useJob,
  useJobsOptions,
} from "@/lib/hooks";
import { useJobStream } from "@/lib/sse";
import {
  isTerminalJobStatus,
  type Client,
  type ProceedingsSyncModule,
  type ProceedingsSyncRun,
} from "@/types";

type SyncView = "updates" | "changelog" | "errors" | "failures" | "success";

const SYNC_VIEWS: SyncView[] = [
  "updates",
  "changelog",
  "errors",
  "failures",
  "success",
];

function isSyncView(value: string | null): value is SyncView {
  return Boolean(value) && SYNC_VIEWS.includes(value as SyncView);
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function formatStatus(status: string): string {
  if (!status) return "Waiting";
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

function formatTime(value: string): string {
  if (!value) return "Not recorded";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function eligibleForModule(client: Client, module: ProceedingsSyncModule): boolean {
  if (module === "it") {
    return client.enable_income_tax && client.has_it_credential;
  }
  return client.enable_gst && client.has_gst_credential;
}

function runTotals(run: ProceedingsSyncRun) {
  const failed = run.counts.failed ?? 0;
  const success = run.counts.success ?? 0;
  const updates = run.updates.length;
  const errors = run.errors.length;
  return { failed, success, updates, errors };
}

export function ProceedingsSyncPanel({
  module,
  caseHref,
}: {
  module: ProceedingsSyncModule;
  caseHref: (caseId: string) => string;
}) {
  const queryClient = useQueryClient();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const isIt = module === "it";
  const label = isIt ? "e-Proceedings" : "GST notices";
  const clientsQuery = useClients();
  const optionsQuery = useJobsOptions();
  const historyQuery = isIt
    ? useIncomeTaxProceedingsSync()
    : useGstProceedingsSync();
  const history = historyQuery.data;
  const runs = useMemo(() => history?.runs ?? [], [history?.runs]);
  const latestRun = runs[0] ?? null;
  const syncParam = searchParams.get("sync");
  const view: SyncView = isSyncView(syncParam) ? syncParam : "updates";

  function syncHref(next: SyncView): string {
    const params = new URLSearchParams(searchParams);
    if (next === "updates") {
      params.delete("sync");
    } else {
      params.set("sync", next);
    }
    const query = params.toString();
    return query ? `${location.pathname}?${query}` : location.pathname;
  }

  const eligibleClients = useMemo(
    () => (clientsQuery.data?.clients ?? []).filter((c) => eligibleForModule(c, module)),
    [clientsQuery.data?.clients, module],
  );

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [selectionTouched, setSelectionTouched] = useState(false);
  const [yearLabel, setYearLabel] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const finishedJobRef = useRef<string | null>(null);

  const yearOptions = optionsQuery.data?.years ?? [];

  useEffect(() => {
    setSelectedIds((previous) => {
      const eligibleIds = new Set(eligibleClients.map((c) => c.id));
      if (!selectionTouched) {
        return eligibleClients.map((c) => c.id);
      }
      return previous.filter((id) => eligibleIds.has(id));
    });
  }, [eligibleClients, selectionTouched]);

  useEffect(() => {
    if (!yearLabel && yearOptions.length > 0) {
      setYearLabel(yearOptions[0]);
    }
  }, [yearLabel, yearOptions]);

  useEffect(() => {
    if (!jobId && history?.active_job_id) {
      setJobId(history.active_job_id);
    }
  }, [history?.active_job_id, jobId]);

  useEffect(() => {
    setJobId(null);
    setSelectionTouched(false);
  }, [module]);

  const jobQuery = useJob(jobId);
  const currentJob = jobQuery.data?.job;
  const streamEnabled =
    Boolean(jobId) &&
    (!currentJob || !isTerminalJobStatus(currentJob.status));
  const stream = useJobStream(jobId, streamEnabled);

  useEffect(() => {
    if (
      !jobId ||
      !currentJob ||
      !isTerminalJobStatus(currentJob.status) ||
      finishedJobRef.current === jobId
    ) {
      return;
    }
    finishedJobRef.current = jobId;
    void queryClient.invalidateQueries({ queryKey: queryKeys.jobs });
    void queryClient.invalidateQueries({ queryKey: queryKeys.overview });
    void queryClient.invalidateQueries({
      queryKey: isIt ? queryKeys.incomeTaxProceedings : queryKeys.gstProceedings,
    });
    void queryClient.invalidateQueries({
      queryKey: isIt
        ? queryKeys.incomeTaxProceedingsSync
        : queryKeys.gstProceedingsSync,
    });
  }, [currentJob, isIt, jobId, queryClient]);

  const startMutation = useMutation({
    mutationFn: () => {
      const body = { client_ids: selectedIds, year_label: yearLabel || undefined };
      return isIt
        ? api.startIncomeTaxProceedingsSync(body)
        : api.startGstProceedingsSync(body);
    },
    onSuccess: async ({ job }) => {
      queryClient.setQueryData(queryKeys.job(job.id), { job });
      finishedJobRef.current = null;
      setJobId(job.id);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.jobs }),
        queryClient.invalidateQueries({ queryKey: queryKeys.overview }),
      ]);
    },
  });

  const stopMutation = useMutation({
    mutationFn: (id: string) => api.stopJob(id),
    onSuccess: async ({ job }) => {
      queryClient.setQueryData(queryKeys.job(job.id), { job });
      await queryClient.invalidateQueries({ queryKey: queryKeys.jobs });
    },
  });

  function toggleClient(id: string) {
    setSelectionTouched(true);
    setSelectedIds((current) =>
      current.includes(id)
        ? current.filter((entry) => entry !== id)
        : [...current, id],
    );
  }

  function selectAll() {
    setSelectionTouched(true);
    setSelectedIds(eligibleClients.map((c) => c.id));
  }

  function clearSelection() {
    setSelectionTouched(true);
    setSelectedIds([]);
  }

  function refreshHistory() {
    void queryClient.invalidateQueries({
      queryKey: isIt
        ? queryKeys.incomeTaxProceedingsSync
        : queryKeys.gstProceedingsSync,
    });
  }

  const jobActive =
    Boolean(currentJob) &&
    !isTerminalJobStatus(currentJob?.status ?? "completed");
  const canStart =
    eligibleClients.length > 0 &&
    selectedIds.length > 0 &&
    Boolean(yearLabel) &&
    !startMutation.isPending &&
    !jobActive;

  const percent = currentJob
    ? Math.max(0, Math.min(100, Math.round(currentJob.progress.percent)))
    : 0;

  const latestTotals = latestRun ? runTotals(latestRun) : null;
  const failedRuns = runs.filter(
    (run) => (run.counts.failed ?? 0) > 0 || run.status !== "completed",
  );
  const tabs: { id: SyncView; label: string; count: number }[] = [
    {
      id: "updates",
      label: "Updates",
      count: latestRun ? latestRun.updates.length : 0,
    },
    { id: "changelog", label: "Changelog", count: runs.length },
    {
      id: "errors",
      label: "Errors",
      count: latestRun ? latestRun.errors.length : 0,
    },
    { id: "failures", label: "Failures", count: failedRuns.length },
    {
      id: "success",
      label: "Success",
      count: latestRun ? latestRun.counts.success ?? 0 : 0,
    },
  ];

  const displayHistoryError =
    historyQuery.isError && !history; // only block when nothing is available

  return (
    <Card aria-label={`Sync ${label}`}>
      <CardHeader className="space-y-2">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2 text-base">
              <RefreshCw className="size-4 text-primary" aria-hidden="true" />
              Sync {label}
            </CardTitle>
            <CardDescription>
              Sign in to the portal and fetch the latest saved notices and
              orders. Each sync keeps a changelog of new and updated cases,
              with links to open them.
            </CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={refreshHistory}
              disabled={historyQuery.isFetching}
            >
              <RefreshCw aria-hidden="true" />
              Refresh status
            </Button>
            {jobActive && jobId ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={stopMutation.isPending}
                onClick={() => stopMutation.mutate(jobId)}
              >
                Stop sync
              </Button>
            ) : null}
            <Button
              type="button"
              size="sm"
              disabled={!canStart}
              onClick={() => startMutation.mutate()}
            >
              <RefreshCw aria-hidden="true" />
              {startMutation.isPending ? "Starting..." : `Start ${label} sync`}
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {displayHistoryError ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load sync history</AlertTitle>
            <AlertDescription>
              {errorText(
                historyQuery.error,
                "The sync history could not be loaded. You can still start a sync.",
              )}
            </AlertDescription>
          </Alert>
        ) : null}

        {eligibleClients.length === 0 ? (
          <Alert>
            <AlertTitle>No clients ready to sync</AlertTitle>
            <AlertDescription>
              Add a client with saved{" "}
              {isIt ? "Income Tax" : "GST"} sign-in details in Clients first.
              {" "}
              <Link
                to="/clients"
                className="font-medium text-primary underline underline-offset-4"
              >
                Open Clients
              </Link>
            </AlertDescription>
          </Alert>
        ) : (
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_14rem]">
            <fieldset className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <legend className="flex items-center gap-1.5 text-sm font-medium">
                  <Users className="size-4 text-muted-foreground" aria-hidden="true" />
                  Clients in this sync ({selectedIds.length} of {eligibleClients.length})
                </legend>
                <div className="flex gap-2">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={selectAll}
                    disabled={jobActive}
                  >
                    Select all
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={clearSelection}
                    disabled={jobActive}
                  >
                    Clear
                  </Button>
                </div>
              </div>
              <ul className="grid max-h-44 gap-2 overflow-y-auto rounded-md border bg-background p-3 sm:grid-cols-2">
                {eligibleClients.map((client) => {
                  const checkboxId = `proceedings-sync-${module}-${client.id}`;
                  return (
                    <li key={client.id} className="flex items-start gap-2">
                      <input
                        id={checkboxId}
                        type="checkbox"
                        className="mt-0.5 size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        checked={selectedIds.includes(client.id)}
                        disabled={jobActive}
                        onChange={() => toggleClient(client.id)}
                      />
                      <label
                        htmlFor={checkboxId}
                        className="cursor-pointer text-sm font-normal leading-tight"
                      >
                        <span className="block">{client.name}</span>
                        <span className="block font-mono text-[11px] text-muted-foreground">
                          {client.pan || client.gst_username || "No sign-in name"}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
            </fieldset>

            <div className="space-y-2">
              <Label htmlFor={`proceedings-sync-year-${module}`}>Year</Label>
              <Select value={yearLabel} onValueChange={setYearLabel} disabled={jobActive}>
                <SelectTrigger
                  id={`proceedings-sync-year-${module}`}
                  aria-label={`Sync year for ${label}`}
                >
                  <SelectValue placeholder="Choose a year" />
                </SelectTrigger>
                <SelectContent>
                  {yearOptions.map((year) => (
                    <SelectItem key={year} value={year}>
                      {year}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                Notice folders are saved under this year on the server.
              </p>
            </div>
          </div>
        )}

        {startMutation.isError ? (
          <Alert variant="destructive">
            <AlertTitle>Could not start the sync</AlertTitle>
            <AlertDescription>
              {errorText(
                startMutation.error,
                "Something went wrong. Please try again.",
              )}
            </AlertDescription>
          </Alert>
        ) : null}

        {currentJob ? (
          <div className="space-y-3 rounded-lg border bg-muted/30 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-semibold">Current sync</h3>
                <Badge variant={statusVariant(currentJob.status)}>
                  {formatStatus(currentJob.status)}
                </Badge>
                <span className="text-xs text-muted-foreground">
                  {stream.connectionLabel}
                </span>
              </div>
              <Link
                to="/activity"
                className="text-sm font-medium text-primary underline underline-offset-4 hover:no-underline"
              >
                Open Activity Log
              </Link>
            </div>
            <p className="text-sm text-muted-foreground">
              {currentJob.message || "Waiting to start."}
            </p>
            <div
              className="h-2 overflow-hidden rounded-full bg-muted"
              role="progressbar"
              aria-label={`${label} sync progress`}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={percent}
            >
              <div
                className="h-full rounded-full bg-primary transition-[width] duration-300"
                style={{ width: `${percent}%` }}
              />
            </div>
            <div className="overflow-x-auto rounded-md border bg-background">
              <table className="w-full min-w-[28rem] text-sm">
                <caption className="sr-only">
                  Clients in the current {label} sync
                </caption>
                <thead className="bg-muted/50 text-left text-muted-foreground">
                  <tr>
                    <th scope="col" className="px-3 py-2 font-medium">Client</th>
                    <th scope="col" className="px-3 py-2 font-medium">Year</th>
                    <th scope="col" className="px-3 py-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {currentJob.rows.map((row) => (
                    <tr key={row.id} className="border-t">
                      <td className="px-3 py-2 font-medium">{row.name}</td>
                      <td className="px-3 py-2">{row.year_label}</td>
                      <td className="px-3 py-2">{row.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {currentJob.status === "failed" ? (
              <Alert variant="destructive">
                <AlertTitle>The sync could not finish</AlertTitle>
                <AlertDescription>
                  {currentJob.error || "Open the Activity Log for details."}
                </AlertDescription>
              </Alert>
            ) : null}
            {currentJob.logs.length > 0 ? (
              <details className="rounded-md border bg-background p-3 text-sm">
                <summary className="cursor-pointer font-medium">
                  Sync log ({currentJob.logs.length} lines)
                </summary>
                <div className="mt-2 max-h-48 space-y-1 overflow-y-auto font-mono text-xs">
                  {currentJob.logs.slice(-80).map((line) => (
                    <p key={line.seq} className="break-words">
                      <span className="text-muted-foreground">{line.ts}</span>{" "}
                      {line.line}
                    </p>
                  ))}
                </div>
              </details>
            ) : null}
          </div>
        ) : null}

        <div className="space-y-3">
          <nav
            aria-label={`${label} sync views`}
            className="flex flex-wrap gap-2"
          >
            {tabs.map((tab) => (
              <Button
                key={tab.id}
                asChild
                size="sm"
                variant={view === tab.id ? "default" : "outline"}
              >
                <Link
                  to={syncHref(tab.id)}
                  aria-current={view === tab.id ? "page" : undefined}
                >
                  {tab.label} ({tab.count})
                </Link>
              </Button>
            ))}
          </nav>

          {latestRun && latestTotals ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold">Last sync</h3>
                <p className="text-xs text-muted-foreground">
                  {formatTime(latestRun.finished_at)} | {latestRun.year_label} |{" "}
                  {formatStatus(latestRun.status)}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Badge variant="success">
                  {latestTotals.success} synced
                </Badge>
                <Badge variant={latestTotals.failed > 0 ? "destructive" : "secondary"}>
                  {latestTotals.failed} failed
                </Badge>
                <Badge variant="outline">
                  {latestTotals.updates} updated
                </Badge>
              </div>
            </div>
          ) : null}

          {view === "updates" ? (
            !latestRun ? (
              <p className="flex items-center gap-2 rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
                <History className="size-4" aria-hidden="true" />
                {currentJob
                  ? "Updates will appear here when this sync finishes."
                  : `No ${label} sync has run from the browser yet. Start one above to see updates, changelog and any failures here.`}
              </p>
            ) : latestRun.updates.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No new or updated notices were found in the last sync.
              </p>
            ) : (
              <ul className="space-y-2">
                {latestRun.updates.map((item) => (
                  <li
                    key={item.id}
                    className="rounded-md border bg-background p-3 text-sm"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <Link
                        to={caseHref(item.id)}
                        className="font-medium text-primary underline underline-offset-4 hover:no-underline"
                      >
                        {item.label || item.id}
                      </Link>
                      <Badge variant={item.change === "new" ? "success" : "warning"}>
                        {item.change === "new" ? "New" : "Updated"}
                      </Badge>
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {item.changes.join("; ") || "Details updated"}
                    </p>
                  </li>
                ))}
              </ul>
            )
          ) : null}

          {view === "changelog" ? (
            runs.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No sync history recorded yet.
              </p>
            ) : (
              <ol className="space-y-2">
                {runs.map((run) => {
                  const totals = runTotals(run);
                  return (
                    <li
                      key={run.id}
                      className="rounded-md border bg-background p-3 text-sm"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-medium">
                          {formatTime(run.finished_at)}
                        </p>
                        <Badge variant={statusVariant(run.status)}>
                          {formatStatus(run.status)}
                        </Badge>
                      </div>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {run.year_label} | {totals.success} synced |{" "}
                        {totals.failed} failed | {totals.updates} updated
                      </p>
                      {run.updates.length > 0 ? (
                        <ul className="mt-2 space-y-1">
                          {run.updates.map((item) => (
                            <li key={item.id} className="text-xs">
                              <Link
                                to={caseHref(item.id)}
                                className="font-medium text-primary underline underline-offset-4 hover:no-underline"
                              >
                                {item.label || item.id}
                              </Link>{" "}
                              <span className="text-muted-foreground">
                                ({item.changes.join("; ")})
                              </span>
                            </li>
                          ))}
                        </ul>
                      ) : null}
                      {run.errors.length > 0 || run.successes.length > 0 ? (
                        <p className="mt-2 text-xs text-muted-foreground">
                          {run.errors.length} error(s) |{" "}
                          {run.successes.length} success(es)
                        </p>
                      ) : null}
                    </li>
                  );
                })}
              </ol>
            )
          ) : null}

          {view === "errors" ? (
            !latestRun ? (
              <p className="text-sm text-muted-foreground">
                No sync errors recorded yet.
              </p>
            ) : latestRun.errors.length === 0 ? (
              <p className="flex items-center gap-2 text-sm text-muted-foreground">
                <CircleCheck className="size-4 text-success" aria-hidden="true" />
                No errors in the last sync.
              </p>
            ) : (
              <ul className="space-y-2">
                {latestRun.errors.map((item) => (
                  <li
                    key={`${item.client_id}-${item.message}`}
                    className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/5 p-3 text-sm"
                  >
                    <CircleAlert
                      className="mt-0.5 size-4 shrink-0 text-destructive"
                      aria-hidden="true"
                    />
                    <div>
                      <p className="font-medium">{item.name || "Client"}</p>
                      <p className="text-xs text-muted-foreground">
                        {item.message || "The sync failed for this client."}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            )
          ) : null}

          {view === "failures" ? (
            failedRuns.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No failed or stopped sync runs recorded.
              </p>
            ) : (
              <ul className="space-y-2">
                {failedRuns.map((run) => (
                  <li
                    key={run.id}
                    className="rounded-md border bg-background p-3 text-sm"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="font-medium">{formatTime(run.finished_at)}</p>
                      <Badge variant={run.counts.failed > 0 ? "destructive" : "warning"}>
                        {run.counts.failed ?? 0} failed
                      </Badge>
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {run.year_label} | status: {formatStatus(run.status)}
                    </p>
                    {run.errors.length > 0 ? (
                      <ul className="mt-2 space-y-1 text-xs">
                        {run.errors.map((item) => (
                          <li key={`${run.id}-${item.client_id}`}>
                            <span className="font-medium">{item.name}:</span>{" "}
                            <span className="text-muted-foreground">
                              {item.message}
                            </span>
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </li>
                ))}
              </ul>
            )
          ) : null}

          {view === "success" ? (
            !latestRun ? (
              <p className="text-sm text-muted-foreground">
                No successful syncs recorded yet.
              </p>
            ) : latestRun.successes.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No clients synced in the last run.
              </p>
            ) : (
              <ul className="space-y-2">
                {latestRun.successes.map((item) => (
                  <li
                    key={item.client_id}
                    className="flex items-start gap-2 rounded-md border bg-background p-3 text-sm"
                  >
                    <CircleCheck
                      className="mt-0.5 size-4 shrink-0 text-success"
                      aria-hidden="true"
                    />
                    <div>
                      <p className="font-medium">{item.name || "Client"}</p>
                      <p className="text-xs text-muted-foreground">
                        {item.message || "Synced"}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            )
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}
