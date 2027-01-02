import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Download, RefreshCw } from "lucide-react";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { NoticeActionQueue } from "@/components/workspace/NoticeActionQueue";
import { ProceedingsSyncPanel } from "@/components/workspace/ProceedingsSyncPanel";
import { ApiError, api, gstProceedingsFileUrl } from "@/lib/api";
import { queryKeys, useGstProceedings } from "@/lib/hooks";
import {
  buildGstActionQueue,
  gstCaseDueSummary,
  gstCaseMatchesKpi,
  isGstKpiKey,
  type GstKpiKey,
} from "@/lib/notice-triage";
import { cn } from "@/lib/utils";
import type { GstProceedingCase } from "@/types";

type DetailTab = "overview" | "timeline" | "documents" | "limitations";
type ActionName = "close" | "reopen" | "replied";
type BadgeTone = "success" | "warning" | "destructive" | "secondary";

const DETAIL_TABS: { id: DetailTab; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "timeline", label: "Timeline" },
  { id: "documents", label: "Documents" },
  { id: "limitations", label: "Limitations" },
];

const LIMITATION_NOTE =
  "Computed guidance, not legal advice. Verify dates against the portal and the Act.";

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function formatAmount(value: number): string {
  if (!Number.isFinite(value)) return "INR 0";
  const hasFraction = !Number.isInteger(value);
  return `INR ${value.toLocaleString("en-IN", {
    minimumFractionDigits: hasFraction ? 2 : 0,
    maximumFractionDigits: 2,
  })}`;
}

function valueOrDash(value: string): string {
  const trimmed = value.trim();
  return trimmed ? trimmed : "—";
}

function statusVariant(status: string): BadgeTone {
  const value = status.trim().toLowerCase();
  if (!value) return "secondary";
  if (value.includes("urgent") || value.includes("overdue")) return "destructive";
  if (value.includes("closed") || value.includes("disposed")) return "secondary";
  if (
    value.includes("replied") ||
    value.includes("filed") ||
    value.includes("complet") ||
    value.includes("paid") ||
    value.includes("order")
  ) {
    return "success";
  }
  if (
    value.includes("remand") ||
    value.includes("appeal") ||
    value.includes("open") ||
    value.includes("fresh") ||
    value.includes("due")
  ) {
    return "warning";
  }
  return "secondary";
}

function DetailItem({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="break-words text-sm">{children}</dd>
    </div>
  );
}

function FileDownloadLink({
  caseId,
  file,
  context,
}: {
  caseId: string;
  file: string;
  context: string;
}) {
  return (
    <a
      href={gstProceedingsFileUrl(caseId, file)}
      download
      aria-label={`Download ${file} ${context}`}
      className="inline-flex items-center gap-1 text-sm font-medium text-primary underline underline-offset-4 hover:no-underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Download className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="break-all">{file}</span>
    </a>
  );
}

function OverviewTab({
  caseItem,
  availableCaseIds,
  onOpenChain,
}: {
  caseItem: GstProceedingCase;
  availableCaseIds: Set<string>;
  onOpenChain: (id: string) => void;
}) {
  const periodText = [caseItem.period_from, caseItem.period_to]
    .filter((part) => part.trim().length > 0)
    .join(" to ");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1">
        {caseItem.status ? (
          <Badge variant={statusVariant(caseItem.status)}>{caseItem.status}</Badge>
        ) : null}
        <Badge variant={caseItem.case_open ? "success" : "secondary"}>
          {caseItem.case_open ? "CASE OPEN" : "CASE CLOSED"}
        </Badge>
        {caseItem.remanded ? <Badge variant="warning">REMANDED</Badge> : null}
        {caseItem.portal_closed ? (
          <Badge variant="secondary">PORTAL CLOSED</Badge>
        ) : null}
        {caseItem.portal_closed && caseItem.case_open ? (
          <Badge variant="warning">REOPENED BY YOU</Badge>
        ) : null}
        {caseItem.has_appeal ? <Badge variant="warning">UNDER APPEAL</Badge> : null}
        {caseItem.has_appeal_order ? (
          <Badge variant="secondary">HAS APPEAL ORDER</Badge>
        ) : null}
      </div>

      {caseItem.description ? (
        <p className="text-sm text-muted-foreground">{caseItem.description}</p>
      ) : null}

      <dl className="grid gap-4 sm:grid-cols-2">
        <DetailItem label="Client">{valueOrDash(caseItem.client_name)}</DetailItem>
        {caseItem.trade_name ? (
          <DetailItem label="Trade name">{caseItem.trade_name}</DetailItem>
        ) : null}
        <DetailItem label="GSTIN">
          <span className="font-mono text-xs">{valueOrDash(caseItem.gstin)}</span>
        </DetailItem>
        <DetailItem label="Notice type">{valueOrDash(caseItem.notice_type)}</DetailItem>
        <DetailItem label="Section">{valueOrDash(caseItem.section)}</DetailItem>
        <DetailItem label="Issued">{valueOrDash(caseItem.issued)}</DetailItem>
        <DetailItem label="Due">{valueOrDash(caseItem.due)}</DetailItem>
        <DetailItem label="Reference">{valueOrDash(caseItem.reference)}</DetailItem>
        <DetailItem label="Case ID">{valueOrDash(caseItem.case_id)}</DetailItem>
        <DetailItem label="Application Def ID">
          {valueOrDash(caseItem.app_def_id)}
        </DetailItem>
        <DetailItem label="Order ID">{valueOrDash(caseItem.order_id)}</DetailItem>
        <DetailItem label="ARN">{valueOrDash(caseItem.arn)}</DetailItem>
        {caseItem.detail_url ? (
          <DetailItem label="Portal link">
            <span className="break-all">{caseItem.detail_url}</span>
          </DetailItem>
        ) : null}
        <DetailItem label="Amount">
          {caseItem.amount_value > 0
            ? formatAmount(caseItem.amount_value)
            : valueOrDash(caseItem.amount)}
        </DetailItem>
        {periodText ? <DetailItem label="Period">{periodText}</DetailItem> : null}
        {caseItem.order_date ? (
          <DetailItem label="Order date">{caseItem.order_date}</DetailItem>
        ) : null}
        {caseItem.hearing_date ? (
          <DetailItem label="Hearing date">{caseItem.hearing_date}</DetailItem>
        ) : null}
        {caseItem.reply_due_date ? (
          <DetailItem label="Reply due date">{caseItem.reply_due_date}</DetailItem>
        ) : null}
        {caseItem.payment_due_date ? (
          <DetailItem label="Payment due date">
            {caseItem.payment_due_date}
          </DetailItem>
        ) : null}
      </dl>

      {caseItem.chains.length > 0 ? (
        <div className="space-y-2 rounded-md border p-3">
          <h3 className="text-sm font-medium">Linked cases in this chain</h3>
          <ul className="space-y-2">
            {caseItem.chains.map((chain) => {
              const canOpen =
                availableCaseIds.has(chain.id) && chain.id !== caseItem.id;
              const label = chain.title || chain.reference || chain.id;
              return (
                <li
                  key={chain.id}
                  className="flex flex-wrap items-center justify-between gap-2 text-sm"
                >
                  <div className="min-w-0">
                    <p className="font-medium">{label}</p>
                    <p className="text-xs text-muted-foreground">
                      {chain.reference ? `Reference: ${chain.reference}` : "No reference"}
                      {chain.issued ? ` · Issued: ${chain.issued}` : ""}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {chain.status ? (
                      <Badge variant={statusVariant(chain.status)}>
                        {chain.status}
                      </Badge>
                    ) : null}
                    {canOpen ? (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        aria-label={`View case ${label}`}
                        onClick={() => onOpenChain(chain.id)}
                      >
                        View case
                      </Button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function TimelineTab({ caseItem }: { caseItem: GstProceedingCase }) {
  if (caseItem.history.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No timeline entries are recorded for this case.
      </p>
    );
  }
  return (
    <ol className="space-y-3">
      {caseItem.history.map((entry) => (
        <li
          key={entry.key || `${entry.case_id}-${entry.title}-${entry.date_text}`}
          className="rounded-md border p-3"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0 space-y-1">
              <p className="text-sm font-medium">{entry.title || "Timeline entry"}</p>
              <p className="text-xs text-muted-foreground">
                {valueOrDash(entry.date_text)}
                {entry.kind ? ` · ${entry.kind}` : ""}
              </p>
            </div>
            {entry.status ? <Badge variant="secondary">{entry.status}</Badge> : null}
          </div>
          {entry.note ? <p className="mt-2 text-sm">{entry.note}</p> : null}
          {entry.source ? (
            <p className="mt-1 text-xs text-muted-foreground">Source: {entry.source}</p>
          ) : null}
          {entry.files.length > 0 ? (
            <ul className="mt-2 space-y-1">
              {entry.files.map((file) => (
                <li key={file}>
                  <FileDownloadLink
                    caseId={caseItem.id}
                    file={file}
                    context={`from timeline entry ${entry.title || entry.kind || "entry"}`}
                  />
                </li>
              ))}
            </ul>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

function DocumentsTab({ caseItem }: { caseItem: GstProceedingCase }) {
  if (caseItem.docs.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No documents are attached to this case.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full min-w-[32rem] text-sm">
        <caption className="sr-only">Documents attached to this case</caption>
        <thead>
          <tr className="border-b bg-muted/50">
            <th scope="col" className="px-3 py-2 text-left font-medium">
              Kind
            </th>
            <th scope="col" className="px-3 py-2 text-left font-medium">
              Title
            </th>
            <th scope="col" className="px-3 py-2 text-left font-medium">
              Label
            </th>
            <th scope="col" className="px-3 py-2 text-left font-medium">
              Files
            </th>
          </tr>
        </thead>
        <tbody>
          {caseItem.docs.map((doc) => (
            <tr key={doc.id} className="border-b align-top last:border-0">
              <td className="px-3 py-2">{valueOrDash(doc.kind)}</td>
              <td className="px-3 py-2 font-medium">{valueOrDash(doc.title)}</td>
              <td className="px-3 py-2">{valueOrDash(doc.label)}</td>
              <td className="px-3 py-2">
                {doc.files.length === 0 ? (
                  <span className="text-xs text-muted-foreground">No files</span>
                ) : (
                  <ul className="space-y-1">
                    {doc.files.map((file) => (
                      <li key={file}>
                        <FileDownloadLink
                          caseId={caseItem.id}
                          file={file}
                          context={`for document ${doc.title || doc.kind || "document"}`}
                        />
                      </li>
                    ))}
                  </ul>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LimitationsTab({ caseItem }: { caseItem: GstProceedingCase }) {
  return (
    <div className="space-y-3">
      <p className="rounded-md border bg-muted/40 px-3 py-2 text-sm text-muted-foreground">
        {LIMITATION_NOTE}
      </p>
      {caseItem.limitations.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No limitation dates are recorded for this case.
        </p>
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <table className="w-full min-w-[44rem] text-sm">
            <caption className="sr-only">Limitation dates for this case</caption>
            <thead>
              <tr className="border-b bg-muted/50">
                <th scope="col" className="px-3 py-2 text-left font-medium">
                  Title
                </th>
                <th scope="col" className="px-3 py-2 text-left font-medium">
                  Provision
                </th>
                <th scope="col" className="px-3 py-2 text-left font-medium">
                  Due date
                </th>
                <th scope="col" className="px-3 py-2 text-left font-medium">
                  Status
                </th>
                <th scope="col" className="px-3 py-2 text-left font-medium">
                  Elapsed
                </th>
                <th scope="col" className="px-3 py-2 text-left font-medium">
                  Basis
                </th>
                <th scope="col" className="px-3 py-2 text-left font-medium">
                  Source
                </th>
              </tr>
            </thead>
            <tbody>
              {caseItem.limitations.map((item) => {
                const pct = Number.isFinite(item.elapsed_pct)
                  ? Math.min(100, Math.max(0, item.elapsed_pct))
                  : 0;
                return (
                  <tr key={item.key} className="border-b align-top last:border-0">
                    <td className="px-3 py-2 font-medium">
                      {valueOrDash(item.title)}
                    </td>
                    <td className="px-3 py-2">{valueOrDash(item.provision)}</td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {valueOrDash(item.due_date)}
                    </td>
                    <td className="px-3 py-2">
                      {item.status ? (
                        <Badge variant={statusVariant(item.status)}>
                          {item.status}
                        </Badge>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <progress
                          className="h-2 w-20"
                          max={100}
                          value={pct}
                          aria-label={`Elapsed time for ${item.title || "limitation"}`}
                        />
                        <span className="text-xs tabular-nums">
                          {Math.round(pct)}%
                        </span>
                      </div>
                    </td>
                    <td className="px-3 py-2">{valueOrDash(item.basis)}</td>
                    <td className="px-3 py-2">{valueOrDash(item.source_doc)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function GstProceedingsPage() {
  const queryClient = useQueryClient();
  const proceedingsQuery = useGstProceedings();
  const data = proceedingsQuery.data;

  const cases = useMemo(() => data?.cases ?? [], [data?.cases]);
  const noticeTypes = useMemo(() => data?.notice_types ?? [], [data?.notice_types]);
  const kpis = data?.kpis;

  const [searchParams, setSearchParams] = useSearchParams();
  const requestedCase = searchParams.get("case") ?? "";
  const requestedKpi = searchParams.get("kpi");
  const kpiFilter: GstKpiKey | "" = isGstKpiKey(requestedKpi) ? requestedKpi : "";
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(requestedCase || null);
  const [activeTab, setActiveTab] = useState<DetailTab>("overview");
  const [feedback, setFeedback] = useState<{
    kind: "success" | "error";
    message: string;
  } | null>(null);
  const appliedRequestedCaseRef = useRef("");
  const actionQueue = useMemo(() => buildGstActionQueue(cases), [cases]);

  const statusOptions = useMemo(() => {
    const seen = new Set<string>();
    for (const item of cases) {
      const status = item.status.trim();
      if (status) seen.add(status);
    }
    return Array.from(seen);
  }, [cases]);

  const availableCaseIds = useMemo(
    () => new Set(cases.map((item) => item.id)),
    [cases],
  );

  const filteredCases = useMemo(() => {
    const term = search.trim().toLowerCase();
    return cases.filter((item) => {
      if (kpiFilter && !gstCaseMatchesKpi(item, kpiFilter)) return false;
      if (
        statusFilter &&
        item.status.trim().toLowerCase() !== statusFilter.trim().toLowerCase()
      ) {
        return false;
      }
      if (
        typeFilter &&
        item.notice_type.trim().toLowerCase() !== typeFilter.trim().toLowerCase()
      ) {
        return false;
      }
      if (!term) return true;
      const haystack = [
        item.client_name,
        item.gstin,
        item.notice_type,
        item.reference,
        item.case_id,
        item.description,
        item.title,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(term);
    });
  }, [cases, kpiFilter, search, statusFilter, typeFilter]);

  useEffect(() => {
    if (!requestedCase || appliedRequestedCaseRef.current === requestedCase) {
      return;
    }
    if (!cases.some((item) => item.id === requestedCase)) return;
    appliedRequestedCaseRef.current = requestedCase;
    setSearch("");
    setStatusFilter("");
    setTypeFilter("");
    setSelectedId(requestedCase);
  }, [requestedCase, cases]);

  useEffect(() => {
    if (filteredCases.length === 0) {
      if (selectedId !== null) setSelectedId(null);
      return;
    }
    if (!selectedId || !filteredCases.some((item) => item.id === selectedId)) {
      setSelectedId(filteredCases[0].id);
    }
  }, [filteredCases, selectedId]);

  const selectedCase =
    filteredCases.find((item) => item.id === selectedId) ?? null;

  const actionMutation = useMutation({
    mutationFn: (body: { action: ActionName; case_ids: string[] }) =>
      api.gstProceedingsAction(body),
    onSuccess: async (response, variables) => {
      const fallback =
        variables.action === "close"
          ? "Case closed."
          : variables.action === "reopen"
            ? "Case reopened."
            : "Marked as replied.";
      const message = response?.message?.trim();
      setFeedback({ kind: "success", message: message || fallback });
      await queryClient.invalidateQueries({ queryKey: queryKeys.gstProceedings });
    },
    onError: (error) => {
      setFeedback({
        kind: "error",
        message: errorText(error, "Could not update the case. Please try again."),
      });
    },
  });

  function selectCase(id: string) {
    setSelectedId(id);
    setActiveTab("overview");
    setFeedback(null);
  }

  function changeKpiFilter(next: GstKpiKey | "") {
    setSearchParams(
      (current) => {
        const params = new URLSearchParams(current);
        if (next) params.set("kpi", next);
        else params.delete("kpi");
        return params;
      },
      { replace: true },
    );
  }

  function openChainCase(id: string) {
    if (!availableCaseIds.has(id)) return;
    setSearch("");
    setStatusFilter("");
    setTypeFilter("");
    changeKpiFilter("");
    setSelectedId(id);
    setActiveTab("overview");
    setFeedback(null);
  }

  function openCaseFromQueue(id: string) {
    if (!availableCaseIds.has(id)) return;
    if (!filteredCases.some((item) => item.id === id)) {
      setSearch("");
      setStatusFilter("");
      setTypeFilter("");
      changeKpiFilter("");
    }
    setSelectedId(id);
    setActiveTab("overview");
    setFeedback(null);
  }

  function runAction(action: ActionName, caseItem: GstProceedingCase) {
    setFeedback(null);
    actionMutation.mutate({ action, case_ids: [caseItem.id] });
  }

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: queryKeys.gstProceedings });
  }

  const filterableKpiCards: Array<{
    key: GstKpiKey;
    label: string;
    value: string;
  }> = kpis
    ? [
        { key: "total", label: "Total", value: String(kpis.total ?? cases.length) },
        {
          key: "open_cases",
          label: "Open cases",
          value: String(kpis.open ?? kpis.open_cases ?? 0),
        },
        {
          key: "fresh_notices",
          label: "Fresh notices",
          value: String(kpis.fresh_notices ?? 0),
        },
        { key: "due7", label: "Due in 7 days", value: String(kpis.due7 ?? 0) },
        { key: "due15", label: "Due in 15 days", value: String(kpis.due15 ?? 0) },
        { key: "overdue", label: "Overdue", value: String(kpis.overdue ?? 0) },
        { key: "orders", label: "Orders", value: String(kpis.orders ?? 0) },
      ]
    : [];
  const staticKpiCards: Array<{ label: string; value: string }> = kpis
    ? [
        { label: "Demand", value: formatAmount(kpis.demand ?? 0) },
        { label: "Attachments", value: String(kpis.files ?? 0) },
        { label: "Limitations", value: String(kpis.limitations ?? 0) },
      ]
    : [];
  const activeKpiLabel = filterableKpiCards.find(
    (card) => card.key === kpiFilter,
  )?.label;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="space-y-3">
        <Button asChild variant="ghost" size="sm" className="-ml-2">
          <Link to="/gst">
            <ArrowLeft aria-hidden="true" />
            Back to GST
          </Link>
        </Button>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              GST Notices &amp; Orders
            </h1>
            <p className="text-sm text-muted-foreground">
              Track GST notices, replies, orders, appeals and limitation dates saved
              on this server.
            </p>
          </div>
          {!proceedingsQuery.isPending && !proceedingsQuery.isError ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={refresh}
              disabled={proceedingsQuery.isFetching}
            >
              <RefreshCw aria-hidden="true" />
              {proceedingsQuery.isFetching ? "Refreshing..." : "Refresh"}
            </Button>
          ) : null}
        </div>
      </div>

      <ProceedingsSyncPanel
        module="gst"
        caseHref={(caseId) =>
          `/gst/proceedings?case=${encodeURIComponent(caseId)}`
        }
      />

      {proceedingsQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading GST proceedings">
          <p className="text-sm text-muted-foreground">
            Loading GST proceedings...
          </p>
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      ) : proceedingsQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load GST proceedings</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {errorText(
                proceedingsQuery.error,
                "Something went wrong. Please try again.",
              )}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void proceedingsQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : cases.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">No GST proceedings yet</CardTitle>
            <CardDescription>
              No GST proceedings have been downloaded yet.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button asChild>
              <Link to="/gst?tab=downloads&docType=gst_proceedings">
                <Download aria-hidden="true" />
                Download GST documents
              </Link>
            </Button>
            <Button asChild variant="outline">
              <Link to="/gst?tab=documents">Browse saved documents</Link>
            </Button>
          </CardContent>
        </Card>
      ) : (
        <>
          <section aria-label="Summary" className="space-y-2">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {filterableKpiCards.map((card) => {
                const active = kpiFilter === card.key;
                return (
                  <Card
                    key={card.key}
                    role="group"
                    aria-label={`${card.label}: ${card.value}`}
                    className={`overflow-hidden transition-colors ${
                      active ? "border-primary bg-primary/[0.04] ring-1 ring-primary/20" : ""
                    }`}
                  >
                    <button
                      type="button"
                      aria-pressed={active}
                      onClick={() => changeKpiFilter(active ? "" : card.key)}
                      className="block h-full w-full p-4 text-left transition-colors hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                    >
                      <span className="block text-sm font-medium text-muted-foreground">
                        {card.label}
                      </span>
                      <span className="mt-2 block break-words text-2xl font-semibold tabular-nums">
                        {card.value}
                      </span>
                      <span className="mt-1 block text-xs text-muted-foreground">
                        {active ? "Filter active" : "Filter cases"}
                      </span>
                    </button>
                  </Card>
                );
              })}
              {staticKpiCards.map((card) => (
                <Card
                  key={card.label}
                  role="group"
                  aria-label={`${card.label}: ${card.value}`}
                  className="p-4"
                >
                  <p className="text-sm font-medium text-muted-foreground">
                    {card.label}
                  </p>
                  <p className="mt-2 break-words text-2xl font-semibold tabular-nums">
                    {card.value}
                  </p>
                </Card>
              ))}
            </div>
            {kpiFilter ? (
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary">
                  Filtered: {activeKpiLabel ?? kpiFilter}
                </Badge>
                <span className="text-xs text-muted-foreground">
                  Showing cases that match this summary count.
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => changeKpiFilter("")}
                >
                  Clear filter
                </Button>
              </div>
            ) : null}
          </section>

          <NoticeActionQueue
            items={actionQueue}
            emptyText="No unreplied GST notices need action. Orders and closed cases remain available below."
            description="Unreplied GST notices ordered by reply or payment deadline. Open a case to review the notice and its documents."
            onOpenCase={openCaseFromQueue}
          />

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Find a case</CardTitle>
              <CardDescription>
                Filter the saved GST cases by client, GSTIN, notice type, status or
                free text.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 md:grid-cols-3">
                <div className="space-y-2">
                  <Label htmlFor="gst-proc-search">Search cases</Label>
                  <Input
                    id="gst-proc-search"
                    type="search"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder="Client, GSTIN, notice type, reference, case ID"
                    autoComplete="off"
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="gst-proc-status">Status</Label>
                  <select
                    id="gst-proc-status"
                    className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    value={statusFilter}
                    onChange={(event) => setStatusFilter(event.target.value)}
                  >
                    <option value="">All statuses</option>
                    {statusOptions.map((status) => (
                      <option key={status} value={status}>
                        {status}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="gst-proc-type">Notice type</Label>
                  <select
                    id="gst-proc-type"
                    className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    value={typeFilter}
                    onChange={(event) => setTypeFilter(event.target.value)}
                  >
                    <option value="">All types</option>
                    {noticeTypes.map((type) => (
                      <option key={type} value={type}>
                        {type}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <p className="text-xs text-muted-foreground">
                Showing {filteredCases.length} of {cases.length} cases.
              </p>
            </CardContent>
          </Card>

          <div className="grid items-start gap-6 lg:grid-cols-12">
            <section aria-label="Case list" className="space-y-3 lg:col-span-5">
              <h2 className="text-lg font-semibold tracking-tight">Cases</h2>
              {filteredCases.length === 0 ? (
                <Card>
                  <CardContent className="p-4 text-sm text-muted-foreground">
                    No cases match the current filters.
                  </CardContent>
                </Card>
              ) : (
                <ul className="space-y-2">
                  {filteredCases.map((item) => {
                    const selected = item.id === selectedId;
                    const dueSummary = gstCaseDueSummary(item);
                    return (
                      <li key={item.id}>
                        <button
                          type="button"
                          aria-pressed={selected}
                          onClick={() => selectCase(item.id)}
                          className={cn(
                            "w-full space-y-2 rounded-lg border p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                            selected
                              ? "border-primary bg-muted/60"
                              : "bg-card hover:bg-muted/30",
                          )}
                        >
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <div className="min-w-0 space-y-1">
                              <p className="text-sm font-semibold">
                                {item.title || item.notice_type || "GST case"}
                              </p>
                              <p className="text-xs text-muted-foreground">
                                {item.client_name}
                              </p>
                              <p className="font-mono text-xs text-muted-foreground">
                                {item.gstin}
                              </p>
                            </div>
                            <div className="flex flex-wrap items-center gap-1">
                              <Badge variant={statusVariant(item.status)}>
                                {item.status || "Unknown"}
                              </Badge>
                              <Badge variant={item.case_open ? "success" : "secondary"}>
                                {item.case_open ? "Open" : "Closed"}
                              </Badge>
                              {dueSummary ? (
                                <Badge variant={dueSummary.tone}>
                                  {dueSummary.label}
                                </Badge>
                              ) : null}
                            </div>
                          </div>
                          <div className="grid gap-1 text-xs text-muted-foreground sm:grid-cols-2">
                            <span>Reference: {item.reference || item.arn || "—"}</span>
                            <span>Issued: {item.issued || "—"}</span>
                            <span>Due: {item.due || "—"}</span>
                            {item.amount_value > 0 ? (
                              <span>Amount: {formatAmount(item.amount_value)}</span>
                            ) : null}
                          </div>
                          {item.chains.length > 1 ? (
                            <p className="text-xs text-muted-foreground">
                              {item.chains.length} linked cases in this chain
                            </p>
                          ) : null}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <section aria-label="Case detail" className="space-y-4 lg:col-span-7">
              {selectedCase ? (
                <Card>
                  <CardHeader className="space-y-3">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 space-y-1">
                        <h2 className="text-lg font-semibold leading-tight tracking-tight">
                          {selectedCase.title || selectedCase.notice_type || "GST case"}
                        </h2>
                        <p className="text-sm text-muted-foreground">
                          {selectedCase.client_name}
                        </p>
                        <p className="font-mono text-xs text-muted-foreground">
                          {selectedCase.gstin}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {selectedCase.case_open &&
                        !selectedCase.responded &&
                        !selectedCase.is_order ? (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={actionMutation.isPending}
                            onClick={() => runAction("replied", selectedCase)}
                          >
                            Mark replied
                          </Button>
                        ) : null}
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={actionMutation.isPending}
                          onClick={() =>
                            runAction(selectedCase.case_open ? "close" : "reopen", selectedCase)
                          }
                        >
                          {selectedCase.case_open ? "Close case" : "Reopen case"}
                        </Button>
                      </div>
                    </div>

                    {feedback ? (
                      feedback.kind === "success" ? (
                        <Alert variant="success">
                          <AlertTitle>Done</AlertTitle>
                          <AlertDescription>{feedback.message}</AlertDescription>
                        </Alert>
                      ) : (
                        <Alert variant="destructive">
                          <AlertTitle>Could not update the case</AlertTitle>
                          <AlertDescription>{feedback.message}</AlertDescription>
                        </Alert>
                      )
                    ) : null}

                    <div
                      role="group"
                      aria-label="Case detail tabs"
                      className="flex flex-wrap gap-2"
                    >
                      {DETAIL_TABS.map((tab) => (
                        <Button
                          key={tab.id}
                          type="button"
                          size="sm"
                          variant={activeTab === tab.id ? "default" : "outline"}
                          aria-pressed={activeTab === tab.id}
                          onClick={() => setActiveTab(tab.id)}
                        >
                          {tab.label}
                        </Button>
                      ))}
                    </div>
                  </CardHeader>
                  <CardContent>
                    {activeTab === "overview" ? (
                      <OverviewTab
                        caseItem={selectedCase}
                        availableCaseIds={availableCaseIds}
                        onOpenChain={openChainCase}
                      />
                    ) : null}
                    {activeTab === "timeline" ? (
                      <TimelineTab caseItem={selectedCase} />
                    ) : null}
                    {activeTab === "documents" ? (
                      <DocumentsTab caseItem={selectedCase} />
                    ) : null}
                    {activeTab === "limitations" ? (
                      <LimitationsTab caseItem={selectedCase} />
                    ) : null}
                  </CardContent>
                </Card>
              ) : (
                <Card>
                  <CardContent className="p-4 text-sm text-muted-foreground">
                    Select a case to see its details.
                  </CardContent>
                </Card>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
