import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, RefreshCw, Square } from "lucide-react";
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
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import { queryKeys, useGstFetchOptions, useJob } from "@/lib/hooks";
import { useJobStream } from "@/lib/sse";
import {
  isTerminalJobStatus,
  type GstFetchBody,
  type GstFetchReportOption,
} from "@/types";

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

export function GstFetchPanel({
  clientId,
  fy,
}: {
  clientId: string;
  fy: string;
}) {
  const queryClient = useQueryClient();
  const optionsQuery = useGstFetchOptions(clientId, fy);
  const options = optionsQuery.data;
  const [selectedCodes, setSelectedCodes] = useState<string[]>([]);
  const [periodChoice, setPeriodChoice] = useState("full");
  const [jobId, setJobId] = useState<string | null>(null);
  const finishedJobRef = useRef<string | null>(null);

  useEffect(() => {
    setSelectedCodes([]);
    setPeriodChoice("full");
    setJobId(null);
    finishedJobRef.current = null;
  }, [clientId, fy]);

  useEffect(() => {
    if (!options) return;
    const available = new Set(
      [...options.returns, ...options.ledgers].map((item) => item.code),
    );
    setSelectedCodes((previous) => {
      const next = previous.filter((code) => available.has(code));
      return next.length === previous.length ? previous : next;
    });
    const fullYearKey = options.full_year?.key ?? "full";
    if (
      periodChoice !== fullYearKey &&
      !options.periods.some((period) => period.key === periodChoice)
    ) {
      setPeriodChoice(fullYearKey);
    }
  }, [options, periodChoice]);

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
    void queryClient.invalidateQueries({ queryKey: ["gst-overview"] });
    void queryClient.invalidateQueries({ queryKey: queryKeys.jobs });
    void queryClient.invalidateQueries({ queryKey: queryKeys.overview });
  }, [currentJob, jobId, queryClient]);

  const fullYearKey = options?.full_year?.key ?? "full";
  const fullYear = periodChoice === fullYearKey;

  const fetchMutation = useMutation({
    mutationFn: () => {
      const body: GstFetchBody = {
        client_id: clientId,
        fy,
        report_codes: selectedCodes,
        full_year: fullYear,
      };
      if (!fullYear) {
        body.period_keys = [periodChoice];
      }
      return api.fetchGst(body);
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
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.jobs }),
        queryClient.invalidateQueries({ queryKey: queryKeys.overview }),
      ]);
    },
  });

  const allReports = useMemo<GstFetchReportOption[]>(
    () => (options ? [...options.returns, ...options.ledgers] : []),
    [options],
  );

  function toggleCode(code: string) {
    setSelectedCodes((current) =>
      current.includes(code)
        ? current.filter((entry) => entry !== code)
        : [...current, code],
    );
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (selectedCodes.length === 0 || !periodChoice) return;
    if (!options?.gst_ready) return;
    fetchMutation.mutate();
  }

  const canFetch =
    Boolean(clientId) &&
    Boolean(fy) &&
    Boolean(options?.gst_ready) &&
    selectedCodes.length > 0 &&
    Boolean(periodChoice) &&
    !fetchMutation.isPending;

  const logs = currentJob?.logs ?? [];
  const percent = currentJob
    ? Math.max(0, Math.min(100, Math.round(currentJob.progress.percent)))
    : 0;

  function renderGroup(
    legend: string,
    items: GstFetchReportOption[],
    emptyText: string,
  ) {
    return (
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">{legend}</legend>
        {items.length === 0 ? (
          <p className="text-sm text-muted-foreground">{emptyText}</p>
        ) : (
          <ul className="grid gap-2 rounded-md border bg-background p-3 sm:grid-cols-2">
            {items.map((item) => {
              const checkboxId = `gst-fetch-report-${item.code}`;
              return (
                <li key={item.code} className="flex items-center gap-2">
                  <input
                    id={checkboxId}
                    type="checkbox"
                    className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    checked={selectedCodes.includes(item.code)}
                    onChange={() => toggleCode(item.code)}
                  />
                  <label
                    htmlFor={checkboxId}
                    className="cursor-pointer text-sm font-normal"
                  >
                    {`${item.display} (${item.code})`}
                  </label>
                </li>
              );
            })}
          </ul>
        )}
      </fieldset>
    );
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Fetch from GST portal</CardTitle>
        <CardDescription>
          Sign in to the GST portal and save returns or ledgers into the client
          folder on this server. The sign-in and download run as a background
          job.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {optionsQuery.isError ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load fetch choices</AlertTitle>
            <AlertDescription className="space-y-2">
              <p>
                {errorText(
                  optionsQuery.error,
                  "Something went wrong. Please try again.",
                )}
              </p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void optionsQuery.refetch()}
              >
                Reload choices
              </Button>
            </AlertDescription>
          </Alert>
        ) : optionsQuery.isPending ? (
          <div className="space-y-2" aria-label="Loading fetch choices">
            <p className="text-sm text-muted-foreground">
              Loading fetch choices...
            </p>
            <Skeleton className="h-10 w-full" />
            <Skeleton className="h-10 w-full" />
          </div>
        ) : options ? (
          <form className="space-y-5" onSubmit={handleSubmit}>
            {!options.gst_ready ? (
              <Alert variant="warning">
                <AlertTitle>No GST sign-in saved</AlertTitle>
                <AlertDescription>
                  This client does not have saved GST credentials. Add the GST
                  username and password under Clients before fetching.
                </AlertDescription>
              </Alert>
            ) : null}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-medium">Reports and ledgers</p>
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setSelectedCodes(allReports.map((item) => item.code))
                  }
                  disabled={allReports.length === 0}
                >
                  Select all reports
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setSelectedCodes([])}
                  disabled={selectedCodes.length === 0}
                >
                  Clear reports
                </Button>
              </div>
            </div>

            {renderGroup(
              "Returns",
              options.returns,
              "No GST returns are available to fetch.",
            )}
            {renderGroup(
              "Ledgers",
              options.ledgers,
              "No GST ledgers are available to fetch.",
            )}

            <div className="max-w-xs space-y-2">
              <Label htmlFor="gst-fetch-period">Period to fetch</Label>
              <Select
                value={periodChoice}
                onValueChange={setPeriodChoice}
                disabled={!options.gst_ready}
              >
                <SelectTrigger
                  id="gst-fetch-period"
                  aria-label="Period to fetch"
                >
                  <SelectValue placeholder="Choose a period" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={fullYearKey}>
                    {options.full_year?.label ?? "Full year (all periods)"}
                  </SelectItem>
                  {options.periods.map((period) => (
                    <SelectItem key={period.key} value={period.key}>
                      {period.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <p className="text-sm text-muted-foreground" aria-live="polite">
              {selectedCodes.length}{" "}
              {selectedCodes.length === 1 ? "report" : "reports"} selected
              {" · "}
              {fullYear
                ? options.full_year?.label ?? "Full year (all periods)"
                : periodChoice}
            </p>

            {fetchMutation.isError ? (
              <Alert variant="destructive">
                <AlertTitle>Could not start the fetch</AlertTitle>
                <AlertDescription>
                  {errorText(
                    fetchMutation.error,
                    "Something went wrong. Please try again.",
                  )}
                </AlertDescription>
              </Alert>
            ) : null}

            <Button type="submit" disabled={!canFetch}>
              <Download aria-hidden="true" />
              {fetchMutation.isPending ? "Starting..." : "Fetch from portal"}
            </Button>
          </form>
        ) : null}

        {jobId && currentJob ? (
          <div className="space-y-3 rounded-md border bg-background p-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={statusVariant(currentJob.status)}>
                {formatStatus(currentJob.status)}
              </Badge>
              <span className="font-mono text-xs text-muted-foreground">
                {currentJob.id}
              </span>
              <span className="text-sm text-muted-foreground">
                {currentJob.progress.done} of {currentJob.progress.total} done (
                {percent}%)
              </span>
              {!isTerminalJobStatus(currentJob.status) ? (
                <span className="text-xs text-muted-foreground">
                  {stream.connectionLabel}
                </span>
              ) : null}
              {currentJob.can_stop ? (
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  disabled={stopMutation.isPending}
                  onClick={() => stopMutation.mutate(currentJob.id)}
                >
                  <Square aria-hidden="true" />
                  {stopMutation.isPending ? "Stopping..." : "Stop fetch"}
                </Button>
              ) : null}
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="ml-auto"
                onClick={() => {
                  void jobQuery.refetch();
                  void stream.refresh();
                }}
              >
                <RefreshCw aria-hidden="true" />
                Refresh job
              </Button>
            </div>
            {currentJob.error ? (
              <Alert variant="destructive">
                <AlertTitle>The fetch ran into a problem</AlertTitle>
                <AlertDescription>{currentJob.error}</AlertDescription>
              </Alert>
            ) : null}
            {stopMutation.isError ? (
              <Alert variant="destructive">
                <AlertTitle>Could not stop the fetch</AlertTitle>
                <AlertDescription>
                  {errorText(stopMutation.error, "Please try again.")}
                </AlertDescription>
              </Alert>
            ) : null}
            <div className="overflow-x-auto rounded-md border">
              <table className="w-full min-w-[360px] text-sm">
                <caption className="sr-only">GST fetch progress</caption>
                <thead>
                  <tr className="border-b bg-muted/50">
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Item
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Status
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {currentJob.rows.map((row) => (
                    <tr key={row.id} className="border-b last:border-0">
                      <td className="px-3 py-2">{row.year_label}</td>
                      <td className="px-3 py-2">
                        {row.status || "Waiting"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {currentJob.rows.length === 0 ? (
                <p className="p-4 text-sm text-muted-foreground">
                  No fetch rows yet.
                </p>
              ) : null}
            </div>
            <div
              role="log"
              aria-label="GST fetch log"
              className="max-h-40 space-y-1 overflow-y-auto rounded border bg-muted/40 p-2 font-mono text-xs"
            >
              {logs.length === 0 ? (
                <p className="font-sans text-sm text-muted-foreground">
                  No log messages yet.
                </p>
              ) : (
                logs.map((line, index) => (
                  <div key={`${line.seq}-${index}`} className="break-all">
                    <span className="mr-2 text-muted-foreground">
                      {line.ts}
                    </span>
                    {line.line}
                  </div>
                ))
              )}
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
