import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ChevronDown, Download, RefreshCw, Square } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import { queryKeys, useClients, useJob, useJobs, useJobsOptions } from "@/lib/hooks";
import { useJobStream } from "@/lib/sse";
import {
  isTerminalJobStatus,
  type Client,
  type Job,
  type JobSummary,
} from "@/types";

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

function progressText(job: {
  progress: { done: number; total: number; percent: number };
}): string {
  const percent = Math.max(0, Math.min(100, Math.round(job.progress.percent)));
  return `${job.progress.done} of ${job.progress.total} done (${percent}%)`;
}

function sourceLabels(client: Client): string[] {
  const labels: string[] = [];
  if (client.enable_income_tax) labels.push("Income Tax");
  if (client.enable_gst) labels.push("GST");
  if (client.enable_tds) labels.push("TDS");
  return labels;
}

function docsSummary(job: JobSummary | Job): string {
  const labels = job.doc_types.map((doc) => doc.label || doc.id).filter(Boolean);
  return labels.length > 0 ? labels.join(", ") : "No document types";
}

function toggleValue(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((entry) => entry !== value) : [...list, value];
}

function YearMultiSelect({
  years,
  selected,
  onChange,
}: {
  years: string[];
  selected: string[];
  onChange: (next: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const selectedOrdered = years.filter((year) => selected.includes(year));
  const allSelected = years.length > 0 && selectedOrdered.length === years.length;
  const summary =
    selectedOrdered.length === 0
      ? "Select years"
      : allSelected
        ? `All years (${years.length})`
        : selectedOrdered.length === 1
          ? selectedOrdered[0]
          : `${selectedOrdered.length} years selected`;

  useEffect(() => {
    if (!open) return;
    function handlePointerDown(event: MouseEvent) {
      if (
        event.target instanceof Node &&
        containerRef.current?.contains(event.target)
      ) {
        return;
      }
      setOpen(false);
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    }
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  function toggleYear(year: string) {
    const next = selected.includes(year)
      ? selected.filter((entry) => entry !== year)
      : [...selected, year];
    onChange(years.filter((entry) => next.includes(entry)));
  }

  return (
    <div className="relative" ref={containerRef}>
      <Label htmlFor="downloads-years-trigger" className="text-sm font-medium">
        Years
      </Label>
      <Button
        id="downloads-years-trigger"
        ref={triggerRef}
        type="button"
        variant="outline"
        className="mt-2 w-full justify-between px-3 font-normal"
        aria-label={`Select years (${summary})`}
        aria-expanded={open}
        aria-controls="downloads-years-panel"
        onClick={() => setOpen((value) => !value)}
      >
        <span className="truncate">{summary}</span>
        <ChevronDown
          aria-hidden="true"
          className={`transition-transform duration-150 ${open ? "rotate-180" : ""}`}
        />
      </Button>
      {open ? (
        <div
          id="downloads-years-panel"
          role="group"
          aria-label="Choose years"
          className="absolute left-0 right-0 z-30 mt-1 rounded-md border border-border bg-popover p-2 shadow-lg"
        >
          <div className="mb-2 flex items-center justify-between gap-2 border-b border-border/70 pb-2">
            <button
              type="button"
              className="rounded px-2 py-1 text-xs font-medium text-primary hover:bg-muted"
              onClick={() => onChange([...years])}
            >
              All
            </button>
            <button
              type="button"
              className="rounded px-2 py-1 text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
              onClick={() => onChange([])}
            >
              None
            </button>
          </div>
          <ul className="max-h-60 space-y-1 overflow-y-auto">
            {years.map((year) => {
              const checkboxId = `download-year-${year}`;
              return (
                <li key={year} className="flex items-center gap-2 rounded px-1 py-1 hover:bg-muted/50">
                  <input
                    id={checkboxId}
                    type="checkbox"
                    className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    checked={selected.includes(year)}
                    onChange={() => toggleYear(year)}
                  />
                  <Label htmlFor={checkboxId} className="cursor-pointer font-normal">
                    {year}
                  </Label>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export type TaxWorkspaceType = "income-tax" | "gst" | "tds";

interface DownloadsWorkspaceProps {
  /** Limit the document types and recent jobs to this tax workspace. */
  allowedDocTypes?: string[];
  presetDocType?: string;
  /** Show clients that have usable credentials for this tax type. */
  taxType?: TaxWorkspaceType;
}

function clientMatchesTaxType(client: Client, taxType: TaxWorkspaceType): boolean {
  if (taxType === "income-tax") {
    return (
      client.enable_income_tax &&
      client.has_it_credential &&
      client.id_type === "PAN"
    );
  }
  if (taxType === "gst") {
    return (
      client.enable_gst &&
      client.has_gst_credential &&
      Boolean(client.gst_username)
    );
  }
  return (
    client.enable_tds &&
    client.has_tds_credential &&
    Boolean(client.tds_username)
  );
}

export function DownloadsWorkspace({
  allowedDocTypes,
  presetDocType = "",
  taxType,
}: DownloadsWorkspaceProps) {
  const queryClient = useQueryClient();
  const presetAppliedRef = useRef(false);
  const optionsQuery = useJobsOptions();
  const clientsQuery = useClients();
  const jobsQuery = useJobs();

  const [clientSearch, setClientSearch] = useState("");
  const [selectedClientIds, setSelectedClientIds] = useState<string[]>([]);
  const [selectedYears, setSelectedYears] = useState<string[]>([]);
  const [selectedDocTypes, setSelectedDocTypes] = useState<string[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);

  const options = optionsQuery.data;
  const allClients = clientsQuery.data?.clients ?? [];
  const clients = useMemo(
    () =>
      taxType
        ? allClients.filter((client) => clientMatchesTaxType(client, taxType))
        : allClients,
    [allClients, taxType],
  );
  const jobs = useMemo(() => {
    const all = jobsQuery.data?.jobs ?? [];
    if (!allowedDocTypes) return all;
    const allowed = new Set(allowedDocTypes);
    return all.filter((job) => job.doc_types.some((doc) => allowed.has(doc.id)));
  }, [allowedDocTypes, jobsQuery.data?.jobs]);
  const visibleDocTypes = useMemo(() => {
    const all = options?.doc_types ?? [];
    if (!allowedDocTypes) return all;
    const allowed = new Set(allowedDocTypes);
    return all.filter((doc) => allowed.has(doc.id));
  }, [allowedDocTypes, options?.doc_types]);

  // Quick links from workspace pages preselect a document type once.
  useEffect(() => {
    if (presetAppliedRef.current || !options) return;
    if (
      presetDocType &&
      visibleDocTypes.some((doc) => doc.id === presetDocType)
    ) {
      setSelectedDocTypes([presetDocType]);
    }
    presetAppliedRef.current = true;
  }, [presetDocType, visibleDocTypes]);

  // Auto-select the newest queued/running job when the list first loads.
  useEffect(() => {
    if (selectedJobId !== null || jobs.length === 0) return;
    const active = jobs.find(
      (job) => job.status === "queued" || job.status === "running",
    );
    setSelectedJobId((active ?? jobs[0]).id);
  }, [jobs, selectedJobId]);

  const jobQuery = useJob(selectedJobId);
  const currentJob = jobQuery.data?.job;
  const streamEnabled =
    Boolean(selectedJobId) && (!currentJob || !isTerminalJobStatus(currentJob.status));
  const stream = useJobStream(selectedJobId, streamEnabled);

  const createMutation = useMutation({
    mutationFn: () =>
      api.createJob({
        client_ids: selectedClientIds,
        years: selectedYears,
        doc_types: selectedDocTypes,
      }),
    onSuccess: async ({ job }) => {
      queryClient.setQueryData(queryKeys.job(job.id), { job });
      setSelectedJobId(job.id);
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

  const visibleClients = useMemo(() => {
    const needle = clientSearch.trim().toLowerCase();
    if (!needle) return clients;
    return clients.filter((client) =>
      [client.name, client.pan].some((value) => value.toLowerCase().includes(needle)),
    );
  }, [clients, clientSearch]);

  const logPaneRef = useRef<HTMLDivElement>(null);
  const nearBottomRef = useRef(true);
  const logs = currentJob?.logs ?? [];

  useEffect(() => {
    const pane = logPaneRef.current;
    if (pane && nearBottomRef.current) {
      pane.scrollTop = pane.scrollHeight;
    }
  }, [logs.length, logs[logs.length - 1]?.seq]);

  function handleLogScroll() {
    const pane = logPaneRef.current;
    if (!pane) return;
    nearBottomRef.current =
      pane.scrollHeight - pane.scrollTop - pane.clientHeight < 80;
  }

  const canStart =
    selectedClientIds.length > 0 &&
    selectedYears.length > 0 &&
    selectedDocTypes.length > 0 &&
    !createMutation.isPending;

  const percent = currentJob
    ? Math.max(0, Math.min(100, Math.round(currentJob.progress.percent)))
    : 0;

  return (
    <div className="space-y-6">
      {options?.gate_busy ? (
        <Alert variant="warning">
          <AlertTriangle aria-hidden="true" />
          <AlertTitle>Downloads are busy right now</AlertTitle>
          <AlertDescription>
            {options.gate_message ? <p>{options.gate_message}</p> : null}
            <p>
              You can still start your job — it will wait in the queue until
              the current downloads finish.
            </p>
          </AlertDescription>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Start a new download</CardTitle>
          <CardDescription>
            Choose at least one client, one year and one document type.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {optionsQuery.isError || clientsQuery.isError ? (
            <Alert variant="destructive" className="mb-4">
              <AlertTitle>Could not load the download choices</AlertTitle>
              <AlertDescription>
                {errorText(
                  optionsQuery.error ?? clientsQuery.error,
                  "Something went wrong. Please try again.",
                )}{" "}
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="ml-2"
                  onClick={() => {
                    void optionsQuery.refetch();
                    void clientsQuery.refetch();
                  }}
                >
                  Try again
                </Button>
              </AlertDescription>
            </Alert>
          ) : null}

          <form
            className="space-y-5"
            onSubmit={(event) => {
              event.preventDefault();
              if (canStart) createMutation.mutate();
            }}
          >
            <fieldset className="space-y-3">
              <legend className="text-sm font-medium">Clients</legend>
              <div className="flex flex-wrap items-end gap-2">
                <div className="min-w-52 flex-1 space-y-2">
                  <Label htmlFor="downloads-client-search">Search clients</Label>
                  <Input
                    id="downloads-client-search"
                    type="search"
                    value={clientSearch}
                    onChange={(e) => setClientSearch(e.target.value)}
                    placeholder="Search by name or PAN"
                  />
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setSelectedClientIds(visibleClients.map((client) => client.id))
                  }
                >
                  Select all
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setSelectedClientIds([])}
                >
                  Clear
                </Button>
              </div>

              {clientsQuery.isPending ? (
                <div className="space-y-2" aria-label="Loading clients">
                  <Skeleton className="h-9 w-full" />
                  <Skeleton className="h-9 w-full" />
                </div>
              ) : clients.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  {allClients.length === 0 ? (
                    <>
                      No clients found. Add a client first on the{" "}
                      <Link to="/clients" className="underline underline-offset-4">
                        Clients page
                      </Link>
                      .
                    </>
                  ) : (
                    "No clients with saved credentials for this tax type were found. Check the client's sign-in details in Clients."
                  )}
                </p>
              ) : visibleClients.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No clients match your search.
                </p>
              ) : (
                <ul className="max-h-72 divide-y overflow-y-auto rounded-md border">
                  {visibleClients.map((client) => {
                    const checkboxId = `download-client-${client.id}`;
                    return (
                      <li key={client.id} className="px-3 py-2">
                        <div className="flex items-start gap-2">
                          <input
                            id={checkboxId}
                            type="checkbox"
                            className="mt-0.5 size-4 shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            checked={selectedClientIds.includes(client.id)}
                            onChange={() =>
                              setSelectedClientIds((prev) =>
                                toggleValue(prev, client.id),
                              )
                            }
                          />
                          <Label
                            htmlFor={checkboxId}
                            className="flex cursor-pointer flex-wrap items-center gap-x-2 gap-y-1 font-normal"
                          >
                            <span className="font-medium">{client.name}</span>
                            <span className="font-mono text-xs text-muted-foreground">
                              {client.pan}
                            </span>
                            {sourceLabels(client).map((label) => (
                              <Badge key={label} variant="secondary">
                                {label}
                              </Badge>
                            ))}
                            {client.credential_invalid ? (
                              <Badge variant="warning">Check sign-in details</Badge>
                            ) : null}
                          </Label>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </fieldset>

            <div className="grid gap-5 sm:grid-cols-2">
              <fieldset className="space-y-2">
                <legend className="sr-only">Years</legend>
                {optionsQuery.isPending ? (
                  <Skeleton className="h-9 w-full" />
                ) : (options?.years ?? []).length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No years are available from the server yet.
                  </p>
                ) : (
                  <YearMultiSelect
                    years={options?.years ?? []}
                    selected={selectedYears}
                    onChange={setSelectedYears}
                  />
                )}
              </fieldset>

              <fieldset className="space-y-2">
                <legend className="text-sm font-medium">Document types</legend>
                {optionsQuery.isPending ? (
                  <Skeleton className="h-9 w-full" />
                ) : visibleDocTypes.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No document types are available for this section yet.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {visibleDocTypes.map((docType) => {
                      const checkboxId = `download-doc-${docType.id}`;
                      return (
                        <li key={docType.id} className="flex items-center gap-2">
                          <input
                            id={checkboxId}
                            type="checkbox"
                            className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            checked={selectedDocTypes.includes(docType.id)}
                            onChange={() =>
                              setSelectedDocTypes((prev) =>
                                toggleValue(prev, docType.id),
                              )
                            }
                          />
                          <Label htmlFor={checkboxId} className="cursor-pointer font-normal">
                            {docType.label}
                          </Label>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </fieldset>
            </div>

            <div className="space-y-1 text-sm">
              <p className="text-muted-foreground">
                Files are saved on the server in this folder:
              </p>
              <p className="break-all font-mono text-sm">
                {options?.output_dir || "The server folder will be shown here."}
              </p>
              <p className="text-xs text-muted-foreground">
                Downloaded files stay on this server in the folder above. They
                are not saved in this browser.
              </p>
            </div>

            <p className="text-sm text-muted-foreground" aria-live="polite">
              {selectedClientIds.length}{" "}
              {selectedClientIds.length === 1 ? "client" : "clients"} selected
              {" · "}
              {selectedYears.length}{" "}
              {selectedYears.length === 1 ? "year" : "years"} selected
              {" · "}
              {selectedDocTypes.length} document{" "}
              {selectedDocTypes.length === 1 ? "type" : "types"} selected
            </p>

            {createMutation.isError ? (
              <Alert variant="destructive">
                <AlertTitle>Could not start the download</AlertTitle>
                <AlertDescription>
                  {errorText(
                    createMutation.error,
                    "Something went wrong. Please try again.",
                  )}
                </AlertDescription>
              </Alert>
            ) : null}

            <Button type="submit" disabled={!canStart}>
              <Download aria-hidden="true" />
              {createMutation.isPending ? "Starting…" : "Start downloads"}
            </Button>
          </form>
        </CardContent>
      </Card>

      {selectedJobId ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="text-base">Job details</CardTitle>
              {currentJob ? (
                <Badge variant={statusVariant(currentJob.status)}>
                  {formatStatus(currentJob.status)}
                </Badge>
              ) : null}
              <span className="font-mono text-xs text-muted-foreground">
                {selectedJobId}
              </span>
            </div>
            <CardDescription>
              {currentJob?.message || "Waiting for the latest job update."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {jobQuery.isPending ? (
              <div className="space-y-2" aria-label="Loading job">
                <p className="text-sm text-muted-foreground">Loading job…</p>
                <Skeleton className="h-24 w-full" />
              </div>
            ) : jobQuery.isError && !currentJob ? (
              <Alert variant="destructive">
                <AlertTitle>Could not load this job</AlertTitle>
                <AlertDescription className="space-y-2">
                  <p>
                    {errorText(jobQuery.error, "Something went wrong. Please try again.")}
                  </p>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void jobQuery.refetch()}
                  >
                    Try again
                  </Button>
                </AlertDescription>
              </Alert>
            ) : currentJob ? (
              <>
                {currentJob.error ? (
                  <Alert variant="destructive">
                    <AlertTitle>This job ran into a problem</AlertTitle>
                    <AlertDescription>{currentJob.error}</AlertDescription>
                  </Alert>
                ) : null}

                <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
                  <span>
                    Progress: <span className="font-medium">{progressText(currentJob)}</span>
                  </span>
                  {currentJob.queue_position !== null ? (
                    <span>
                      Queue position:{" "}
                      <span className="font-medium">{currentJob.queue_position}</span>
                    </span>
                  ) : null}
                  <span>
                    Connection:{" "}
                    <span className="font-medium">
                      {isTerminalJobStatus(currentJob.status)
                        ? "Finished"
                        : stream.connectionLabel}
                    </span>
                  </span>
                  <span className="text-muted-foreground">
                    {currentJob.client_count}{" "}
                    {currentJob.client_count === 1 ? "client" : "clients"}
                    {" · "}
                    {currentJob.year_labels.join(", ") || "No years"}
                    {" · "}
                    {docsSummary(currentJob)}
                  </span>
                </div>

                <div
                  role="progressbar"
                  aria-label="Download progress"
                  aria-valuenow={percent}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="h-3 w-full overflow-hidden rounded-full bg-secondary"
                >
                  <div
                    className="h-full rounded-full bg-primary transition-[width] duration-300"
                    style={{ width: `${percent}%` }}
                  />
                </div>

                <div className="flex flex-wrap gap-2">
                  {currentJob.can_stop ? (
                    <Button
                      type="button"
                      variant="destructive"
                      disabled={stopMutation.isPending}
                      onClick={() => stopMutation.mutate(currentJob.id)}
                    >
                      <Square aria-hidden="true" />
                      {stopMutation.isPending ? "Stopping…" : "Stop job"}
                    </Button>
                  ) : null}
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => {
                      void stream.refresh();
                      void jobQuery.refetch();
                      void jobsQuery.refetch();
                    }}
                  >
                    <RefreshCw aria-hidden="true" />
                    Refresh
                  </Button>
                  {!isTerminalJobStatus(currentJob.status) &&
                  stream.connectionLabel === "Offline" ? (
                    <span className="self-center text-sm text-muted-foreground">
                      The live connection is down. We are retrying — press
                      Refresh if it stays offline.
                    </span>
                  ) : null}
                </div>

                {stopMutation.isError ? (
                  <Alert variant="destructive">
                    <AlertTitle>Could not stop the job</AlertTitle>
                    <AlertDescription>
                      {errorText(stopMutation.error, "Please try again.")}
                    </AlertDescription>
                  </Alert>
                ) : null}

                <div className="overflow-x-auto rounded-md border">
                  <table className="w-full min-w-[420px] text-sm">
                    <caption className="sr-only">Download results by client and year</caption>
                    <thead>
                      <tr className="border-b bg-muted/50">
                        <th scope="col" className="px-3 py-2 text-left font-medium">
                          Client
                        </th>
                        <th scope="col" className="px-3 py-2 text-left font-medium">
                          Year
                        </th>
                        <th scope="col" className="px-3 py-2 text-left font-medium">
                          Status
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {currentJob.rows.map((row) => (
                        <tr key={row.id} className="border-b last:border-0">
                          <td className="px-3 py-2">{row.name}</td>
                          <td className="px-3 py-2">{row.year_label}</td>
                          <td className="px-3 py-2">{formatStatus(row.status)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {currentJob.rows.length === 0 ? (
                    <p className="p-4 text-sm text-muted-foreground">
                      No client rows yet.
                    </p>
                  ) : null}
                </div>

                <div className="space-y-2">
                  <h3 className="text-sm font-medium">Live log</h3>
                  <div
                    ref={logPaneRef}
                    role="log"
                    aria-label="Job log"
                    tabIndex={0}
                    onScroll={handleLogScroll}
                    className="max-h-64 space-y-1 overflow-y-auto rounded-md border bg-muted/40 p-3 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {logs.length === 0 ? (
                      <p className="font-sans text-sm text-muted-foreground">
                        No log messages yet.
                      </p>
                    ) : (
                      logs.map((line, index) => (
                        <div key={`${line.seq}-${index}`} className="flex gap-2">
                          <span className="shrink-0 text-muted-foreground">
                            {line.ts}
                          </span>
                          <span className="break-all">{line.line}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent jobs</CardTitle>
          <CardDescription>
            Select a job to see its client rows and live log.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {jobsQuery.isPending ? (
            <div className="space-y-2" aria-label="Loading jobs">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          ) : jobsQuery.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load recent jobs</AlertTitle>
              <AlertDescription className="space-y-2">
                <p>
                  {errorText(jobsQuery.error, "Something went wrong. Please try again.")}
                </p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void jobsQuery.refetch()}
                >
                  Try again
                </Button>
              </AlertDescription>
            </Alert>
          ) : jobs.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No jobs yet. Start your first download above and it will appear
              here.
            </p>
          ) : (
            <ul className="space-y-2">
              {jobs.map((job) => (
                <li key={job.id}>
                  <button
                    type="button"
                    aria-label={`View job ${job.id}`}
                    aria-pressed={selectedJobId === job.id}
                    onClick={() => setSelectedJobId(job.id)}
                    className="w-full rounded-md border bg-background px-3 py-2 text-left transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span className="flex flex-wrap items-center gap-2">
                      <Badge variant={statusVariant(job.status)}>
                        {formatStatus(job.status)}
                      </Badge>
                      <span className="font-mono text-xs text-muted-foreground">
                        {job.created_at}
                      </span>
                      <span className="text-sm">
                        {job.client_count}{" "}
                        {job.client_count === 1 ? "client" : "clients"}
                      </span>
                      <span className="ml-auto text-sm text-muted-foreground">
                        {progressText(job)}
                      </span>
                    </span>
                    <span className="mt-1 block text-sm text-muted-foreground">
                      {job.year_labels.join(", ") || "No years"} ·{" "}
                      {docsSummary(job)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
