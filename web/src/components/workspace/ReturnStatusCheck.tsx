import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, RefreshCw } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ApiError, api } from "@/lib/api";
import { queryKeys, useClients, useJob } from "@/lib/hooks";
import { useJobStream } from "@/lib/sse";
import {
  isTerminalJobStatus,
  type Client,
  type ReturnStatusYearOption,
} from "@/types";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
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

function eligibleClient(client: Client): boolean {
  return (
    client.enable_income_tax &&
    client.has_it_credential &&
    client.id_type === "PAN"
  );
}

export function ReturnStatusCheck({
  yearOptions,
}: {
  yearOptions: ReturnStatusYearOption[];
}) {
  const queryClient = useQueryClient();
  const clientsQuery = useClients();
  const [year, setYear] = useState("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const finishedJobRef = useRef<string | null>(null);

  const eligibleClients = useMemo(
    () => (clientsQuery.data?.clients ?? []).filter(eligibleClient),
    [clientsQuery.data?.clients],
  );

  useEffect(() => {
    if (yearOptions.length === 0) {
      setYear("");
      return;
    }
    if (!year || !yearOptions.some((option) => option.value === year)) {
      setYear(yearOptions[0].value);
    }
  }, [year, yearOptions]);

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
    void queryClient.invalidateQueries({ queryKey: ["return-status"] });
    void queryClient.invalidateQueries({ queryKey: queryKeys.overview });
  }, [currentJob, jobId, queryClient]);

  const checkMutation = useMutation({
    mutationFn: () =>
      api.checkReturnStatus({ client_ids: selectedIds, year }),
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

  function toggleClient(id: string) {
    setSelectedIds((current) =>
      current.includes(id)
        ? current.filter((entry) => entry !== id)
        : [...current, id],
    );
  }

  const canCheck =
    Boolean(year) && selectedIds.length > 0 && !checkMutation.isPending;
  const logs = currentJob?.logs ?? [];

  return (
    <section
      aria-label="Check return status on the portal"
      className="space-y-4 rounded-md border bg-muted/20 p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">Live portal check</h3>
          <p className="mt-1 text-sm text-muted-foreground">
            Check the latest ITR processing status for selected clients and
            save the result to the table below.
          </p>
        </div>
        <div className="w-full max-w-xs space-y-1">
          <label
            htmlFor="return-status-check-year"
            className="text-xs font-medium text-muted-foreground"
          >
            Assessment year
          </label>
          <Select
            value={year}
            onValueChange={setYear}
            disabled={yearOptions.length === 0}
          >
            <SelectTrigger
              id="return-status-check-year"
              aria-label="Assessment year for live check"
            >
              <SelectValue
                placeholder={
                  yearOptions.length === 0
                    ? "No years available"
                    : "Choose a year"
                }
              />
            </SelectTrigger>
            <SelectContent>
              {yearOptions.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium">Clients</p>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                setSelectedIds(eligibleClients.map((client) => client.id))
              }
              disabled={eligibleClients.length === 0}
            >
              Select all
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setSelectedIds([])}
              disabled={selectedIds.length === 0}
            >
              Clear
            </Button>
          </div>
        </div>
        {clientsQuery.isPending ? (
          <p className="text-sm text-muted-foreground">Loading clients...</p>
        ) : eligibleClients.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No clients with saved Income Tax credentials were found.
          </p>
        ) : (
          <ul className="grid max-h-48 gap-2 overflow-y-auto rounded-md border bg-background p-3 sm:grid-cols-2">
            {eligibleClients.map((client) => {
              const checkboxId = `return-status-client-${client.id}`;
              return (
                <li key={client.id} className="flex items-center gap-2">
                  <input
                    id={checkboxId}
                    type="checkbox"
                    className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    checked={selectedIds.includes(client.id)}
                    onChange={() => toggleClient(client.id)}
                  />
                  <label
                    htmlFor={checkboxId}
                    className="cursor-pointer text-sm font-normal"
                  >
                    <span className="font-medium">{client.name}</span>
                    <span className="ml-2 font-mono text-xs text-muted-foreground">
                      {client.pan}
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {checkMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not start the check</AlertTitle>
          <AlertDescription>
            {errorText(
              checkMutation.error,
              "Something went wrong. Please try again.",
            )}
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="button"
          onClick={() => checkMutation.mutate()}
          disabled={!canCheck}
        >
          <CheckCircle2 aria-hidden="true" />
          {checkMutation.isPending ? "Starting..." : "Check return status"}
        </Button>
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {selectedIds.length}{" "}
          {selectedIds.length === 1 ? "client" : "clients"} selected
        </p>
      </div>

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
              {Math.round(currentJob.progress.percent)}%)
            </span>
            {!isTerminalJobStatus(currentJob.status) ? (
              <span className="text-xs text-muted-foreground">
                {stream.connectionLabel}
              </span>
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
              Refresh
            </Button>
          </div>
          {currentJob.error ? (
            <Alert variant="destructive">
              <AlertTitle>The check ran into a problem</AlertTitle>
              <AlertDescription>{currentJob.error}</AlertDescription>
            </Alert>
          ) : null}
          <ul className="space-y-1 text-sm">
            {currentJob.rows.map((row) => (
              <li
                key={row.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border px-3 py-2"
              >
                <span className="font-medium">{row.name}</span>
                <span className="text-muted-foreground">{row.status}</span>
              </li>
            ))}
          </ul>
          {logs.length > 0 ? (
            <div
              role="log"
              aria-label="Return status check log"
              className="max-h-32 space-y-1 overflow-y-auto rounded border bg-muted/40 p-2 font-mono text-xs"
            >
              {logs.slice(-12).map((line, index) => (
                <div key={`${line.seq}-${index}`} className="break-all">
                  <span className="mr-2 text-muted-foreground">{line.ts}</span>
                  {line.line}
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
