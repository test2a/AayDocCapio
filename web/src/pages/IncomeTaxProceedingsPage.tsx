import { useEffect, useMemo, useRef, useState } from "react";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { NoticeActionQueue } from "@/components/workspace/NoticeActionQueue";
import { ProceedingsSyncPanel } from "@/components/workspace/ProceedingsSyncPanel";
import { ApiError, api, incomeTaxProceedingsFileUrl } from "@/lib/api";
import { queryKeys, useIncomeTaxProceedings } from "@/lib/hooks";
import {
  buildItActionQueue,
  isItKpiKey,
  itCaseDueSummary,
  itCaseMatchesKpi,
  type ItKpiKey,
} from "@/lib/notice-triage";
import type { EprocCase, EprocLimitation } from "@/types";

type TabId = "overview" | "documents" | "appeals" | "limitations";
type StatusFilter = "all" | "open" | "closed";

const TABS: { id: TabId; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "documents", label: "Documents" },
  { id: "appeals", label: "Appeals" },
  { id: "limitations", label: "Limitations" },
];

const RADAR_ROWS: { key: string; label: string }[] = [
  { key: "notices_issued", label: "Notices issued" },
  { key: "replies_due", label: "Replies due" },
  { key: "replies_filed", label: "Replies filed" },
  { key: "orders_passed", label: "Orders passed" },
];

const ALL_SECTIONS = "__all_sections__";

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function basename(path: string): string {
  const parts = path.split(/[\\/]/);
  return parts[parts.length - 1] || path;
}

function statusVariant(
  status: string,
): "success" | "warning" | "destructive" | "secondary" {
  const value = status.trim().toLowerCase();
  if (!value) return "secondary";
  if (/(overdue|fail|error|reject|invalid)/.test(value)) return "destructive";
  if (/(replied|closed|satisfied|filed|completed|submitted|done)/.test(value)) {
    return "success";
  }
  if (/(pending|due|awaiting|open|not responded)/.test(value)) return "warning";
  return "secondary";
}

function clampPercent(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(100, Math.round(value)));
}

function FileLinks({
  caseId,
  files,
}: {
  caseId: string;
  files: string[];
}) {
  if (files.length === 0) {
    return <span className="text-xs text-muted-foreground">No files</span>;
  }
  return (
    <ul className="space-y-1">
      {files.map((relPath) => {
        const name = basename(relPath);
        return (
          <li key={relPath}>
            <a
              href={incomeTaxProceedingsFileUrl(caseId, relPath)}
              download
              aria-label={`Download ${name}`}
              className="inline-flex items-center gap-1 text-sm font-medium text-primary underline underline-offset-4 hover:no-underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Download className="size-3.5 shrink-0" aria-hidden="true" />
              <span className="break-all">{name}</span>
            </a>
          </li>
        );
      })}
    </ul>
  );
}

function OverviewTab({
  caseItem,
  onSelectRelated,
}: {
  caseItem: EprocCase;
  onSelectRelated: (caseId: string) => void;
}) {
  const assesseeName = caseItem.assessee?.name || caseItem.name || "-";
  const assesseePan = caseItem.assessee?.pan || caseItem.pan || "-";
  const docCountEntries = Object.entries(caseItem.doc_counts ?? {});
  const ays = caseItem.ays ?? [];
  const hearings = caseItem.hearings ?? [];
  const relatedIds = caseItem.related_ids ?? [];

  return (
    <div className="space-y-6">
      <section className="space-y-3" aria-label="Client details">
        <h3 className="text-sm font-semibold">Client details</h3>
        <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <dt className="text-xs font-medium text-muted-foreground">Name</dt>
            <dd>{assesseeName}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted-foreground">PAN</dt>
            <dd className="font-mono text-xs">{assesseePan}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted-foreground">Status</dt>
            <dd>
              <Badge variant={caseItem.case_open ? "success" : "secondary"}>
                {caseItem.case_open ? "Open" : "Closed"}
              </Badge>
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted-foreground">
              Assessment years
            </dt>
            <dd className="flex flex-wrap gap-1">
              {ays.length > 0 ? (
                ays.map((ay) => (
                  <Badge key={ay} variant="secondary">
                    {ay}
                  </Badge>
                ))
              ) : (
                <span>-</span>
              )}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted-foreground">
              Downloaded at
            </dt>
            <dd>{caseItem.downloaded_at || "-"}</dd>
          </div>
          {caseItem.owner ? (
            <div>
              <dt className="text-xs font-medium text-muted-foreground">Owner</dt>
              <dd>{caseItem.owner}</dd>
            </div>
          ) : null}
          {caseItem.represented ? (
            <div>
              <dt className="text-xs font-medium text-muted-foreground">
                Representation
              </dt>
              <dd>Represented</dd>
            </div>
          ) : null}
        </dl>
      </section>

      <section className="space-y-2" aria-label="Document counts">
        <h3 className="text-sm font-semibold">Document counts</h3>
        {docCountEntries.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No document counts recorded.
          </p>
        ) : (
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {docCountEntries.map(([kind, count]) => (
              <li key={kind}>
                <span className="text-muted-foreground">{kind}:</span> {count}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3" aria-label="Hearings">
        <h3 className="text-sm font-semibold">Hearings</h3>
        {hearings.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No hearings recorded for this case.
          </p>
        ) : (
          <ul className="space-y-3">
            {hearings.map((hearing, index) => (
              <li
                key={`${hearing.notice_ref}-${hearing.vc_datetime}-${index}`}
                className="space-y-2 rounded-md border p-3"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium">
                    {hearing.vc_datetime || "Date not recorded"}
                  </span>
                  {hearing.status ? (
                    <Badge variant={statusVariant(hearing.status)}>
                      {hearing.status}
                    </Badge>
                  ) : null}
                </div>
                {hearing.reason ? (
                  <p className="text-sm text-muted-foreground">
                    {hearing.reason}
                  </p>
                ) : null}
                {hearing.notice_ref ? (
                  <p className="text-xs text-muted-foreground">
                    Notice reference: {hearing.notice_ref}
                  </p>
                ) : null}
                {hearing.files && hearing.files.length > 0 ? (
                  <FileLinks caseId={caseItem.id} files={hearing.files} />
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-2" aria-label="Related cases">
        <h3 className="text-sm font-semibold">Related cases</h3>
        {relatedIds.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No related cases recorded.
          </p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {relatedIds.map((relatedId) => (
              <Button
                key={relatedId}
                type="button"
                variant="outline"
                size="sm"
                onClick={() => onSelectRelated(relatedId)}
              >
                Related case: {relatedId}
              </Button>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function DocumentsTab({
  caseItem,
  sectionFilter,
}: {
  caseItem: EprocCase;
  sectionFilter: string;
}) {
  const [expandedDocId, setExpandedDocId] = useState<string | null>(null);
  const allDocs = caseItem.docs ?? [];
  const docs =
    sectionFilter === "all"
      ? allDocs
      : allDocs.filter(
          (doc) => (doc.section || "").toLowerCase() === sectionFilter.toLowerCase(),
        );

  if (docs.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        {allDocs.length === 0
          ? "No documents recorded for this case."
          : "No documents match the selected section."}
      </p>
    );
  }

  return (
    <ul className="space-y-3">
      {docs.map((doc) => {
        const expanded = expandedDocId === doc.id;
        const responses = Array.isArray(doc.responses) ? doc.responses : [];
        return (
          <li key={doc.id} className="space-y-3 rounded-md border p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  {doc.kind ? (
                    <Badge variant="outline">{doc.kind}</Badge>
                  ) : null}
                  <h3 className="text-sm font-semibold">{doc.title || doc.id}</h3>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {doc.status ? (
                  <Badge variant={statusVariant(doc.status)}>{doc.status}</Badge>
                ) : null}
                <Badge variant={doc.responded ? "success" : "secondary"}>
                  {doc.responded ? "Responded" : "Not responded"}
                </Badge>
              </div>
            </div>

            <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <dt className="text-xs font-medium text-muted-foreground">
                  Section
                </dt>
                <dd>{doc.section || "-"}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium text-muted-foreground">
                  Issued
                </dt>
                <dd>{doc.issued || "-"}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium text-muted-foreground">
                  Reply deadline
                </dt>
                <dd>{doc.reply_deadline || "-"}</dd>
              </div>
            </dl>

            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground">Files</p>
              <FileLinks caseId={caseItem.id} files={doc.files ?? []} />
            </div>

            <div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                aria-expanded={expanded}
                aria-label={`${expanded ? "Hide" : "Show"} details for ${doc.title || doc.id}`}
                onClick={() => setExpandedDocId(expanded ? null : doc.id)}
              >
                {expanded ? "Hide details" : "Details"}
              </Button>
            </div>

            {expanded ? (
              <div className="space-y-3 rounded-md bg-muted/40 p-3">
                <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
                  <div>
                    <dt className="text-xs font-medium text-muted-foreground">
                      Served
                    </dt>
                    <dd>{doc.served || "-"}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium text-muted-foreground">
                      Responded on
                    </dt>
                    <dd>{doc.responded_on || "-"}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium text-muted-foreground">
                      Viewed by AO
                    </dt>
                    <dd>{doc.viewed_by_ao || "-"}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium text-muted-foreground">
                      DIN
                    </dt>
                    <dd className="font-mono text-xs">{doc.din || "-"}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium text-muted-foreground">
                      Parent document
                    </dt>
                    <dd className="break-all text-xs">{doc.parent || "-"}</dd>
                  </div>
                  <div>
                    <dt className="text-xs font-medium text-muted-foreground">
                      Triggered by
                    </dt>
                    <dd className="break-all text-xs">{doc.triggered_by || "-"}</dd>
                  </div>
                </dl>
                <div>
                  <p className="text-xs font-medium text-muted-foreground">Note</p>
                  <p className="whitespace-pre-wrap text-sm">{doc.note || "-"}</p>
                </div>
                <div className="space-y-1">
                  <p className="text-xs font-medium text-muted-foreground">
                    Responses
                  </p>
                  {responses.length > 0 ? (
                    <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-background p-2 text-xs">
                      {JSON.stringify(responses, null, 2)}
                    </pre>
                  ) : (
                    <p className="text-sm text-muted-foreground">
                      No responses recorded.
                    </p>
                  )}
                </div>
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

function AppealsTab({ caseItem }: { caseItem: EprocCase }) {
  const appeals = caseItem.appeals ?? [];
  if (appeals.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No appeals recorded for this case.
      </p>
    );
  }
  return (
    <ul className="space-y-3">
      {appeals.map((appeal) => (
        <li key={appeal.id} className="space-y-3 rounded-md border p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold">{appeal.forum || "Appeal"}</h3>
              {appeal.against ? (
                <p className="text-sm text-muted-foreground">
                  Against: {appeal.against}
                </p>
              ) : null}
            </div>
            {appeal.status ? (
              <Badge variant={statusVariant(appeal.status)}>{appeal.status}</Badge>
            ) : null}
          </div>
          <dl className="grid gap-2 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs font-medium text-muted-foreground">Filed</dt>
              <dd>{appeal.filed || "-"}</dd>
            </div>
            <div>
              <dt className="text-xs font-medium text-muted-foreground">
                Grounds
              </dt>
              <dd>{appeal.grounds || "-"}</dd>
            </div>
          </dl>
          {appeal.steps && appeal.steps.length > 0 ? (
            <div className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground">Steps</p>
              <ul className="space-y-1 text-sm">
                {appeal.steps.map((step, index) => (
                  <li
                    key={`${step.label}-${index}`}
                    className="flex flex-wrap items-center gap-2"
                  >
                    <span className="font-medium">{step.label || "Step"}</span>
                    {step.date ? (
                      <span className="text-xs text-muted-foreground">
                        {step.date}
                      </span>
                    ) : null}
                    <Badge variant={step.done ? "success" : "secondary"}>
                      {step.done ? "Done" : "Pending"}
                    </Badge>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

function LimitationsTab({ limitations }: { limitations: EprocLimitation[] }) {
  return (
    <div className="space-y-3">
      <Alert>
        <AlertTitle>Guidance</AlertTitle>
        <AlertDescription>Computed guidance, not legal advice.</AlertDescription>
      </Alert>
      {limitations.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          No limitation dates recorded for this case.
        </p>
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <table className="w-full min-w-[40rem] text-sm">
            <caption className="sr-only">
              Limitation dates for this case
            </caption>
            <thead className="bg-muted/50 text-left text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">
                  Title
                </th>
                <th scope="col" className="px-3 py-2 font-medium">
                  Provision
                </th>
                <th scope="col" className="px-3 py-2 font-medium">
                  Due date
                </th>
                <th scope="col" className="px-3 py-2 font-medium">
                  Status
                </th>
                <th scope="col" className="px-3 py-2 font-medium">
                  Elapsed
                </th>
                <th scope="col" className="px-3 py-2 font-medium">
                  Source document
                </th>
              </tr>
            </thead>
            <tbody>
              {limitations.map((item) => {
                const pct = clampPercent(item.elapsed_pct);
                return (
                  <tr key={item.key} className="border-t">
                    <td className="px-3 py-2 font-medium">{item.title || "-"}</td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {item.provision || "-"}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {item.due_date || "-"}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {item.status ? (
                        <Badge variant={statusVariant(item.status)}>
                          {item.status}
                        </Badge>
                      ) : (
                        "-"
                      )}
                    </td>
                    <td className="min-w-36 px-3 py-2">
                      <div className="space-y-1">
                        <div
                          role="progressbar"
                          aria-valuemin={0}
                          aria-valuemax={100}
                          aria-valuenow={pct}
                          aria-label={`${item.title || "Limitation"} elapsed`}
                          className="h-2 w-full overflow-hidden rounded-full bg-muted"
                        >
                          <div
                            className="h-full rounded-full bg-primary"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        <span className="text-xs text-muted-foreground">
                          {pct}%
                        </span>
                      </div>
                    </td>
                    <td className="px-3 py-2 break-all text-xs">
                      {item.source_doc || "-"}
                    </td>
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

export function IncomeTaxProceedingsPage() {
  const queryClient = useQueryClient();
  const proceedingsQuery = useIncomeTaxProceedings();

  const [searchParams, setSearchParams] = useSearchParams();
  const requestedCase = searchParams.get("case") ?? "";
  const requestedKpi = searchParams.get("kpi");
  const kpiFilter: ItKpiKey | "" = isItKpiKey(requestedKpi) ? requestedKpi : "";
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [sectionFilter, setSectionFilter] = useState("all");
  const [selectedId, setSelectedId] = useState(requestedCase);
  const [tab, setTab] = useState<TabId>("overview");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const appliedRequestedCaseRef = useRef("");

  const data = proceedingsQuery.data;
  const allCases = useMemo(() => data?.cases ?? [], [data?.cases]);
  const sections = data?.sections ?? [];
  const actionQueue = useMemo(() => buildItActionQueue(allCases), [allCases]);

  const filteredCases = useMemo(() => {
    const query = search.trim().toLowerCase();
    return allCases.filter((item) => {
      if (kpiFilter && !itCaseMatchesKpi(item, kpiFilter)) return false;
      if (statusFilter === "open" && !item.case_open) return false;
      if (statusFilter === "closed" && item.case_open) return false;
      if (sectionFilter !== "all") {
        const hasSection = (item.docs ?? []).some(
          (doc) =>
            (doc.section || "").toLowerCase() === sectionFilter.toLowerCase(),
        );
        if (!hasSection) return false;
      }
      if (query) {
        const haystack = [
          item.name,
          item.pan,
          item.proc_name,
          item.year_label,
          item.id,
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(query)) return false;
      }
      return true;
    });
  }, [allCases, kpiFilter, search, statusFilter, sectionFilter]);

  useEffect(() => {
    if (!requestedCase || appliedRequestedCaseRef.current === requestedCase) {
      return;
    }
    if (!allCases.some((item) => item.id === requestedCase)) return;
    appliedRequestedCaseRef.current = requestedCase;
    setSearch("");
    setStatusFilter("all");
    setSectionFilter("all");
    setSelectedId(requestedCase);
  }, [requestedCase, allCases]);

  useEffect(() => {
    if (filteredCases.length === 0) return;
    if (!filteredCases.some((item) => item.id === selectedId)) {
      setSelectedId(filteredCases[0].id);
    }
  }, [filteredCases, selectedId]);

  const selectedCase =
    filteredCases.find((item) => item.id === selectedId) ??
    filteredCases[0] ??
    null;

  const closeMutation = useMutation({
    mutationFn: (body: { case_id: string; closed: boolean }) =>
      api.setIncomeTaxCaseClosed(body),
    onSuccess: async (_result, variables) => {
      setMutationError(null);
      setFeedback(variables.closed ? "Case closed." : "Case reopened.");
      await queryClient.invalidateQueries({
        queryKey: queryKeys.incomeTaxProceedings,
      });
    },
    onError: (error) => {
      setFeedback(null);
      setMutationError(
        errorText(error, "Could not update the case. Please try again."),
      );
    },
  });

  function selectCase(caseId: string) {
    setSelectedId(caseId);
    setFeedback(null);
    setMutationError(null);
  }

  function changeKpiFilter(next: ItKpiKey | "") {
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

  function selectRelatedCase(caseId: string) {
    const target = allCases.find((item) => item.id === caseId);
    if (!target) return;
    if (!filteredCases.some((item) => item.id === caseId)) {
      setSearch("");
      setStatusFilter("all");
      setSectionFilter("all");
      changeKpiFilter("");
    }
    selectCase(caseId);
  }

  function openCaseFromQueue(caseId: string) {
    const target = allCases.find((item) => item.id === caseId);
    if (!target) return;
    if (!filteredCases.some((item) => item.id === caseId)) {
      setSearch("");
      setStatusFilter("all");
      setSectionFilter("all");
      changeKpiFilter("");
    }
    selectCase(caseId);
    setTab("documents");
  }

  function toggleClosed() {
    if (!selectedCase) return;
    setFeedback(null);
    setMutationError(null);
    closeMutation.mutate({
      case_id: selectedCase.id,
      closed: selectedCase.case_open,
    });
  }

  function refreshProceedings() {
    void queryClient.invalidateQueries({
      queryKey: queryKeys.incomeTaxProceedings,
    });
  }

  const kpis = data?.kpis;
  const radar = data?.radar ?? {};
  const radarRows = RADAR_ROWS.filter((row) => radar[row.key]);

  const kpiCards: Array<{ key: ItKpiKey; label: string; value: number }> =
    kpis
      ? [
          { key: "cases", label: "Cases", value: kpis.cases ?? 0 },
          { key: "open_cases", label: "Open cases", value: kpis.open_cases ?? 0 },
          { key: "fresh_notices", label: "Fresh notices", value: kpis.fresh_notices ?? 0 },
          { key: "due7", label: "Due in 7 days", value: kpis.due7 ?? 0 },
          { key: "due15", label: "Due in 15 days", value: kpis.due15 ?? 0 },
          { key: "under_appeal", label: "Under appeal", value: kpis.under_appeal ?? 0 },
          {
            key: "overdue_limitations",
            label: "Overdue limitations",
            value: kpis.overdue_limitations ?? 0,
          },
        ]
      : [];
  const activeKpiLabel = kpiCards.find((card) => card.key === kpiFilter)?.label;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-2">
          <Button asChild variant="ghost" size="sm" className="-ml-2">
            <Link to="/income-tax">
              <ArrowLeft aria-hidden="true" />
              Back to Income Tax
            </Link>
          </Button>
          <h1 className="text-2xl font-semibold tracking-tight">e-Proceedings</h1>
          <p className="text-sm text-muted-foreground">
            Track Income Tax notices, replies, appeals and limitation dates saved
            on this server.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={refreshProceedings}
          disabled={proceedingsQuery.isFetching}
          aria-label="Refresh e-Proceedings"
        >
          <RefreshCw aria-hidden="true" />
          Refresh
        </Button>
      </div>

      <ProceedingsSyncPanel
        module="it"
        caseHref={(caseId) =>
          `/income-tax/proceedings?case=${encodeURIComponent(caseId)}`
        }
      />

      {proceedingsQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading e-Proceedings">
          <p className="text-sm text-muted-foreground">Loading e-Proceedings...</p>
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      ) : proceedingsQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load e-Proceedings</AlertTitle>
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
      ) : allCases.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">No e-Proceedings cases yet</CardTitle>
            <CardDescription>
              No e-Proceedings cases have been downloaded yet. Download
              e-Proceedings for a client, then come back here to review notices
              and deadlines.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button asChild>
              <Link to="/income-tax?tab=downloads&docType=e_proceedings">
                Download e-Proceedings
              </Link>
            </Button>
          </CardContent>
        </Card>
      ) : (
        <>
          {kpiCards.length > 0 ? (
            <section aria-label="Summary" className="space-y-2">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {kpiCards.map((card) => {
                  const active = kpiFilter === card.key;
                  return (
                    <Card
                      key={card.key}
                      role="group"
                      aria-label={card.label}
                      className={`overflow-hidden transition-colors ${
                        active ? "border-primary bg-primary/[0.04] ring-1 ring-primary/20" : ""
                      }`}
                    >
                      <button
                        type="button"
                        aria-pressed={active}
                        onClick={() =>
                          changeKpiFilter(active ? "" : card.key)
                        }
                        className="block w-full p-4 text-left transition-colors hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                      >
                        <span className="block text-sm font-medium text-muted-foreground">
                          {card.label}
                        </span>
                        <span className="mt-1 block text-2xl font-semibold tabular-nums">
                          {card.value}
                        </span>
                        <span className="mt-1 block text-xs text-muted-foreground">
                          {active ? "Filter active" : "Filter cases"}
                        </span>
                      </button>
                    </Card>
                  );
                })}
              </div>
              {kpiFilter ? (
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="secondary">
                    Filtered: {activeKpiLabel ?? kpiFilter}
                  </Badge>
                  <span className="text-xs text-muted-foreground">
                    Showing cases with matching notices or appeal status.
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
          ) : null}

          <NoticeActionQueue
            items={actionQueue}
            emptyText="No unreplied notices need action. You can still review closed cases and limitation dates below."
            onOpenCase={openCaseFromQueue}
          />

          {radarRows.length > 0 ? (
            <Card>
              <CardHeader>
                <h2 className="text-lg font-semibold leading-none tracking-tight">
                  Deadline radar
                </h2>
                <CardDescription>
                  Counts of notices, replies and orders in rolling windows.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto rounded-md border">
                  <table className="w-full min-w-[28rem] text-sm">
                    <caption className="sr-only">
                      Deadline radar counts by window
                    </caption>
                    <thead className="bg-muted/50 text-left text-muted-foreground">
                      <tr>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Item
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          Today
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          7 days
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          15 days
                        </th>
                        <th scope="col" className="px-3 py-2 font-medium">
                          30 days
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {radarRows.map((row) => {
                        const bucket = radar[row.key];
                        return (
                          <tr key={row.key} className="border-t">
                            <th
                              scope="row"
                              className="px-3 py-2 text-left font-medium"
                            >
                              {row.label}
                            </th>
                            <td className="px-3 py-2">{bucket?.today ?? 0}</td>
                            <td className="px-3 py-2">{bucket?.d7 ?? 0}</td>
                            <td className="px-3 py-2">{bucket?.d15 ?? 0}</td>
                            <td className="px-3 py-2">{bucket?.d30 ?? 0}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          ) : null}

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Filters</CardTitle>
              <CardDescription>
                Search by client, PAN, proceeding, year or case id, or narrow by
                status and section.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div className="space-y-2">
                <Label htmlFor="proceedings-search">Search</Label>
                <Input
                  id="proceedings-search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Client, PAN, proceeding or year"
                  aria-label="Search cases"
                  autoComplete="off"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="proceedings-status">Status</Label>
                <Select
                  value={statusFilter}
                  onValueChange={(value) =>
                    setStatusFilter(value as StatusFilter)
                  }
                >
                  <SelectTrigger
                    id="proceedings-status"
                    aria-label="Filter cases by status"
                  >
                    <SelectValue placeholder="All" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All</SelectItem>
                    <SelectItem value="open">Open</SelectItem>
                    <SelectItem value="closed">Closed</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="proceedings-section">Section</Label>
                <Select
                  value={sectionFilter === "all" ? ALL_SECTIONS : sectionFilter}
                  onValueChange={(value) =>
                    setSectionFilter(value === ALL_SECTIONS ? "all" : value)
                  }
                >
                  <SelectTrigger
                    id="proceedings-section"
                    aria-label="Filter cases by section"
                  >
                    <SelectValue placeholder="All sections" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={ALL_SECTIONS}>All sections</SelectItem>
                    {sections.map((section) => (
                      <SelectItem key={section} value={section}>
                        {section}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </CardContent>
          </Card>

          <div className="grid gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
            <Card className="h-fit">
              <CardHeader>
                <h2 className="text-base font-semibold leading-none tracking-tight">
                  Cases
                </h2>
                <CardDescription>
                  {filteredCases.length} of {allCases.length}{" "}
                  {allCases.length === 1 ? "case" : "cases"}
                </CardDescription>
              </CardHeader>
              <CardContent>
                {filteredCases.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No cases match these filters.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {filteredCases.map((item) => {
                      const isSelected = selectedCase?.id === item.id;
                      const docCount = (item.docs ?? []).length;
                      const dueSummary = itCaseDueSummary(item);
                      return (
                        <li key={item.id}>
                          <button
                            type="button"
                            aria-pressed={isSelected}
                            onClick={() => selectCase(item.id)}
                            className={`w-full rounded-md border p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                              isSelected
                                ? "border-primary bg-muted"
                                : "hover:bg-muted/60"
                            }`}
                          >
                            <span className="flex items-start justify-between gap-2">
                              <span className="space-y-0.5">
                                <span className="block text-sm font-medium">
                                  {item.name || item.pan || item.id}
                                </span>
                                <span className="block font-mono text-xs text-muted-foreground">
                                  {item.pan || "-"}
                                </span>
                              </span>
                              <Badge
                                variant={item.case_open ? "success" : "secondary"}
                              >
                                {item.case_open ? "Open" : "Closed"}
                              </Badge>
                            </span>
                            <span className="mt-2 block text-sm">
                              {item.proc_name || "Income Tax proceeding"}
                            </span>
                            <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                              <span>{item.year_label || "-"}</span>
                              <span>
                                {docCount} {docCount === 1 ? "document" : "documents"}
                              </span>
                              {item.represented ? <span>Represented</span> : null}
                              {item.owner ? (
                                <span>Owner: {item.owner}</span>
                              ) : null}
                            </span>
                            {dueSummary ? (
                              <span className="mt-2 block">
                                <Badge variant={dueSummary.tone}>
                                  {dueSummary.label}
                                </Badge>
                              </span>
                            ) : null}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </CardContent>
            </Card>

            {selectedCase ? (
              <section aria-label="Case details" className="min-w-0">
                <Card>
                  <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="space-y-1">
                      <h2 className="text-lg font-semibold leading-tight">
                        {selectedCase.name || selectedCase.pan || selectedCase.id}
                      </h2>
                      <p className="text-sm text-muted-foreground">
                        <span className="font-mono text-xs">
                          {selectedCase.pan || "-"}
                        </span>
                        {selectedCase.proc_name
                          ? ` - ${selectedCase.proc_name}`
                          : ""}
                        {selectedCase.year_label
                          ? ` - ${selectedCase.year_label}`
                          : ""}
                      </p>
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge
                          variant={
                            selectedCase.case_open ? "success" : "secondary"
                          }
                        >
                          {selectedCase.case_open ? "Open" : "Closed"}
                        </Badge>
                        {selectedCase.represented ? (
                          <Badge variant="outline">Represented</Badge>
                        ) : null}
                      </div>
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={toggleClosed}
                      disabled={closeMutation.isPending}
                    >
                      {selectedCase.case_open ? "Close case" : "Reopen case"}
                    </Button>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {feedback ? (
                      <Alert variant="success">
                        <AlertTitle>Done</AlertTitle>
                        <AlertDescription>{feedback}</AlertDescription>
                      </Alert>
                    ) : null}
                    {mutationError ? (
                      <Alert variant="destructive">
                        <AlertTitle>Could not update the case</AlertTitle>
                        <AlertDescription>{mutationError}</AlertDescription>
                      </Alert>
                    ) : null}

                    <div
                      role="group"
                      aria-label="Case sections"
                      className="flex flex-wrap gap-2"
                    >
                      {TABS.map((entry) => (
                        <Button
                          key={entry.id}
                          type="button"
                          size="sm"
                          variant={tab === entry.id ? "default" : "outline"}
                          aria-pressed={tab === entry.id}
                          onClick={() => setTab(entry.id)}
                        >
                          {entry.label}
                        </Button>
                      ))}
                    </div>

                    {tab === "overview" ? (
                      <OverviewTab
                        caseItem={selectedCase}
                        onSelectRelated={selectRelatedCase}
                      />
                    ) : null}
                    {tab === "documents" ? (
                      <DocumentsTab
                        caseItem={selectedCase}
                        sectionFilter={sectionFilter}
                      />
                    ) : null}
                    {tab === "appeals" ? (
                      <AppealsTab caseItem={selectedCase} />
                    ) : null}
                    {tab === "limitations" ? (
                      <LimitationsTab
                        limitations={selectedCase.limitations ?? []}
                      />
                    ) : null}
                  </CardContent>
                </Card>
              </section>
            ) : (
              <Card>
                <CardContent className="p-6">
                  <p className="text-sm text-muted-foreground">
                    Select a case to see its details.
                  </p>
                </CardContent>
              </Card>
            )}
          </div>
        </>
      )}
    </div>
  );
}
