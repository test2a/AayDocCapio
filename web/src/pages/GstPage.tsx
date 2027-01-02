import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Download, Eye, RefreshCw, X } from "lucide-react";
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
import {
  ApiError,
  gstFileDownloadUrl,
  gstReportDownloadUrl,
} from "@/lib/api";
import {
  useClients,
  useGstOverview,
  useGstPreview,
  useGstPreviewYear,
} from "@/lib/hooks";
import type { GstFile, GstPreviewTable, GstReturnRecord } from "@/types";
import { DownloadsWorkspace } from "@/components/workspace/DownloadsWorkspace";
import { DocumentsWorkspace } from "@/components/workspace/DocumentsWorkspace";
import { GstFetchPanel } from "@/components/workspace/GstFetchPanel";
import { TaxWorkspaceTabs } from "@/components/workspace/TaxWorkspaceTabs";
import { useWorkspaceTab } from "@/lib/workspace-tabs";

type TabId =
  | "returns"
  | "ledgers"
  | "reconciliation"
  | "downloads"
  | "documents";

const TAB_IDS: TabId[] = [
  "returns",
  "ledgers",
  "reconciliation",
  "downloads",
  "documents",
];

const TABS: { id: TabId; label: string }[] = [
  { id: "returns", label: "Returns" },
  { id: "ledgers", label: "Ledgers" },
  { id: "reconciliation", label: "Reconciliation" },
  { id: "downloads", label: "Downloads" },
  { id: "documents", label: "Documents" },
];

const GST_DOC_TYPES = ["gst_proceedings"];

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function statusVariant(
  status: string,
): "success" | "warning" | "destructive" | "secondary" {
  const value = status.trim().toLowerCase();
  if (!value) return "secondary";
  if (value.includes("fail") || value.includes("error")) return "destructive";
  if (
    value.includes("not ") ||
    value.includes("pending") ||
    value.includes("missing") ||
    value.includes("waiting")
  ) {
    return "warning";
  }
  if (
    value.includes("filed") ||
    value.includes("downloaded") ||
    value.includes("fetched") ||
    value.includes("completed") ||
    value.includes("available")
  ) {
    return "success";
  }
  return "secondary";
}

function formatCell(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (
    typeof value === "string" ||
    typeof value === "number" ||
    typeof value === "boolean"
  ) {
    return String(value);
  }
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function FileLinks({
  clientId,
  files,
  contextLabel,
}: {
  clientId: string;
  files: GstFile[];
  contextLabel: string;
}) {
  if (files.length === 0) {
    return <span className="text-xs text-muted-foreground">No files</span>;
  }
  return (
    <ul className="space-y-1">
      {files.map((file) => (
        <li key={file.rel_path}>
          <a
            href={gstFileDownloadUrl(clientId, file.rel_path)}
            download
            aria-label={`Download ${file.name} for ${contextLabel}`}
            className="inline-flex items-center gap-1 text-sm font-medium text-primary underline underline-offset-4 hover:no-underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Download className="size-3.5 shrink-0" aria-hidden="true" />
            <span className="break-all">{file.name}</span>
            {file.size_label ? (
              <span className="text-xs font-normal text-muted-foreground">
                ({file.size_label})
              </span>
            ) : null}
          </a>
        </li>
      ))}
    </ul>
  );
}

function PreviewTables({ tables }: { tables: GstPreviewTable[] }) {
  return (
    <>
      {tables.map((table, tableIndex) => (
        <div key={`${table.name}-${tableIndex}`} className="space-y-2">
          <h4 className="text-sm font-medium">{table.name}</h4>
          <div className="overflow-x-auto rounded-md border">
            <table className="w-full text-sm">
              <caption className="sr-only">
                Preview table: {table.name}
              </caption>
              <thead>
                <tr className="border-b bg-muted/50">
                  {table.headers.map((header) => (
                    <th
                      key={header}
                      scope="col"
                      className="whitespace-nowrap px-3 py-2 text-left font-medium"
                    >
                      {header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {table.rows.slice(0, 50).map((row, rowIndex) => (
                  <tr key={rowIndex} className="border-b last:border-0">
                    {table.headers.map((header) => (
                      <td
                        key={header}
                        className="whitespace-nowrap px-3 py-2"
                      >
                        {formatCell(row[header])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {table.rows.length > 50 ? (
            <p className="text-xs text-muted-foreground">
              Showing the first 50 of {table.rows.length} rows.
            </p>
          ) : null}
        </div>
      ))}
    </>
  );
}

export function GstPage() {
  const queryClient = useQueryClient();
  const clientsQuery = useClients();
  const clients = clientsQuery.data?.clients ?? [];

  const [clientId, setClientId] = useState("");
  const [fy, setFy] = useState("");
  const { activeTab, selectTab, docType } = useWorkspaceTab(TAB_IDS, "returns");
  const [previewTarget, setPreviewTarget] = useState<GstReturnRecord | null>(null);
  const [yearReportCode, setYearReportCode] = useState("");
  const [yearPreviewTarget, setYearPreviewTarget] = useState<{
    report_code: string;
    report_title: string;
    gstin: string;
  } | null>(null);

  useEffect(() => {
    if (!clientId && clients.length > 0) {
      setClientId(clients[0].id);
    }
  }, [clients, clientId]);

  const overviewQuery = useGstOverview(clientId || null, fy);
  const overview = overviewQuery.data;
  const returns = overview?.returns ?? [];
  const ledgers = overview?.ledgers ?? [];
  const reports = overview?.reports ?? [];
  const fyChoices = overview?.fy_choices ?? [];
  const effectiveFy = fy || overview?.fy || fyChoices[0] || "";

  const yearReportChoices: {
    code: string;
    title: string;
    gstin: string;
  }[] = [];
  const seenYearReports = new Set<string>();
  for (const record of returns) {
    if (!record.report_code || seenYearReports.has(record.report_code)) {
      continue;
    }
    seenYearReports.add(record.report_code);
    yearReportChoices.push({
      code: record.report_code,
      title: record.report_title || record.report_code,
      gstin: record.gstin,
    });
  }

  useEffect(() => {
    const codes: string[] = [];
    for (const record of returns) {
      if (record.report_code && !codes.includes(record.report_code)) {
        codes.push(record.report_code);
      }
    }
    if (codes.length === 0) {
      setYearReportCode("");
    } else if (!codes.includes(yearReportCode)) {
      setYearReportCode(codes[0]);
    }
  }, [returns, yearReportCode]);

  const previewQuery = useGstPreview(Boolean(clientId && previewTarget), {
    clientId: clientId || "",
    reportCode: previewTarget?.report_code ?? "",
    period: previewTarget?.period_key ?? "",
    gstin: previewTarget?.gstin ?? "",
    fy: previewTarget?.fy_key || effectiveFy,
  });
  const previewTables = previewQuery.data?.tables ?? [];

  const yearPreviewQuery = useGstPreviewYear(
    Boolean(clientId && effectiveFy && yearPreviewTarget),
    {
      clientId: clientId || "",
      reportCode: yearPreviewTarget?.report_code ?? "",
      fy: effectiveFy,
      gstin: yearPreviewTarget?.gstin || undefined,
    },
  );
  const yearPreviewTables = yearPreviewQuery.data?.tables ?? [];

  function refreshOverview() {
    void queryClient.invalidateQueries({ queryKey: ["gst-overview"] });
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">GST</h1>
          <p className="text-sm text-muted-foreground">
            Review GST returns and ledgers, preview return files, download GST
            documents and browse saved files for a client.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline">
            <Link to="/gst/proceedings">Open GST Notices &amp; Orders</Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/gst?tab=downloads&docType=gst_proceedings">
              <Download aria-hidden="true" />
              Download GST documents
            </Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/gst?tab=documents">Browse saved documents</Link>
          </Button>
        </div>
      </div>

      <TaxWorkspaceTabs
        tabs={TABS}
        active={activeTab}
        onChange={(id) => selectTab(id as TabId)}
        ariaLabel="GST sections"
      />

      {activeTab === "downloads" ? (
        <DownloadsWorkspace
          allowedDocTypes={GST_DOC_TYPES}
          presetDocType={docType}
          taxType="gst"
        />
      ) : activeTab === "documents" ? (
        <DocumentsWorkspace downloadsHref="/gst?tab=downloads" />
      ) : clientsQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading clients">
          <p className="text-sm text-muted-foreground">Loading clients...</p>
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : clientsQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load clients</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {errorText(
                clientsQuery.error,
                "Something went wrong. Please try again.",
              )}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void clientsQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : clients.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">No clients yet</CardTitle>
            <CardDescription>
              Add a client first, then come back here to see GST returns,
              ledgers and reconciliation reports.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button asChild>
              <Link to="/clients">Open Clients</Link>
            </Button>
          </CardContent>
        </Card>
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Choose a client and year</CardTitle>
              <CardDescription>
                Files stay in the server download folder. Downloading sends a
                copy to this device.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="gst-client">Client</Label>
                <Select
                  value={clientId}
                  onValueChange={(value) => {
                    setClientId(value);
                    setFy("");
                    setPreviewTarget(null);
                    setYearPreviewTarget(null);
                    setYearReportCode("");
                  }}
                >
                  <SelectTrigger id="gst-client" aria-label="Client">
                    <SelectValue placeholder="Choose a client" />
                  </SelectTrigger>
                  <SelectContent>
                    {clients.map((client) => (
                      <SelectItem key={client.id} value={client.id}>
                        {client.name}
                        {client.pan ? ` (${client.pan})` : ""}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="gst-fy">Financial year</Label>
                <Select
                  value={effectiveFy}
                  onValueChange={(value) => {
                    setFy(value);
                    setPreviewTarget(null);
                    setYearPreviewTarget(null);
                    setYearReportCode("");
                  }}
                  disabled={overviewQuery.isPending || fyChoices.length === 0}
                >
                  <SelectTrigger id="gst-fy" aria-label="Financial year">
                    <SelectValue
                      placeholder={
                        overviewQuery.isPending
                          ? "Loading years..."
                          : fyChoices.length === 0
                            ? "No years available"
                            : "Choose a year"
                      }
                    />
                  </SelectTrigger>
                  <SelectContent>
                    {fyChoices.map((choice) => (
                      <SelectItem key={choice} value={choice}>
                        {choice}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </CardContent>
          </Card>

          {overviewQuery.isPending ? (
            <div className="space-y-3" aria-label="Loading GST data">
              <p className="text-sm text-muted-foreground">Loading GST data...</p>
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : overviewQuery.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load GST data</AlertTitle>
              <AlertDescription className="space-y-2">
                <p>
                  {errorText(
                    overviewQuery.error,
                    "Something went wrong. Please try again.",
                  )}
                </p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void overviewQuery.refetch()}
                >
                  Try again
                </Button>
              </AlertDescription>
            </Alert>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-end gap-3">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={refreshOverview}
                  disabled={overviewQuery.isFetching}
                >
                  <RefreshCw aria-hidden="true" />
                  {overviewQuery.isFetching ? "Refreshing..." : "Refresh"}
                </Button>
              </div>

              {(activeTab === "returns" || activeTab === "ledgers") &&
              clientId &&
              effectiveFy ? (
                <GstFetchPanel clientId={clientId} fy={effectiveFy} />
              ) : null}

              {activeTab === "returns" ? (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">Returns</CardTitle>
                    <CardDescription>
                      GST returns stored for this client and year. Download a
                      file to keep a copy on this device.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {returns.length > 0 && effectiveFy ? (
                      yearReportChoices.length === 0 ? (
                        <p className="text-sm text-muted-foreground">
                          No full-year report is available for these returns.
                        </p>
                      ) : (
                        <div className="flex flex-wrap items-end gap-3 rounded-md border p-3">
                          <div className="space-y-2">
                            <Label htmlFor="gst-full-year-report">
                              Full-year report
                            </Label>
                            <Select
                              value={yearReportCode || yearReportChoices[0].code}
                              onValueChange={(value) =>
                                setYearReportCode(value)
                              }
                            >
                              <SelectTrigger
                                id="gst-full-year-report"
                                aria-label="Full-year report"
                                className="w-[18rem]"
                              >
                                <SelectValue placeholder="Choose a report" />
                              </SelectTrigger>
                              <SelectContent>
                                {yearReportChoices.map((choice) => (
                                  <SelectItem
                                    key={choice.code}
                                    value={choice.code}
                                  >
                                    {choice.code}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </div>
                          <Button
                            type="button"
                            variant="outline"
                            onClick={() => {
                              const target =
                                yearReportChoices.find(
                                  (choice) => choice.code === yearReportCode,
                                ) ?? yearReportChoices[0];
                              if (target) {
                                setYearPreviewTarget({
                                  report_code: target.code,
                                  report_title: target.title,
                                  gstin: target.gstin,
                                });
                              }
                            }}
                          >
                            <Eye aria-hidden="true" />
                            Preview full year
                          </Button>
                        </div>
                      )
                    ) : null}

                    {returns.length === 0 ? (
                      <p className="text-sm text-muted-foreground">
                        No GST returns are stored for this client yet.
                      </p>
                    ) : (
                      <div className="overflow-x-auto rounded-md border">
                        <table className="w-full min-w-[56rem] text-sm">
                          <caption className="sr-only">
                            GST returns stored for this client
                          </caption>
                          <thead>
                            <tr className="border-b bg-muted/50">
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Report
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Period
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                GSTIN
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Status
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Filed/ARN
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Files
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Preview
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {returns.map((record) => {
                              const title = record.report_title || record.report_code;
                              const period =
                                record.period_label || record.period_key;
                              const selected =
                                previewTarget !== null &&
                                previewTarget.report_code === record.report_code &&
                                previewTarget.gstin === record.gstin &&
                                previewTarget.period_key === record.period_key;
                              return (
                                <tr
                                  key={`${record.report_code}-${record.gstin}-${record.period_key}`}
                                  className="border-b align-top last:border-0"
                                >
                                  <td className="px-3 py-2 font-medium">{title}</td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    {period}
                                  </td>
                                  <td className="whitespace-nowrap px-3 py-2 font-mono text-xs">
                                    {record.gstin}
                                  </td>
                                  <td className="px-3 py-2">
                                    <Badge variant={statusVariant(record.status)}>
                                      {record.status || "Unknown"}
                                    </Badge>
                                  </td>
                                  <td className="px-3 py-2">
                                    <span className="block">
                                      {record.filed_on || "Not filed"}
                                    </span>
                                    {record.arn ? (
                                      <span className="block font-mono text-xs text-muted-foreground">
                                        ARN: {record.arn}
                                      </span>
                                    ) : null}
                                  </td>
                                  <td className="px-3 py-2">
                                    <FileLinks
                                      clientId={clientId}
                                      files={record.files}
                                      contextLabel={`${title} ${period}`}
                                    />
                                  </td>
                                  <td className="px-3 py-2">
                                    {record.files.length > 0 ? (
                                      <Button
                                        type="button"
                                        variant="outline"
                                        size="sm"
                                        aria-pressed={selected}
                                        aria-label={`Preview ${title} for ${period}`}
                                        onClick={() => setPreviewTarget(record)}
                                      >
                                        <Eye aria-hidden="true" />
                                        Preview
                                      </Button>
                                    ) : (
                                      <span className="text-xs text-muted-foreground">
                                        No files to preview
                                      </span>
                                    )}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}

                    {previewTarget ? (
                      <section
                        aria-label="Return preview"
                        className="space-y-3 rounded-md border p-4"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <h3 className="text-sm font-medium">
                              Preview:{" "}
                              {previewTarget.report_title ||
                                previewTarget.report_code}
                            </h3>
                            <p className="text-xs text-muted-foreground">
                              {previewTarget.period_label ||
                                previewTarget.period_key}{" "}
                              · {previewTarget.gstin}
                            </p>
                          </div>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => setPreviewTarget(null)}
                          >
                            <X aria-hidden="true" />
                            Close preview
                          </Button>
                        </div>

                        {previewQuery.isPending ? (
                          <div className="space-y-2" aria-label="Loading preview">
                            <p className="text-sm text-muted-foreground">
                              Loading preview...
                            </p>
                            <Skeleton className="h-16 w-full" />
                          </div>
                        ) : previewQuery.isError ? (
                          <Alert variant="destructive">
                            <AlertTitle>Could not load the preview</AlertTitle>
                            <AlertDescription className="space-y-2">
                              <p>
                                {errorText(
                                  previewQuery.error,
                                  "Something went wrong. Please try again.",
                                )}
                              </p>
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                onClick={() => void previewQuery.refetch()}
                              >
                                Try again
                              </Button>
                            </AlertDescription>
                          </Alert>
                        ) : previewTables.length === 0 ? (
                          <p className="text-sm text-muted-foreground">
                            The preview has no tables.
                          </p>
                        ) : (
                          <PreviewTables tables={previewTables} />
                        )}
                      </section>
                    ) : null}

                    {yearPreviewTarget ? (
                      <section
                        aria-label="Full-year preview"
                        className="space-y-3 rounded-md border p-4"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <h3 className="text-sm font-medium">
                              Full-year preview:{" "}
                              {yearPreviewTarget.report_title} ({effectiveFy})
                            </h3>
                            {yearPreviewTarget.gstin ? (
                              <p className="text-xs text-muted-foreground">
                                {yearPreviewTarget.gstin}
                              </p>
                            ) : null}
                          </div>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => setYearPreviewTarget(null)}
                          >
                            <X aria-hidden="true" />
                            Close full-year preview
                          </Button>
                        </div>

                        {yearPreviewQuery.isPending ? (
                          <div
                            className="space-y-2"
                            aria-label="Loading full-year preview"
                          >
                            <p className="text-sm text-muted-foreground">
                              Loading full-year preview...
                            </p>
                            <Skeleton className="h-16 w-full" />
                          </div>
                        ) : yearPreviewQuery.isError ? (
                          <Alert variant="destructive">
                            <AlertTitle>
                              Could not load the full-year preview
                            </AlertTitle>
                            <AlertDescription className="space-y-2">
                              <p>
                                {errorText(
                                  yearPreviewQuery.error,
                                  "Something went wrong. Please try again.",
                                )}
                              </p>
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                onClick={() => void yearPreviewQuery.refetch()}
                              >
                                Try again
                              </Button>
                            </AlertDescription>
                          </Alert>
                        ) : yearPreviewTables.length === 0 ? (
                          <p className="text-sm text-muted-foreground">
                            The full-year preview has no tables.
                          </p>
                        ) : (
                          <PreviewTables tables={yearPreviewTables} />
                        )}
                      </section>
                    ) : null}
                  </CardContent>
                </Card>
              ) : null}

              {activeTab === "ledgers" ? (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">Ledgers</CardTitle>
                    <CardDescription>
                      GST ledgers stored for this client. Download a file to
                      keep a copy on this device.
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    {ledgers.length === 0 ? (
                      <p className="text-sm text-muted-foreground">
                        No GST ledgers are stored for this client yet.
                      </p>
                    ) : (
                      <div className="overflow-x-auto rounded-md border">
                        <table className="w-full min-w-[44rem] text-sm">
                          <caption className="sr-only">
                            GST ledgers stored for this client
                          </caption>
                          <thead>
                            <tr className="border-b bg-muted/50">
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Ledger
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                GSTIN
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Period
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Status
                              </th>
                              <th scope="col" className="px-3 py-2 text-left font-medium">
                                Files
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {ledgers.map((ledger) => {
                              const title =
                                ledger.ledger_title || ledger.ledger_code;
                              const period =
                                ledger.start && ledger.end
                                  ? `${ledger.start} to ${ledger.end}`
                                  : ledger.start || ledger.end || "—";
                              return (
                                <tr
                                  key={`${ledger.ledger_code}-${ledger.gstin}-${ledger.start}-${ledger.end}`}
                                  className="border-b align-top last:border-0"
                                >
                                  <td className="px-3 py-2 font-medium">{title}</td>
                                  <td className="whitespace-nowrap px-3 py-2 font-mono text-xs">
                                    {ledger.gstin}
                                  </td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    {period}
                                  </td>
                                  <td className="px-3 py-2">
                                    <Badge variant={statusVariant(ledger.status)}>
                                      {ledger.status || "Unknown"}
                                    </Badge>
                                  </td>
                                  <td className="px-3 py-2">
                                    <FileLinks
                                      clientId={clientId}
                                      files={ledger.files}
                                      contextLabel={`${title} ${period}`}
                                    />
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </CardContent>
                </Card>
              ) : null}

              {activeTab === "reconciliation" ? (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">Reconciliation</CardTitle>
                    <CardDescription>
                      Build reconciliation reports from downloaded GST returns.
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <p className="rounded-md border bg-muted/40 px-3 py-2 text-sm text-muted-foreground">
                      Needed returns must be downloaded first. The downloaded
                      Excel file will be saved by your browser.
                    </p>
                    {reports.length === 0 ? (
                      <p className="text-sm text-muted-foreground">
                        No reconciliation reports are available yet.
                      </p>
                    ) : (
                      <ul className="space-y-3">
                        {reports.map((report) => (
                          <li
                            key={report.code}
                            className="rounded-md border p-4"
                          >
                            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                              <div className="space-y-2">
                                <h3 className="text-sm font-medium">
                                  {report.title || report.code}
                                </h3>
                                {report.description ? (
                                  <p className="text-sm text-muted-foreground">
                                    {report.description}
                                  </p>
                                ) : null}
                                <div className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
                                  <span>Needs:</span>
                                  {report.needs.length > 0 ? (
                                    report.needs.map((need) => (
                                      <Badge key={need} variant="secondary">
                                        {need}
                                      </Badge>
                                    ))
                                  ) : (
                                    <span>No returns listed</span>
                                  )}
                                </div>
                                {report.grain ? (
                                  <p className="text-xs text-muted-foreground">
                                    Grain: {report.grain}
                                  </p>
                                ) : null}
                              </div>
                              {effectiveFy ? (
                                <Button asChild variant="outline" size="sm">
                                  <a
                                    href={gstReportDownloadUrl(
                                      clientId,
                                      effectiveFy,
                                      report.code,
                                    )}
                                    download
                                  >
                                    <Download aria-hidden="true" />
                                    Download Excel
                                  </a>
                                </Button>
                              ) : (
                                <Button
                                  type="button"
                                  variant="outline"
                                  size="sm"
                                  disabled
                                >
                                  <Download aria-hidden="true" />
                                  Download Excel
                                </Button>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </CardContent>
                </Card>
              ) : null}
            </>
          )}
        </>
      )}
    </div>
  );
}
