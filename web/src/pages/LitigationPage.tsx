import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  Calendar,
  Clock,
  Download,
  ExternalLink,
  Link2,
  Plus,
  RefreshCw,
  Scale,
  Trash2,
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api, litigationCalendarUrl } from "@/lib/api";
import { queryKeys, useClients, useLitigation } from "@/lib/hooks";
import type {
  FeeTotals,
  LitigationCase,
  LitigationEvent,
  LitigationFee,
  LitigationHistoryEntry,
  LitigationMatter,
  LitigationOverviewResponse,
} from "@/types";

const MODULE_ORDER = ["it", "gst", "tds", "mca", "itat", "gstat", "cestat"];
const FEE_KINDS = ["fee", "billing", "reimbursement"] as const;
const FEE_STATUSES = [
  "agreed",
  "billed",
  "received",
  "outstanding",
  "reimbursed",
] as const;

const HISTORY_LABELS: Record<string, string> = {
  closed: "Case closed",
  reopened: "Case reopened",
  ignored: "Case ignored",
  unignored: "Case un-ignored",
  replied: "Marked replied",
  unreplied: "Reply mark removed",
  linked: "Linked to matter",
  unlinked: "Matter link removed",
  hearing_added: "Hearing date added",
  hearing_removed: "Hearing date removed",
  note: "Note",
};

const EMPTY_FEE_TOTALS: FeeTotals = {
  fee: 0,
  billing: 0,
  reimbursement: 0,
  agreed: 0,
  billed: 0,
  received: 0,
  outstanding: 0,
  reimbursed: 0,
};

type LitTab = "dashboard" | "calendar" | "matters" | "tribunals";
type SortColumn =
  | "module"
  | "client"
  | "type"
  | "issued"
  | "due"
  | "status"
  | "urgency"
  | "case";
type SortDirection = "asc" | "desc";
type KpiKey =
  | "total"
  | "open"
  | "overdue"
  | "due7"
  | "hearing"
  | "closed"
  | "matters"
  | "fee_outstanding";

const KPI_KEYS: KpiKey[] = [
  "total",
  "open",
  "overdue",
  "due7",
  "hearing",
  "closed",
  "matters",
  "fee_outstanding",
];

function isKpiKey(value: string | null): value is KpiKey {
  return value !== null && (KPI_KEYS as string[]).includes(value);
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function formatAmount(value: number): string {
  const numeric = Number.isFinite(value) ? value : 0;
  const hasFraction = !Number.isInteger(numeric);
  return `INR ${numeric.toLocaleString("en-IN", {
    minimumFractionDigits: hasFraction ? 2 : 0,
    maximumFractionDigits: 2,
  })}`;
}

function todayIso(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function parseIsoDate(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value || "");
  if (!match) return null;
  const parsed = new Date(
    Number(match[1]),
    Number(match[2]) - 1,
    Number(match[3]),
  );
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

function isoFromDate(value: Date): string {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, "0");
  const day = String(value.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function addDaysIso(value: string, days: number): string {
  const parsed = parseIsoDate(value) ?? new Date();
  parsed.setDate(parsed.getDate() + days);
  return isoFromDate(parsed);
}

function daysBetweenIso(fromIso: string, toIso: string): number | null {
  const from = parseIsoDate(fromIso);
  const to = parseIsoDate(toIso);
  if (!from || !to) return null;
  return Math.round((to.getTime() - from.getTime()) / 86_400_000);
}

function formatDateIso(value: string): string {
  const parsed = parseIsoDate(value);
  if (!parsed) return value || "-";
  return parsed.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function formatHistoryEntry(entry: LitigationHistoryEntry): string {
  const label =
    HISTORY_LABELS[entry.action] ??
    (entry.action
      ? entry.action.replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase())
      : "Action");
  const detail = (entry.label || "").trim();
  const body =
    detail && detail.toLowerCase() !== label.toLowerCase()
      ? `${label} - ${detail}`
      : label;
  const stamp = (entry.ts || "").trim().split(" ")[0];
  return stamp ? `${stamp} - ${body}` : body;
}

function urgencyRank(value: string): number {
  const map: Record<string, number> = { High: 0, Medium: 1, Low: 2 };
  return map[value] ?? 3;
}

function statusVariant(
  status: string,
  closed: boolean,
): "default" | "secondary" | "success" | "warning" | "destructive" | "outline" {
  if (closed || status.toLowerCase() === "closed") return "secondary";
  const value = status.toLowerCase();
  if (value.includes("overdue")) return "destructive";
  if (value.includes("replied")) return "success";
  if (value.includes("remand") || value.includes("appeal")) return "warning";
  if (value === "open") return "default";
  return "outline";
}

function urgencyVariant(urgency: string): "destructive" | "warning" | "success" | "outline" {
  const value = urgency.toLowerCase();
  if (value === "high") return "destructive";
  if (value === "medium") return "warning";
  if (value === "low") return "success";
  return "outline";
}

function eventVariant(kind: string): "destructive" | "default" | "warning" | "outline" {
  if (kind === "reply_due") return "destructive";
  if (kind === "hearing") return "default";
  if (kind === "limitation") return "warning";
  return "outline";
}

function caseTypeLabel(value: string): string {
  if (!value) return "-";
  if (value === "notice") return "Notice";
  if (value === "assessment") return "Assessment";
  if (value === "appeal") return "Appeal";
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function caseHistoryEntries(
  history: Record<string, LitigationHistoryEntry[]>,
  uid: string,
): LitigationHistoryEntry[] {
  const keys = Object.keys(history)
    .filter((key) => key === uid || key.startsWith(`${uid}#`))
    .sort((a, b) => (a === uid ? -1 : b === uid ? 1 : a.localeCompare(b)));
  const seen = new Set<string>();
  const entries: LitigationHistoryEntry[] = [];
  for (const key of keys) {
    for (const entry of history[key] ?? []) {
      const marker = `${entry.ts}|${entry.action}|${entry.label}`;
      if (seen.has(marker)) continue;
      seen.add(marker);
      entries.push(entry);
    }
  }
  return entries;
}

function buildMonthCells(year: number, month: number): Array<Date | null> {
  const first = new Date(year, month, 1);
  const lead = (first.getDay() + 6) % 7;
  const totalDays = new Date(year, month + 1, 0).getDate();
  const cells: Array<Date | null> = Array<null>(lead).fill(null);
  for (let day = 1; day <= totalDays; day += 1) {
    cells.push(new Date(year, month, day));
  }
  while (cells.length % 7 !== 0) cells.push(null);
  return cells;
}

function openCaseTarget(caseItem: LitigationCase): string | null {
  if (caseItem.module === "it") {
    return `/income-tax/proceedings?case=${encodeURIComponent(caseItem.native_id)}`;
  }
  if (caseItem.module === "gst") {
    return `/gst/proceedings?case=${encodeURIComponent(caseItem.native_id)}`;
  }
  return null;
}

function emptyOverview(): LitigationOverviewResponse {
  return {
    matters: [],
    fees: [],
    fee_totals: {},
    all_fee_totals: { ...EMPTY_FEE_TOTALS },
    hearings: {},
    history: {},
    itat_cases: [],
    gstat_cases: [],
    cestat_cases: [],
    case_matter_map: {},
    case_overrides: {},
    doc_overrides: {},
    cases: [],
    events: [],
    kpis: {
      total: 0,
      open: 0,
      overdue: 0,
      due7: 0,
      hearing: 0,
      closed: 0,
      matters: 0,
      linked_cases: 0,
      ignored: 0,
      under_appeal: 0,
      fee_outstanding: 0,
      module_counts: {},
    },
    breakdown: {
      module_counts: {},
      under_appeal: 0,
      matters: 0,
      ignored: 0,
      linked_cases: 0,
    },
    module_labels: {},
    event_kind_labels: {},
  };
}

function CaseDetailPanel({
  caseItem,
  events,
  historyEntries,
  matters,
  busy,
  onSetState,
  onMarkReplied,
  onLinkMatter,
  onAddHearing,
  onAddNote,
  onOpenCase,
}: {
  caseItem: LitigationCase;
  events: LitigationEvent[];
  historyEntries: LitigationHistoryEntry[];
  matters: LitigationMatter[];
  busy: string;
  onSetState: (body: { case_uid: string; closed?: boolean; ignored?: boolean }) => Promise<boolean>;
  onMarkReplied: (caseUid: string) => Promise<boolean>;
  onLinkMatter: (caseUid: string, matterId: string) => Promise<boolean>;
  onAddHearing: (caseUid: string, dateLabel: string) => Promise<boolean>;
  onAddNote: (caseUid: string, note: string) => Promise<boolean>;
  onOpenCase: () => void;
}) {
  const today = todayIso();
  const [linkMatterId, setLinkMatterId] = useState(caseItem.matter_id || "");
  const [hearingDate, setHearingDate] = useState("");
  const [noteText, setNoteText] = useState("");
  const [localFeedback, setLocalFeedback] = useState<string | null>(null);

  useEffect(() => {
    setLinkMatterId(caseItem.matter_id || "");
    setHearingDate("");
    setNoteText("");
    setLocalFeedback(null);
  }, [caseItem.uid, caseItem.matter_id]);

  const caseEvents = events
    .filter((event) => event.case_uid === caseItem.uid && event.visible)
    .sort((a, b) => a.date.localeCompare(b.date));
  const upcomingEvents = caseEvents.filter((event) => event.date >= today);
  const milestonePool = upcomingEvents.length > 0 ? upcomingEvents : caseEvents;
  const nextMilestone = milestonePool[0] ?? null;
  const milestoneDelta = nextMilestone
    ? daysBetweenIso(today, nextMilestone.date)
    : null;
  const hasOpenReply = upcomingEvents.some(
    (event) => event.kind === "reply_due",
  );
  const matter = matters.find((item) => item.id === caseItem.matter_id) ?? null;
  const openTarget = openCaseTarget(caseItem);
  const repairing = busy === "replied";
  const stateBusy = busy === "state";

  function milestoneText(): string {
    if (!nextMilestone) return "No open deadlines";
    const when = formatDateIso(nextMilestone.date);
    let relative = "";
    if (milestoneDelta !== null) {
      if (milestoneDelta < 0) relative = `overdue ${Math.abs(milestoneDelta)}d`;
      else if (milestoneDelta === 0) relative = "today";
      else relative = `in ${milestoneDelta}d`;
    }
    return `${nextMilestone.kind_label} - ${when}${relative ? ` (${relative})` : ""}`;
  }

  return (
    <Card aria-label="Case detail">
      <CardContent className="space-y-4 p-4">
        <div className="space-y-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-semibold text-muted-foreground">
              {caseItem.module_label}
            </span>
            <div className="flex flex-wrap items-center justify-end gap-1">
              <Badge variant={statusVariant(caseItem.status, caseItem.closed)}>
                {caseItem.status || (caseItem.closed ? "Closed" : "Open")}
              </Badge>
              {caseItem.urgency ? (
                <Badge variant={urgencyVariant(caseItem.urgency)}>
                  {caseItem.urgency}
                </Badge>
              ) : null}
              {caseItem.ignored ? <Badge variant="outline">Ignored</Badge> : null}
            </div>
          </div>
          <h3 className="text-base font-semibold leading-tight">
            {caseItem.title || "Untitled case"}
          </h3>
          <p className="text-xs text-muted-foreground">
            {caseItem.client_name || caseItem.client_pan || "Client not set"}
            {caseItem.client_name && caseItem.client_pan
              ? ` - ${caseItem.client_pan}`
              : ""}
          </p>
        </div>

        <dl className="grid grid-cols-2 gap-2 text-xs">
          <div className="rounded-md border bg-muted/20 p-2">
            <dt className="text-[10px] font-semibold text-muted-foreground">
              Type
            </dt>
            <dd className="mt-1 font-medium">{caseTypeLabel(caseItem.case_type)}</dd>
          </div>
          <div className="rounded-md border bg-muted/20 p-2">
            <dt className="text-[10px] font-semibold text-muted-foreground">
              Matter
            </dt>
            <dd className="mt-1 font-medium">{matter ? matter.title : "-"}</dd>
          </div>
          <div className="rounded-md border bg-muted/20 p-2">
            <dt className="text-[10px] font-semibold text-muted-foreground">
              AY / Period
            </dt>
            <dd className="mt-1 font-medium">{caseItem.assessment_year || "-"}</dd>
          </div>
          <div className="rounded-md border bg-muted/20 p-2">
            <dt className="text-[10px] font-semibold text-muted-foreground">
              Issued
            </dt>
            <dd className="mt-1 font-medium">
              {caseItem.issued || formatDateIso(caseItem.issued_date)}
            </dd>
          </div>
          <div className="rounded-md border bg-muted/20 p-2">
            <dt className="text-[10px] font-semibold text-muted-foreground">
              Reply due
            </dt>
            <dd className="mt-1 font-medium">
              {caseItem.due || formatDateIso(caseItem.due_date)}
            </dd>
          </div>
          {caseItem.limitation ? (
            <div className="rounded-md border bg-muted/20 p-2">
              <dt className="text-[10px] font-semibold text-muted-foreground">
                Limitation
              </dt>
              <dd className="mt-1 font-medium">{caseItem.limitation}</dd>
            </div>
          ) : null}
        </dl>
        {caseItem.has_limitation ? (
          <p className="text-[11px] text-muted-foreground">
            Computed guidance, not legal advice.
          </p>
        ) : null}

        <div className="space-y-1">
          <p className="text-[11px] font-semibold text-muted-foreground">
            Next milestone
          </p>
          <p className="text-sm font-medium">{milestoneText()}</p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={onOpenCase}
            disabled={!openTarget}
          >
            <ExternalLink aria-hidden="true" />
            Open case
          </Button>
          {hasOpenReply && !caseItem.replied && !caseItem.closed ? (
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={repairing}
              onClick={async () => {
                await onMarkReplied(caseItem.uid);
              }}
            >
              {repairing ? "Marking..." : "Mark replied"}
            </Button>
          ) : null}
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={stateBusy}
            onClick={() =>
              void onSetState({ case_uid: caseItem.uid, closed: !caseItem.closed })
            }
          >
            {caseItem.closed ? "Reopen case" : "Close case"}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={stateBusy}
            onClick={() =>
              void onSetState({ case_uid: caseItem.uid, ignored: !caseItem.ignored })
            }
          >
            {caseItem.ignored ? "Unignore" : "Ignore"}
          </Button>
        </div>

        <div className="space-y-2 rounded-md border p-2.5">
          <Label htmlFor="case-link-matter" className="text-xs">
            Link to matter
          </Label>
          <div className="flex gap-2">
            <select
              id="case-link-matter"
              aria-label="Link to matter"
              className="flex h-8 min-w-0 flex-1 rounded-md border border-input bg-background px-2 text-xs shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              value={linkMatterId}
              onChange={(event) => setLinkMatterId(event.target.value)}
            >
              <option value="">No matter</option>
              {matters.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.title}
                  {item.client_name ? ` - ${item.client_name}` : ""}
                </option>
              ))}
            </select>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busy === "link"}
              onClick={async () => {
                await onLinkMatter(caseItem.uid, linkMatterId);
              }}
            >
              {busy === "link" ? "Saving..." : "Link"}
            </Button>
          </div>
        </div>

        <div className="grid gap-2 rounded-md border p-2.5">
          <div className="space-y-1">
            <Label htmlFor="case-hearing-date" className="text-xs">
              Hearing date
            </Label>
            <div className="flex gap-2">
              <Input
                id="case-hearing-date"
                aria-label="Hearing date"
                className="h-8 text-xs"
                placeholder="DD-Mon-YYYY"
                value={hearingDate}
                onChange={(event) => setHearingDate(event.target.value)}
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={busy === "hearing"}
                onClick={async () => {
                  if (!hearingDate.trim()) {
                    setLocalFeedback("Enter a hearing date.");
                    return;
                  }
                  const ok = await onAddHearing(caseItem.uid, hearingDate.trim());
                  if (ok) setHearingDate("");
                }}
              >
                Add hearing
              </Button>
            </div>
          </div>
          <div className="space-y-1">
            <Label htmlFor="case-note" className="text-xs">
              Case note
            </Label>
            <div className="flex gap-2">
              <Input
                id="case-note"
                aria-label="Case note"
                className="h-8 text-xs"
                placeholder="Short note"
                value={noteText}
                onChange={(event) => setNoteText(event.target.value)}
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={busy === "note"}
                onClick={async () => {
                  if (!noteText.trim()) {
                    setLocalFeedback("Enter a note.");
                    return;
                  }
                  const ok = await onAddNote(caseItem.uid, noteText.trim());
                  if (ok) setNoteText("");
                }}
              >
                Add note
              </Button>
            </div>
          </div>
        </div>
        {localFeedback ? (
          <p className="text-xs text-muted-foreground" role="status">
            {localFeedback}
          </p>
        ) : null}

        <div className="space-y-2">
          <h4 className="text-[11px] font-semibold text-muted-foreground">
            Timeline
          </h4>
          {caseEvents.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              No dated milestones recorded.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {caseEvents.slice(0, 6).map((event) => (
                <li
                  key={event.eid}
                  className="flex flex-wrap items-start gap-2 text-xs"
                >
                  <span className="w-20 shrink-0 text-muted-foreground">
                    {formatDateIso(event.date)}
                  </span>
                  <Badge variant={eventVariant(event.kind)} className="shrink-0">
                    {event.kind_label}
                  </Badge>
                  <span className="min-w-0 flex-1 break-words">{event.title}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="space-y-2">
          <h4 className="text-[11px] font-semibold text-muted-foreground">
            History
          </h4>
          {historyEntries.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              No actions recorded yet.
            </p>
          ) : (
            <ul className="space-y-1 text-xs">
              {historyEntries.slice(0, 8).map((entry, index) => (
                <li key={`${entry.ts}-${entry.action}-${index}`}>
                  {formatHistoryEntry(entry)}
                </li>
              ))}
            </ul>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

export function LitigationPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const litigationQuery = useLitigation();
  const clientsQuery = useClients();

  const data = litigationQuery.data ?? emptyOverview();
  const cases = useMemo(() => data.cases ?? [], [data.cases]);
  const events = useMemo(() => data.events ?? [], [data.events]);
  const matters = data.matters ?? [];
  const fees = data.fees ?? [];
  const history = data.history ?? {};
  const kpis = data.kpis ?? emptyOverview().kpis;
  const breakdown = data.breakdown ?? emptyOverview().breakdown;
  const moduleLabels = data.module_labels ?? {};
  const clients = clientsQuery.data?.clients ?? [];

  const today = todayIso();
  const horizon = addDaysIso(today, 7);

  const [searchParams] = useSearchParams();
  const requestedTab = searchParams.get("tab");
  const requestedNew = searchParams.get("new");
  const requestedKpi = isKpiKey(searchParams.get("kpi"))
    ? searchParams.get("kpi")
    : "";
  const kpiOpensMatters =
    requestedKpi === "matters" || requestedKpi === "fee_outstanding";
  const initialTab: LitTab =
    requestedTab === "calendar" ||
    requestedTab === "matters" ||
    requestedTab === "tribunals"
      ? requestedTab
      : kpiOpensMatters
        ? "matters"
        : "dashboard";
  const [tab, setTab] = useState<LitTab>(initialTab);
  const [kpiFilter, setKpiFilter] = useState<KpiKey | "">(
    requestedKpi && !kpiOpensMatters ? (requestedKpi as KpiKey) : "",
  );
  const [moduleFilter, setModuleFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [selectedUid, setSelectedUid] = useState("");
  const [tribunalSelectedUid, setTribunalSelectedUid] = useState("");
  const [sortColumn, setSortColumn] = useState<SortColumn | "">("");
  const [sortDirection, setSortDirection] = useState<SortDirection>("asc");
  const [busy, setBusy] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Calendar state.
  const initialToday = parseIsoDate(today) ?? new Date();
  const [calendarMonth, setCalendarMonth] = useState(
    () => new Date(initialToday.getFullYear(), initialToday.getMonth(), 1),
  );
  const [selectedDayIso, setSelectedDayIso] = useState(today);
  const [showHiddenEvents, setShowHiddenEvents] = useState(false);

  // Matters state.
  const [selectedMatterId, setSelectedMatterId] = useState("");
  const [matterSearch, setMatterSearch] = useState("");
  const [showMatterForm, setShowMatterForm] = useState(requestedNew === "matter");
  const [editingMatter, setEditingMatter] = useState(false);
  const [confirmDeleteMatter, setConfirmDeleteMatter] = useState(false);
  const [formClientId, setFormClientId] = useState("");
  const [formTitle, setFormTitle] = useState("");
  const [formDescription, setFormDescription] = useState("");
  const [matterFormError, setMatterFormError] = useState<string | null>(null);
  const [matterNotice, setMatterNotice] = useState<string | null>(null);
  const [feeKind, setFeeKind] = useState<string>("fee");
  const [feeLabel, setFeeLabel] = useState("");
  const [feeAmount, setFeeAmount] = useState("");
  const [feeStatus, setFeeStatus] = useState<string>("outstanding");
  const [feeDate, setFeeDate] = useState("");
  const [feeNote, setFeeNote] = useState("");
  const [feeError, setFeeError] = useState<string | null>(null);

  useEffect(() => {
    if (
      requestedTab === "dashboard" ||
      requestedTab === "calendar" ||
      requestedTab === "matters" ||
      requestedTab === "tribunals"
    ) {
      setTab(requestedTab);
    }
    if (requestedKpi) {
      if (kpiOpensMatters) {
        setTab("matters");
        setKpiFilter("");
      } else {
        setTab("dashboard");
        setKpiFilter(requestedKpi as KpiKey);
      }
    }
    if (requestedNew === "matter") {
      setTab("matters");
      setEditingMatter(false);
      resetMatterForm();
      setShowMatterForm(true);
    }
    // Only react when the URL query changes, not when the user switches tabs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestedTab, requestedNew, requestedKpi]);

  async function runAction(
    key: string,
    fn: () => Promise<unknown>,
    success: string | ((result: unknown) => string),
  ): Promise<boolean> {
    setBusy(key);
    setFeedback(null);
    setActionError(null);
    try {
      const result = await fn();
      await queryClient.invalidateQueries({ queryKey: queryKeys.litigation });
      setFeedback(typeof success === "function" ? success(result) : success);
      return true;
    } catch (error) {
      setActionError(
        errorText(error, "Something went wrong. Please try again."),
      );
      return false;
    } finally {
      setBusy("");
    }
  }

  const visibleEvents = useMemo(
    () => events.filter((event) => event.visible),
    [events],
  );

  function caseHasEventBetween(
    caseUid: string,
    startIso: string,
    endIso: string,
    kind = "",
  ): boolean {
    return visibleEvents.some((event) => {
      if (event.case_uid !== caseUid) return false;
      if (kind && event.kind !== kind) return false;
      return event.date >= startIso && event.date <= endIso;
    });
  }

  const moduleChoices = useMemo(() => {
    const present = new Set(cases.map((item) => item.module));
    const keys = MODULE_ORDER.filter((key) => present.has(key));
    for (const key of present) {
      if (!keys.includes(key)) keys.push(key);
    }
    return keys;
  }, [cases]);

  const statusChoices = useMemo(() => {
    const present = new Set(
      cases.map((item) => item.status).filter((status) => status !== ""),
    );
    return Array.from(present).sort((a, b) => a.localeCompare(b));
  }, [cases]);

  const dashboardCases = useMemo(() => {
    const needle = search.trim().toLowerCase();
    let rows = cases.filter((item) => {
      if (moduleFilter && item.module !== moduleFilter) return false;
      if (statusFilter && item.status.toLowerCase() !== statusFilter.toLowerCase()) {
        return false;
      }
      if (needle) {
        const haystack = [
          item.client_name,
          item.client_pan,
          item.title,
          item.assessment_year,
          item.status,
          item.native_id,
          item.module_label,
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(needle)) return false;
      }
      if (kpiFilter === "open") {
        if (!item.is_open || item.ignored) return false;
      } else if (kpiFilter === "closed") {
        if (!item.closed) return false;
      } else if (kpiFilter === "overdue") {
        if (
          !visibleEvents.some(
            (event) => event.case_uid === item.uid && event.date < today,
          )
        ) {
          return false;
        }
      } else if (kpiFilter === "due7") {
        if (!caseHasEventBetween(item.uid, today, horizon)) return false;
      } else if (kpiFilter === "hearing") {
        if (!caseHasEventBetween(item.uid, today, "9999-12-31", "hearing")) {
          return false;
        }
      }
      return true;
    });

    const sortValue = (item: LitigationCase, column: SortColumn): string => {
      if (column === "module") return item.module_label.toLowerCase();
      if (column === "client") {
        return (item.client_name || item.client_pan).toLowerCase();
      }
      if (column === "type") return item.case_type.toLowerCase();
      if (column === "issued") return item.issued_date || "";
      if (column === "due") return item.due_date || "";
      if (column === "status") {
        const rank = item.closed ? 1 : 0;
        return `${rank}:${(item.status || "").toLowerCase()}`;
      }
      if (column === "urgency") return String(urgencyRank(item.urgency));
      return (item.title || "").toLowerCase();
    };

    const compare = (a: LitigationCase, b: LitigationCase): number => {
      if (!sortColumn) {
        const urgency = urgencyRank(a.urgency) - urgencyRank(b.urgency);
        if (urgency !== 0) return urgency;
        if (a.closed !== b.closed) return a.closed ? 1 : -1;
        const client = (a.client_name || a.client_pan).localeCompare(
          b.client_name || b.client_pan,
          undefined,
          { sensitivity: "base" },
        );
        if (client !== 0) return client;
        return (a.title || "").localeCompare(b.title || "", undefined, {
          sensitivity: "base",
        });
      }
      const left = sortValue(a, sortColumn);
      const right = sortValue(b, sortColumn);
      const leftBlank = left === "";
      const rightBlank = right === "";
      if (leftBlank && rightBlank) return 0;
      if (leftBlank) return 1;
      if (rightBlank) return -1;
      const result = left.localeCompare(right, undefined, { numeric: true });
      return sortDirection === "asc" ? result : -result;
    };
    rows = [...rows].sort(compare);
    return rows;
  }, [
    cases,
    moduleFilter,
    statusFilter,
    search,
    kpiFilter,
    visibleEvents,
    caseHasEventBetween,
    sortColumn,
    sortDirection,
    today,
    horizon,
  ]);

  const selectedCase = useMemo(() => {
    if (!selectedUid) return null;
    return cases.find((item) => item.uid === selectedUid) ?? null;
  }, [cases, selectedUid]);

  useEffect(() => {
    if (dashboardCases.length === 0) {
      if (selectedUid) setSelectedUid("");
      return;
    }
    if (!dashboardCases.some((item) => item.uid === selectedUid)) {
      setSelectedUid(dashboardCases[0].uid);
    }
  }, [dashboardCases, selectedUid]);

  const tribunalCases = useMemo(() => {
    const rows = cases.filter((item) =>
      ["itat", "gstat", "cestat"].includes(item.module),
    );
    if (moduleFilter) return rows.filter((item) => item.module === moduleFilter);
    const needle = search.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((item) =>
      [item.client_name, item.client_pan, item.title, item.native_id, item.status]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [cases, moduleFilter, search]);

  useEffect(() => {
    if (tab !== "tribunals") return;
    if (tribunalCases.length === 0) {
      if (tribunalSelectedUid) setTribunalSelectedUid("");
      return;
    }
    if (!tribunalCases.some((item) => item.uid === tribunalSelectedUid)) {
      setTribunalSelectedUid(tribunalCases[0].uid);
    }
  }, [tab, tribunalCases, tribunalSelectedUid]);

  const tribunalSelectedCase =
    tribunalCases.find((item) => item.uid === tribunalSelectedUid) ?? null;

  const filteredMatters = useMemo(() => {
    const needle = matterSearch.trim().toLowerCase();
    const sorted = [...matters].sort((a, b) => {
      const left = `${a.client_name || a.client_pan} ${a.title}`.toLowerCase();
      const right = `${b.client_name || b.client_pan} ${b.title}`.toLowerCase();
      return left.localeCompare(right);
    });
    if (!needle) return sorted;
    return sorted.filter((item) =>
      [item.title, item.client_name, item.client_pan, item.description]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [matters, matterSearch]);

  const selectedMatter =
    matters.find((item) => item.id === selectedMatterId) ?? null;

  useEffect(() => {
    if (matters.length === 0) {
      if (selectedMatterId) setSelectedMatterId("");
      return;
    }
    if (!matters.some((item) => item.id === selectedMatterId)) {
      setSelectedMatterId(matters[0].id);
    }
  }, [matters, selectedMatterId]);

  const selectedMatterTotals =
    (selectedMatter && data.fee_totals?.[selectedMatter.id]) ??
    EMPTY_FEE_TOTALS;
  const selectedMatterFees = selectedMatter
    ? fees.filter((fee) => fee.matter_id === selectedMatter.id)
    : [];
  const selectedMatterCases = selectedMatter
    ? cases.filter((item) => item.matter_id === selectedMatter.id)
    : [];

  const nextSevenDays = useMemo(
    () =>
      visibleEvents
        .filter((event) => event.date >= today && event.date <= horizon)
        .sort((a, b) => a.date.localeCompare(b.date) || a.kind.localeCompare(b.kind)),
    [visibleEvents, today, horizon],
  );

  const portfolioRows = useMemo(() => {
    const total = Math.max(1, kpis.total);
    const rows = MODULE_ORDER.filter(
      (key) => (breakdown.module_counts?.[key] ?? 0) > 0,
    ).map((key) => ({
      key,
      label: moduleLabels[key] ?? key.toUpperCase(),
      count: breakdown.module_counts[key] ?? 0,
      percent: Math.round(((breakdown.module_counts[key] ?? 0) / total) * 100),
    }));
    return rows;
  }, [kpis.total, breakdown.module_counts, moduleLabels]);

  const feeMatters = useMemo(
    () =>
      matters
        .map((matter) => {
          const totals = data.fee_totals?.[matter.id] ?? EMPTY_FEE_TOTALS;
          return {
            matter,
            outstanding: totals.outstanding,
            linkedCases: cases.filter((item) => item.matter_id === matter.id).length,
          };
        })
        .filter((row) => row.outstanding > 0)
        .sort((a, b) => b.outstanding - a.outstanding)
        .slice(0, 4),
    [matters, data.fee_totals, cases],
  );

  const calendarEvents = useMemo(() => {
    const rows = showHiddenEvents ? events : visibleEvents;
    return rows
      .filter((event) => !moduleFilter || event.module === moduleFilter)
      .sort((a, b) => a.date.localeCompare(b.date) || a.kind.localeCompare(b.kind));
  }, [events, visibleEvents, showHiddenEvents, moduleFilter]);

  const calendarCells = useMemo(
    () => buildMonthCells(calendarMonth.getFullYear(), calendarMonth.getMonth()),
    [calendarMonth],
  );
  const selectedDayEvents = calendarEvents.filter(
    (event) => event.date === selectedDayIso,
  );

  const calendarSummary = useMemo(() => {
    const year = calendarMonth.getFullYear();
    const month = calendarMonth.getMonth();
    const monthStart = isoFromDate(new Date(year, month, 1));
    const monthEnd = isoFromDate(new Date(year, month + 1, 0));
    const monthRows = calendarEvents.filter(
      (event) =>
        event.visible && event.date >= monthStart && event.date <= monthEnd,
    );
    return {
      upcoming: monthRows.filter((event) => event.date >= today).length,
      overdue: calendarEvents.filter(
        (event) => event.visible && event.date < today,
      ).length,
      hearings: calendarEvents.filter(
        (event) =>
          event.visible && event.kind === "hearing" && event.date >= today,
      ).length,
      limitations: calendarEvents.filter(
        (event) => event.visible && event.kind === "limitation",
      ).length,
    };
  }, [calendarMonth, calendarEvents, today]);

  const kpiCards: Array<{
    key: KpiKey;
    label: string;
    value: string | number;
    foot: string;
    tone: "neutral" | "danger" | "warning" | "success";
  }> = [
    { key: "total", label: "Total cases", value: kpis.total, foot: "across all modules", tone: "neutral" },
    { key: "open", label: "Open", value: kpis.open, foot: "not closed", tone: "neutral" },
    { key: "overdue", label: "Overdue", value: kpis.overdue, foot: "missed milestones", tone: "danger" },
    { key: "due7", label: "Due in 7 days", value: kpis.due7, foot: "reply + limitation", tone: "warning" },
    { key: "hearing", label: "Upcoming hearings", value: kpis.hearing, foot: "all forums", tone: "neutral" },
    { key: "closed", label: "Closed", value: kpis.closed, foot: "finalised", tone: "success" },
    { key: "matters", label: "Linked matters", value: kpis.matters, foot: `${kpis.linked_cases} cases linked`, tone: "neutral" },
    { key: "fee_outstanding", label: "Fee outstanding", value: formatAmount(kpis.fee_outstanding), foot: "billed fees due", tone: "neutral" },
  ];

  function handleKpiClick(key: KpiKey) {
    setFeedback(null);
    setActionError(null);
    if (key === "matters" || key === "fee_outstanding") {
      setTab("matters");
      return;
    }
    setTab("dashboard");
    setKpiFilter((current) => (current === key ? "" : key));
  }

  function handleSort(column: SortColumn) {
    if (sortColumn === column) {
      setSortDirection((current) => (current === "asc" ? "desc" : "asc"));
    } else {
      setSortColumn(column);
      setSortDirection("asc");
    }
  }

  function sortIndicator(column: SortColumn) {
    if (sortColumn !== column) return null;
    return sortDirection === "asc" ? (
      <ArrowUp className="size-3" aria-hidden="true" />
    ) : (
      <ArrowDown className="size-3" aria-hidden="true" />
    );
  }

  function ariaSort(column: SortColumn) {
    if (sortColumn !== column) return "none" as const;
    return sortDirection === "asc" ? ("ascending" as const) : ("descending" as const);
  }

  function openCaseInDashboard(caseUid: string) {
    setSelectedUid(caseUid);
    setTab("dashboard");
    setKpiFilter("");
    if (moduleFilter) {
      const item = cases.find((entry) => entry.uid === caseUid);
      if (item && moduleFilter !== item.module) setModuleFilter("");
    }
    if (statusFilter) {
      const item = cases.find((entry) => entry.uid === caseUid);
      if (item && statusFilter.toLowerCase() !== item.status.toLowerCase()) {
        setStatusFilter("");
      }
    }
  }

  function openCaseAction(caseItem: LitigationCase) {
    const target = openCaseTarget(caseItem);
    if (target) {
      navigate(target);
      return;
    }
    setTab("tribunals");
    setTribunalSelectedUid(caseItem.uid);
  }

  function resetMatterForm() {
    setFormClientId("");
    setFormTitle("");
    setFormDescription("");
    setMatterFormError(null);
  }

  function startEditMatter(matter: LitigationMatter) {
    const match = clients.find(
      (client) =>
        (matter.client_pan && client.pan === matter.client_pan) ||
        (matter.client_name && client.name === matter.client_name),
    );
    setFormClientId(match ? match.id : "__current__");
    setFormTitle(matter.title);
    setFormDescription(matter.description || "");
    setMatterFormError(null);
    setMatterNotice(null);
    setEditingMatter(true);
    setShowMatterForm(true);
  }

  async function submitMatterForm(event: React.FormEvent) {
    event.preventDefault();
    setMatterFormError(null);
    setMatterNotice(null);
    const title = formTitle.trim();
    if (!title) {
      setMatterFormError("Enter a matter title.");
      return;
    }
    let clientPan = "";
    let clientName = "";
    if (editingMatter && selectedMatter && formClientId === "__current__") {
      clientPan = selectedMatter.client_pan;
      clientName = selectedMatter.client_name;
    } else {
      const client = clients.find((item) => item.id === formClientId);
      if (!client) {
        setMatterFormError("Choose a client for this matter.");
        return;
      }
      clientPan = client.pan;
      clientName = client.name;
    }
    if (!clientPan && !clientName) {
      setMatterFormError("Choose a client for this matter.");
      return;
    }
    const ok = await runAction(
      "matter",
      async () => {
        if (editingMatter && selectedMatter) {
          return api.updateLitigationMatter(selectedMatter.id, {
            client_pan: clientPan,
            client_name: clientName,
            title,
            description: formDescription.trim(),
          });
        }
        return api.createLitigationMatter({
          client_pan: clientPan,
          client_name: clientName,
          title,
          description: formDescription.trim(),
        });
      },
      editingMatter ? "Matter updated." : "Matter added.",
    );
    if (ok) {
      setMatterNotice(null);
      setEditingMatter(false);
      setShowMatterForm(false);
      resetMatterForm();
    } else {
      setMatterFormError("Could not save the matter. Please try again.");
    }
  }

  async function deleteSelectedMatter() {
    if (!selectedMatter) return;
    const ok = await runAction(
      "delete-matter",
      () => api.deleteLitigationMatter(selectedMatter.id),
      "Matter deleted.",
    );
    if (ok) {
      setConfirmDeleteMatter(false);
      setShowMatterForm(false);
      setEditingMatter(false);
      setSelectedMatterId("");
      setMatterNotice(null);
    }
  }

  async function submitFeeEntry(event: React.FormEvent) {
    event.preventDefault();
    setFeeError(null);
    if (!selectedMatter) return;
    if (!feeLabel.trim()) {
      setFeeError("Enter a fee description.");
      return;
    }
    const amount = Number(feeAmount);
    if (!Number.isFinite(amount) || amount < 0) {
      setFeeError("Enter a valid amount.");
      return;
    }
    setBusy("fee");
    setActionError(null);
    try {
      await api.createLitigationFee({
        matter_id: selectedMatter.id,
        kind: feeKind,
        label: feeLabel.trim(),
        amount,
        status: feeStatus,
        date: feeDate.trim(),
        note: feeNote.trim(),
      });
      await queryClient.invalidateQueries({ queryKey: queryKeys.litigation });
      setFeeLabel("");
      setFeeAmount("");
      setFeeDate("");
      setFeeNote("");
      setFeedback("Fee entry added.");
    } catch (error) {
      setFeeError(errorText(error, "Could not add the fee entry. Please try again."));
    } finally {
      setBusy("");
    }
  }

  function renderDashboardTable() {
    const columns: Array<{ column: SortColumn; label: string; className?: string }> = [
      { column: "module", label: "Module" },
      { column: "client", label: "Client" },
      { column: "type", label: "Type" },
      { column: "issued", label: "Issued" },
      { column: "due", label: "Reply due" },
      { column: "status", label: "Status" },
      { column: "urgency", label: "Urgency" },
      { column: "case", label: "Case" },
    ];
    if (dashboardCases.length === 0) {
      return (
        <div className="rounded-md border border-dashed p-6 text-center">
          <p className="text-sm text-muted-foreground">
            {cases.length === 0
              ? "No litigation cases have been downloaded yet. Download e-Proceedings or GST notices to populate the hub."
              : "No cases match these filters."}
          </p>
          {cases.length > 0 ? (
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="mt-3"
              onClick={() => {
                setKpiFilter("");
                setModuleFilter("");
                setStatusFilter("");
                setSearch("");
              }}
            >
              Clear filters
            </Button>
          ) : null}
        </div>
      );
    }
    return (
      <div className="overflow-x-auto rounded-md border">
        <table className="w-full min-w-[58rem] text-sm">
          <caption className="sr-only">
            Unified litigation cases across all modules
          </caption>
          <thead className="bg-muted/50">
            <tr>
              {columns.map(({ column, label }) => (
                <th
                  key={column}
                  scope="col"
                  aria-sort={ariaSort(column)}
                  className="px-3 py-2 text-left font-medium"
                >
                  <button
                    type="button"
                    onClick={() => handleSort(column)}
                    className="inline-flex items-center gap-1 font-medium hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {label}
                    {sortIndicator(column)}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {dashboardCases.map((item) => {
              const selected = item.uid === selectedUid;
              const matter = matters.find((entry) => entry.id === item.matter_id);
              return (
                <tr
                  key={item.uid}
                  onClick={() => setSelectedUid(item.uid)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      setSelectedUid(item.uid);
                    }
                  }}
                  tabIndex={0}
                  aria-current={selected ? "true" : undefined}
                  className={`cursor-pointer border-t align-top transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    selected ? "bg-secondary/70" : "hover:bg-muted/40"
                  } ${item.closed ? "text-muted-foreground" : ""}`}
                >
                  <td className="whitespace-nowrap px-3 py-2">
                    <Badge variant="outline">{item.module_label}</Badge>
                  </td>
                  <td className="px-3 py-2">
                    <span className="block font-medium">
                      {item.client_name || item.client_pan || "-"}
                    </span>
                    {item.client_pan && item.client_name ? (
                      <span className="block font-mono text-[11px] text-muted-foreground">
                        {item.client_pan}
                      </span>
                    ) : null}
                    {item.assessment_year ? (
                      <span className="block text-[11px] text-muted-foreground">
                        {item.assessment_year}
                      </span>
                    ) : null}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">
                    {caseTypeLabel(item.case_type)}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">
                    {item.issued || formatDateIso(item.issued_date)}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">
                    {item.due || formatDateIso(item.due_date)}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">
                    <Badge variant={statusVariant(item.status, item.closed)}>
                      {item.status || (item.closed ? "Closed" : "Open")}
                    </Badge>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">
                    {item.urgency ? (
                      <Badge variant={urgencyVariant(item.urgency)}>
                        {item.urgency}
                      </Badge>
                    ) : (
                      "-"
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <span className="block font-medium">{item.title}</span>
                    {matter ? (
                      <span className="block text-[11px] text-muted-foreground">
                        {matter.title}
                      </span>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  function renderCaseDetail(caseItem: LitigationCase | null) {
    if (!caseItem) {
      return (
        <Card aria-label="Case detail">
          <CardContent className="space-y-1 p-4">
            <h3 className="text-sm font-semibold">No case selected</h3>
            <p className="text-sm text-muted-foreground">
              Select a row to see case detail, its timeline and history.
            </p>
          </CardContent>
        </Card>
      );
    }
    return (
      <CaseDetailPanel
        caseItem={caseItem}
        events={events}
        historyEntries={caseHistoryEntries(history, caseItem.uid)}
        matters={matters}
        busy={busy}
        onSetState={(body) =>
          runAction(
            "state",
            () => api.setLitigationCaseState(body),
            body.closed === true
              ? "Case closed."
              : body.closed === false
                ? "Case reopened."
                : body.ignored === true
                  ? "Case ignored."
                  : "Case un-ignored.",
          )
        }
        onMarkReplied={(caseUid) =>
          runAction(
            "replied",
            () => api.markLitigationCaseReplied(caseUid),
            "Marked replied.",
          )
        }
        onLinkMatter={(caseUid, matterId) =>
          runAction(
            "link",
            () => api.linkLitigationCase({ case_uid: caseUid, matter_id: matterId }),
            matterId ? "Case linked to matter." : "Case unlinked.",
          )
        }
        onAddHearing={(caseUid, dateLabel) =>
          runAction(
            "hearing",
            () => api.addLitigationHearing({ case_uid: caseUid, date_label: dateLabel }),
            "Hearing added.",
          )
        }
        onAddNote={(caseUid, note) =>
          runAction(
            "note",
            () => api.addLitigationNote({ case_uid: caseUid, note }),
            "Note added.",
          )
        }
        onOpenCase={() => openCaseAction(caseItem)}
      />
    );
  }

  function renderDashboard() {
    return (
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px] xl:items-start">
        <div className="space-y-3">
          <div className="flex flex-wrap items-end gap-2">
            <div className="space-y-1">
              <Label htmlFor="litigation-module-filter" className="text-xs">
                Module
              </Label>
              <select
                id="litigation-module-filter"
                aria-label="Module filter"
                className="flex h-9 rounded-md border border-input bg-background px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={moduleFilter}
                onChange={(event) => setModuleFilter(event.target.value)}
              >
                <option value="">All modules</option>
                {moduleChoices.map((key) => (
                  <option key={key} value={key}>
                    {moduleLabels[key] ?? key.toUpperCase()}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="litigation-status-filter" className="text-xs">
                Status
              </Label>
              <select
                id="litigation-status-filter"
                aria-label="Status filter"
                className="flex h-9 rounded-md border border-input bg-background px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
              >
                <option value="">All statuses</option>
                {statusChoices.map((status) => (
                  <option key={status} value={status}>
                    {status}
                  </option>
                ))}
              </select>
            </div>
            <div className="min-w-[180px] flex-1 space-y-1">
              <Label htmlFor="litigation-search" className="text-xs">
                Search
              </Label>
              <Input
                id="litigation-search"
                aria-label="Filter by client or case"
                placeholder="Filter by client or case..."
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
            <span className="pb-2 text-xs text-muted-foreground">
              {dashboardCases.length} of {cases.length} cases
            </span>
          </div>
          {kpiFilter ? (
            <div className="flex items-center gap-2">
              <Badge variant="secondary">
                Filtered: {kpiCards.find((card) => card.key === kpiFilter)?.label ?? kpiFilter}
              </Badge>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setKpiFilter("")}
              >
                Clear filter
              </Button>
            </div>
          ) : null}
          {renderDashboardTable()}
        </div>

        <aside className="space-y-4">
          {renderCaseDetail(selectedCase)}

          <Card aria-label="Next 7 days">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Next 7 days</CardTitle>
              <CardDescription className="text-xs">
                {formatDateIso(today)} to {formatDateIso(horizon)}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {nextSevenDays.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No open deadlines in the next seven days.
                </p>
              ) : (
                nextSevenDays.slice(0, 6).map((event) => {
                  const item = cases.find((entry) => entry.uid === event.case_uid);
                  const day = parseIsoDate(event.date);
                  return (
                    <button
                      key={event.eid}
                      type="button"
                      onClick={() => openCaseInDashboard(event.case_uid)}
                      className="flex w-full items-start gap-2 rounded-md border p-2 text-left text-xs transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span className="flex size-9 shrink-0 flex-col items-center justify-center rounded bg-muted">
                        <span className="text-sm font-semibold leading-none">
                          {day ? String(day.getDate()).padStart(2, "0") : "--"}
                        </span>
                        <span className="text-[10px] uppercase leading-none text-muted-foreground">
                          {day
                            ? day.toLocaleDateString("en-GB", { month: "short" })
                            : ""}
                        </span>
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block font-medium">{event.title}</span>
                        <span className="block text-muted-foreground">
                          {item?.client_name || item?.client_pan || "Case"} -{" "}
                          {event.module_label}
                        </span>
                      </span>
                      <Badge variant={eventVariant(event.kind)}>
                        {event.kind_label}
                      </Badge>
                    </button>
                  );
                })
              )}
            </CardContent>
          </Card>

          <Card aria-label="Portfolio mix">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Portfolio mix</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex items-baseline gap-2">
                <span className="text-2xl font-semibold">{kpis.total}</span>
                <span className="text-xs text-muted-foreground">cases</span>
              </div>
              <ul className="space-y-2">
                {portfolioRows.map((row) => (
                  <li key={row.key} className="space-y-1">
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span>{row.label}</span>
                      <span className="font-medium">{row.count}</span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded bg-muted">
                      <div
                        className="h-full rounded bg-primary"
                        style={{ width: `${Math.max(4, row.percent)}%` }}
                      />
                    </div>
                  </li>
                ))}
                <li className="flex items-center justify-between gap-2 text-xs">
                  <span>Overdue</span>
                  <span className="font-medium">{kpis.overdue}</span>
                </li>
                <li className="flex items-center justify-between gap-2 text-xs">
                  <span>Closed</span>
                  <span className="font-medium">{kpis.closed}</span>
                </li>
              </ul>
              <p className="text-[11px] text-muted-foreground">
                Module counts include linked and appeal cases. Overdue and closed
                counts may overlap with modules.
              </p>
            </CardContent>
          </Card>

          <Card aria-label="Matters with fee exposure">
            <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
              <CardTitle className="text-sm">Matters with fee exposure</CardTitle>
              <Badge variant="outline">Billed</Badge>
            </CardHeader>
            <CardContent className="space-y-2">
              {feeMatters.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No outstanding fees recorded for matters yet.
                </p>
              ) : (
                feeMatters.map(({ matter, outstanding, linkedCases }) => (
                  <button
                    key={matter.id}
                    type="button"
                    onClick={() => {
                      setTab("matters");
                      setSelectedMatterId(matter.id);
                    }}
                    className="flex w-full items-start justify-between gap-2 rounded-md border p-2 text-left text-xs transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span className="min-w-0">
                      <span className="block font-medium">{matter.title}</span>
                      <span className="block text-muted-foreground">
                        {linkedCases} cases linked - {formatAmount(outstanding)} outstanding
                      </span>
                    </span>
                    <ExternalLink className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                  </button>
                ))
              )}
            </CardContent>
          </Card>
        </aside>
      </div>
    );
  }

  function renderCalendar() {
    const weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap items-end gap-2">
            <div className="space-y-1">
              <Label htmlFor="calendar-module-filter" className="text-xs">
                Module
              </Label>
              <select
                id="calendar-module-filter"
                aria-label="Module filter"
                className="flex h-9 rounded-md border border-input bg-background px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={moduleFilter}
                onChange={(event) => setModuleFilter(event.target.value)}
              >
                <option value="">All modules</option>
                {moduleChoices.map((key) => (
                  <option key={key} value={key}>
                    {moduleLabels[key] ?? key.toUpperCase()}
                  </option>
                ))}
              </select>
            </div>
            <label className="flex items-center gap-2 pb-2 text-sm">
              <input
                type="checkbox"
                checked={showHiddenEvents}
                onChange={(event) => setShowHiddenEvents(event.target.checked)}
              />
              Show ignored and closed deadlines
            </label>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="outline" size="sm">
              <a href={litigationCalendarUrl(false)} download>
                <Download aria-hidden="true" />
                Download .ics
              </a>
            </Button>
            <span className="self-center text-[11px] text-muted-foreground">
              Calendar export masks client names by default.
            </span>
          </div>
        </div>

        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px] lg:items-start">
          <Card>
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0 pb-2">
              <CardTitle className="text-base">
                {calendarMonth.toLocaleDateString("en-GB", {
                  month: "long",
                  year: "numeric",
                })}
              </CardTitle>
              <div className="flex items-center gap-1">
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label="Previous month"
                  onClick={() =>
                    setCalendarMonth(
                      new Date(
                        calendarMonth.getFullYear(),
                        calendarMonth.getMonth() - 1,
                        1,
                      ),
                    )
                  }
                >
                  <span aria-hidden="true">&larr;</span>
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    const now = parseIsoDate(today) ?? new Date();
                    setCalendarMonth(
                      new Date(now.getFullYear(), now.getMonth(), 1),
                    );
                    setSelectedDayIso(today);
                  }}
                >
                  Today
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label="Next month"
                  onClick={() =>
                    setCalendarMonth(
                      new Date(
                        calendarMonth.getFullYear(),
                        calendarMonth.getMonth() + 1,
                        1,
                      ),
                    )
                  }
                >
                  <span aria-hidden="true">&rarr;</span>
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-2">
              <div className="grid grid-cols-7 gap-1 text-center text-[11px] font-medium text-muted-foreground">
                {weekdays.map((day) => (
                  <div key={day} className="py-1">
                    {day}
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-7 gap-1">
                {calendarCells.map((cell, index) => {
                  if (!cell) {
                    return (
                      <div
                        key={`pad-${index}`}
                        className="min-h-20 rounded-md bg-muted/20"
                      />
                    );
                  }
                  const dayIso = isoFromDate(cell);
                  const dayEvents = calendarEvents.filter(
                    (event) => event.date === dayIso,
                  );
                  const selected = dayIso === selectedDayIso;
                  const isToday = dayIso === today;
                  return (
                    <button
                      key={dayIso}
                      type="button"
                      aria-label={`Select ${formatDateIso(dayIso)}`}
                      aria-pressed={selected}
                      onClick={() => setSelectedDayIso(dayIso)}
                      className={`min-h-20 rounded-md border p-1.5 text-left align-top text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                        selected
                          ? "border-primary bg-primary/5"
                          : "hover:bg-muted/40"
                      }`}
                    >
                      <span
                        className={`inline-flex size-5 items-center justify-center rounded-full text-[11px] font-medium ${
                          isToday ? "bg-primary text-primary-foreground" : ""
                        }`}
                      >
                        {cell.getDate()}
                      </span>
                      <span className="mt-1 flex flex-wrap gap-1">
                        {dayEvents.slice(0, 3).map((event) => (
                          <span
                            key={event.eid}
                            title={`${event.kind_label}: ${event.title}`}
                            className={`block h-1.5 w-4 rounded-full ${
                              !event.visible
                                ? "bg-muted-foreground/30"
                                : event.kind === "reply_due"
                                  ? "bg-destructive"
                                  : event.kind === "hearing"
                                    ? "bg-primary"
                                    : "bg-amber-500"
                            }`}
                          />
                        ))}
                        {dayEvents.length > 3 ? (
                          <span className="text-[10px] text-muted-foreground">
                            +{dayEvents.length - 3}
                          </span>
                        ) : null}
                      </span>
                    </button>
                  );
                })}
              </div>
              <div className="flex flex-wrap gap-3 text-[11px] text-muted-foreground">
                <span className="inline-flex items-center gap-1">
                  <span className="size-2 rounded-full bg-destructive" /> Reply due
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-2 rounded-full bg-primary" /> Hearing
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-2 rounded-full bg-amber-500" /> Limitation
                </span>
              </div>
            </CardContent>
          </Card>

          <div className="space-y-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">Deadline summary</CardTitle>
              </CardHeader>
              <CardContent className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <p className="text-xl font-semibold">{calendarSummary.upcoming}</p>
                  <p className="text-xs text-muted-foreground">Due this month</p>
                </div>
                <div>
                  <p className="text-xl font-semibold text-destructive">
                    {calendarSummary.overdue}
                  </p>
                  <p className="text-xs text-muted-foreground">Overdue</p>
                </div>
                <div>
                  <p className="text-xl font-semibold">{calendarSummary.hearings}</p>
                  <p className="text-xs text-muted-foreground">Hearings</p>
                </div>
                <div>
                  <p className="text-xl font-semibold">{calendarSummary.limitations}</p>
                  <p className="text-xs text-muted-foreground">Limitations</p>
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">
                  {formatDateIso(selectedDayIso)}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {selectedDayEvents.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No open deadlines on this day.
                  </p>
                ) : (
                  selectedDayEvents.map((event) => {
                    const item = cases.find((entry) => entry.uid === event.case_uid);
                    return (
                      <div
                        key={event.eid}
                        className="space-y-1 rounded-md border p-2 text-xs"
                      >
                        <div className="flex flex-wrap items-center gap-1">
                          <Badge variant={eventVariant(event.kind)}>
                            {event.kind_label}
                          </Badge>
                          {!event.visible ? (
                            <Badge variant="outline">Hidden</Badge>
                          ) : null}
                        </div>
                        <p className="font-medium">{event.title}</p>
                        <p className="text-muted-foreground">
                          {item?.client_name || item?.client_pan || "Case"} -{" "}
                          {event.module_label}
                        </p>
                        <div className="flex flex-wrap gap-1 pt-1">
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => openCaseInDashboard(event.case_uid)}
                          >
                            Open in dashboard
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={busy === `event-${event.eid}`}
                            onClick={() =>
                              void runAction(
                                `event-${event.eid}`,
                                () =>
                                  api.ignoreLitigationEvent({
                                    event_uid: event.eid,
                                    ignored: event.visible,
                                  }),
                                event.visible
                                  ? "Deadline hidden from the calendar."
                                  : "Deadline restored.",
                              )
                            }
                          >
                            {event.visible ? "Ignore deadline" : "Restore deadline"}
                          </Button>
                        </div>
                      </div>
                    );
                  })
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    );
  }

  function renderMatters() {
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-[200px] max-w-sm flex-1 items-center gap-2">
            <Label htmlFor="matter-search" className="sr-only">
              Search matters
            </Label>
            <Input
              id="matter-search"
              aria-label="Search matters"
              placeholder="Search matter or client..."
              value={matterSearch}
              onChange={(event) => setMatterSearch(event.target.value)}
            />
          </div>
          <Button
            type="button"
            size="sm"
            onClick={() => {
              setEditingMatter(false);
              resetMatterForm();
              setMatterNotice(null);
              setShowMatterForm(true);
            }}
          >
            <Plus aria-hidden="true" />
            New matter
          </Button>
        </div>

        <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)] lg:items-start">
          <div className="space-y-2">
            {filteredMatters.length === 0 ? (
              <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
                No matters yet. Add a matter using New matter.
              </div>
            ) : (
              filteredMatters.map((matter) => {
                const totals = data.fee_totals?.[matter.id] ?? EMPTY_FEE_TOTALS;
                const linked = cases.filter(
                  (item) => item.matter_id === matter.id,
                ).length;
                const selected = matter.id === selectedMatterId;
                return (
                  <button
                    key={matter.id}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => {
                      setSelectedMatterId(matter.id);
                      setConfirmDeleteMatter(false);
                      setMatterNotice(null);
                    }}
                    className={`w-full rounded-md border p-3 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                      selected ? "border-primary bg-primary/5" : "hover:bg-muted/40"
                    }`}
                  >
                    <span className="flex items-start justify-between gap-2">
                      <span className="min-w-0">
                        <span className="block font-semibold">{matter.title}</span>
                        <span className="block text-xs text-muted-foreground">
                          {matter.client_name || matter.client_pan || "-"}
                          {matter.client_pan && matter.client_name
                            ? ` - ${matter.client_pan}`
                            : ""}
                        </span>
                      </span>
                      <Badge variant={totals.outstanding > 0 ? "warning" : "secondary"}>
                        {totals.outstanding > 0 ? "Active" : "Settled"}
                      </Badge>
                    </span>
                    <span className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
                      <span>{linked} cases linked</span>
                      <span>{formatAmount(totals.outstanding)} outstanding</span>
                    </span>
                  </button>
                );
              })
            )}
          </div>

          <div className="space-y-4">
            {selectedMatter ? (
              <>
                <Card>
                  <CardHeader className="space-y-2">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="space-y-1">
                        <p className="text-[11px] font-semibold text-muted-foreground">
                          Matter
                        </p>
                        <h3 className="text-lg font-semibold leading-tight">
                          {selectedMatter.title}
                        </h3>
                        <p className="text-sm text-muted-foreground">
                          {selectedMatter.client_name || selectedMatter.client_pan}
                          {selectedMatter.client_pan ? (
                            <span className="ml-2 font-mono text-xs">
                              {selectedMatter.client_pan}
                            </span>
                          ) : null}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => startEditMatter(selectedMatter)}
                        >
                          Edit
                        </Button>
                        {confirmDeleteMatter ? (
                          <>
                            <Button
                              type="button"
                              size="sm"
                              variant="destructive"
                              disabled={busy === "delete-matter"}
                              onClick={() => void deleteSelectedMatter()}
                            >
                              Confirm delete
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => setConfirmDeleteMatter(false)}
                            >
                              Cancel
                            </Button>
                          </>
                        ) : (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => setConfirmDeleteMatter(true)}
                          >
                            <Trash2 aria-hidden="true" />
                            Delete
                          </Button>
                        )}
                      </div>
                    </div>
                    {selectedMatter.description ? (
                      <CardDescription>{selectedMatter.description}</CardDescription>
                    ) : null}
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <div className="grid gap-3 sm:grid-cols-4">
                      {(
                        [
                          ["agreed", "Agreed", selectedMatterTotals.agreed],
                          ["billed", "Billed", selectedMatterTotals.billed],
                          ["received", "Received", selectedMatterTotals.received],
                          ["outstanding", "Outstanding", selectedMatterTotals.outstanding],
                        ] as const
                      ).map(([key, label, value]) => (
                        <div key={key} className="rounded-md border p-3">
                          <p className="text-[11px] font-medium text-muted-foreground">
                            {label}
                          </p>
                          <p
                            className={`mt-1 text-base font-semibold ${
                              key === "received"
                                ? "text-emerald-700 dark:text-emerald-300"
                                : key === "outstanding"
                                  ? "text-destructive"
                                  : ""
                            }`}
                          >
                            {formatAmount(value)}
                          </p>
                          {key === "outstanding" ? (
                            <p className="mt-1 text-xs text-muted-foreground">
                              Outstanding: {formatAmount(value)}
                            </p>
                          ) : null}
                        </div>
                      ))}
                    </div>

                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold text-muted-foreground">
                        Linked cases
                      </h4>
                      {selectedMatterCases.length === 0 ? (
                        <p className="text-sm text-muted-foreground">
                          No cases linked to this matter yet.
                        </p>
                      ) : (
                        <div className="overflow-x-auto rounded-md border">
                          <table className="w-full min-w-[34rem] text-sm">
                            <caption className="sr-only">
                              Cases linked to this matter
                            </caption>
                            <thead className="bg-muted/50 text-left">
                              <tr>
                                <th scope="col" className="px-3 py-2 font-medium">Case</th>
                                <th scope="col" className="px-3 py-2 font-medium">Module</th>
                                <th scope="col" className="px-3 py-2 font-medium">Type</th>
                                <th scope="col" className="px-3 py-2 font-medium">Status</th>
                                <th scope="col" className="px-3 py-2 font-medium">Action</th>
                              </tr>
                            </thead>
                            <tbody>
                              {selectedMatterCases.map((item) => (
                                <tr key={item.uid} className="border-t align-top">
                                  <td className="px-3 py-2 font-medium">{item.title}</td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    <Badge variant="outline">{item.module_label}</Badge>
                                  </td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    {caseTypeLabel(item.case_type)}
                                  </td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    <Badge variant={statusVariant(item.status, item.closed)}>
                                      {item.status || (item.closed ? "Closed" : "Open")}
                                    </Badge>
                                  </td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    <div className="flex flex-wrap gap-1">
                                      <Button
                                        type="button"
                                        size="sm"
                                        variant="outline"
                                        onClick={() => openCaseAction(item)}
                                      >
                                        Open
                                      </Button>
                                      <Button
                                        type="button"
                                        size="sm"
                                        variant="outline"
                                        disabled={busy === "link"}
                                        onClick={() =>
                                          void runAction(
                                            "link",
                                            () =>
                                              api.linkLitigationCase({
                                                case_uid: item.uid,
                                                matter_id: "",
                                              }),
                                            "Case unlinked.",
                                          )
                                        }
                                      >
                                        Unlink
                                      </Button>
                                    </div>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>

                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold text-muted-foreground">
                        Fees, billing and reimbursements
                      </h4>
                      {selectedMatterFees.length === 0 ? (
                        <p className="text-sm text-muted-foreground">
                          No fees recorded for this matter.
                        </p>
                      ) : (
                        <div className="overflow-x-auto rounded-md border">
                          <table className="w-full min-w-[42rem] text-sm">
                            <caption className="sr-only">
                              Fee entries for this matter
                            </caption>
                            <thead className="bg-muted/50 text-left">
                              <tr>
                                <th scope="col" className="px-3 py-2 font-medium">Kind</th>
                                <th scope="col" className="px-3 py-2 font-medium">Label</th>
                                <th scope="col" className="px-3 py-2 text-right font-medium">Amount</th>
                                <th scope="col" className="px-3 py-2 font-medium">Status</th>
                                <th scope="col" className="px-3 py-2 font-medium">Date</th>
                                <th scope="col" className="px-3 py-2 font-medium">Note</th>
                                <th scope="col" className="px-3 py-2 font-medium">Action</th>
                              </tr>
                            </thead>
                            <tbody>
                              {selectedMatterFees.map((fee: LitigationFee) => (
                                <tr key={fee.id} className="border-t align-top">
                                  <td className="whitespace-nowrap px-3 py-2 capitalize">
                                    {fee.kind}
                                  </td>
                                  <td className="px-3 py-2 font-medium">{fee.label}</td>
                                  <td className="whitespace-nowrap px-3 py-2 text-right font-mono text-xs">
                                    {formatAmount(fee.amount)}
                                  </td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    <Badge
                                      variant={
                                        fee.status.toLowerCase() === "outstanding"
                                          ? "warning"
                                          : fee.status.toLowerCase() === "received"
                                            ? "success"
                                            : "outline"
                                      }
                                    >
                                      {fee.status}
                                    </Badge>
                                  </td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    {fee.date || "-"}
                                  </td>
                                  <td className="px-3 py-2 text-xs text-muted-foreground">
                                    {fee.note || "-"}
                                  </td>
                                  <td className="whitespace-nowrap px-3 py-2">
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      aria-label={`Delete fee entry ${fee.label}`}
                                      disabled={busy === `fee-${fee.id}`}
                                      onClick={() =>
                                        void runAction(
                                          `fee-${fee.id}`,
                                          () => api.deleteLitigationFee(fee.id),
                                          "Fee entry deleted.",
                                        )
                                      }
                                    >
                                      Delete
                                    </Button>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>

                    <form className="space-y-3 rounded-md border p-3" onSubmit={submitFeeEntry} noValidate>
                      <h4 className="text-sm font-semibold">Add fee entry</h4>
                      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        <div className="space-y-1">
                          <Label htmlFor="fee-kind" className="text-xs">Fee kind</Label>
                          <select
                            id="fee-kind"
                            className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            value={feeKind}
                            onChange={(event) => setFeeKind(event.target.value)}
                          >
                            {FEE_KINDS.map((kind) => (
                              <option key={kind} value={kind}>
                                {kind.charAt(0).toUpperCase() + kind.slice(1)}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="fee-label" className="text-xs">Fee description</Label>
                          <Input
                            id="fee-label"
                            value={feeLabel}
                            onChange={(event) => setFeeLabel(event.target.value)}
                            placeholder="e.g. Hearing fee"
                          />
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="fee-amount" className="text-xs">Amount (INR)</Label>
                          <Input
                            id="fee-amount"
                            type="number"
                            min="0"
                            value={feeAmount}
                            onChange={(event) => setFeeAmount(event.target.value)}
                            placeholder="0"
                          />
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="fee-status" className="text-xs">Fee status</Label>
                          <select
                            id="fee-status"
                            className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            value={feeStatus}
                            onChange={(event) => setFeeStatus(event.target.value)}
                          >
                            {FEE_STATUSES.map((status) => (
                              <option key={status} value={status}>
                                {status.charAt(0).toUpperCase() + status.slice(1)}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="fee-date" className="text-xs">Fee date</Label>
                          <Input
                            id="fee-date"
                            value={feeDate}
                            onChange={(event) => setFeeDate(event.target.value)}
                            placeholder="DD-Mon-YYYY"
                          />
                        </div>
                        <div className="space-y-1">
                          <Label htmlFor="fee-note" className="text-xs">Fee note</Label>
                          <Input
                            id="fee-note"
                            value={feeNote}
                            onChange={(event) => setFeeNote(event.target.value)}
                            placeholder="Optional note"
                          />
                        </div>
                      </div>
                      {feeError ? (
                        <Alert variant="destructive">
                          <AlertDescription>{feeError}</AlertDescription>
                        </Alert>
                      ) : null}
                      <Button type="submit" size="sm" disabled={busy === "fee"}>
                        {busy === "fee" ? "Adding..." : "Add entry"}
                      </Button>
                    </form>
                  </CardContent>
                </Card>
              </>
            ) : (
              <Card>
                <CardContent className="p-6 text-sm text-muted-foreground">
                  No matters yet. Add a matter using New matter.
                </CardContent>
              </Card>
            )}

            {(showMatterForm || editingMatter) && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">
                    {editingMatter ? "Edit matter" : "Add a matter"}
                  </CardTitle>
                  <CardDescription>
                    Link notices, assessments and appeals to a client matter and
                    track fees against it.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form className="space-y-4" onSubmit={submitMatterForm} noValidate>
                    <div className="space-y-1">
                      <Label htmlFor="litigation-client">Client</Label>
                      <select
                        id="litigation-client"
                        className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        value={formClientId}
                        onChange={(event) => {
                          setFormClientId(event.target.value);
                          setMatterFormError(null);
                        }}
                      >
                        <option value="">Choose a client</option>
                        {editingMatter &&
                        selectedMatter &&
                        !clients.some((client) => client.id === formClientId) ? (
                          <option value="__current__">
                            {selectedMatter.client_name ||
                              selectedMatter.client_pan ||
                              "Current client"}
                          </option>
                        ) : null}
                        {clients.map((client) => (
                          <option key={client.id} value={client.id}>
                            {client.name}
                            {client.pan ? ` (${client.pan})` : ""}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="matter-title">Matter title</Label>
                      <Input
                        id="matter-title"
                        value={formTitle}
                        onChange={(event) => setFormTitle(event.target.value)}
                        placeholder="e.g. Sample assessment matter"
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="matter-description">Description</Label>
                      <textarea
                        id="matter-description"
                        rows={3}
                        className="flex min-h-[72px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        value={formDescription}
                        onChange={(event) => setFormDescription(event.target.value)}
                        placeholder="Short description of the matter"
                      />
                    </div>
                    {matterFormError ? (
                      <Alert variant="destructive">
                        <AlertDescription>{matterFormError}</AlertDescription>
                      </Alert>
                    ) : null}
                    <div className="flex flex-wrap gap-2">
                      <Button type="submit" disabled={busy === "matter"}>
                        {busy === "matter"
                          ? "Saving..."
                          : editingMatter
                            ? "Save changes"
                            : "Add matter"}
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        onClick={() => {
                          setShowMatterForm(false);
                          setEditingMatter(false);
                          resetMatterForm();
                        }}
                      >
                        Cancel
                      </Button>
                    </div>
                  </form>
                </CardContent>
              </Card>
            )}
            {!showMatterForm && !editingMatter ? (
              <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
                Select New matter to create a client matter and record fees.
              </div>
            ) : null}
            {matterNotice ? (
              <p className="text-sm text-muted-foreground" role="status">
                {matterNotice}
              </p>
            ) : null}
          </div>
        </div>
      </div>
    );
  }

  function renderTribunals() {
    return (
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px] xl:items-start">
        <div className="space-y-3">
          <div className="flex flex-wrap items-end gap-2">
            <div className="space-y-1">
              <Label htmlFor="tribunal-module-filter" className="text-xs">
                Forum
              </Label>
              <select
                id="tribunal-module-filter"
                aria-label="Module filter"
                className="flex h-9 rounded-md border border-input bg-background px-3 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={moduleFilter}
                onChange={(event) => setModuleFilter(event.target.value)}
              >
                <option value="">All forums</option>
                {["itat", "gstat", "cestat"].map((key) => (
                  <option key={key} value={key}>
                    {moduleLabels[key] ?? key.toUpperCase()}
                  </option>
                ))}
              </select>
            </div>
            <div className="min-w-[180px] flex-1 space-y-1">
              <Label htmlFor="tribunal-search" className="text-xs">
                Search
              </Label>
              <Input
                id="tribunal-search"
                aria-label="Search tribunal cases"
                placeholder="Search client or case..."
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
          </div>
          {tribunalCases.length === 0 ? (
            <div className="rounded-md border border-dashed p-6 text-center">
              <p className="text-sm text-muted-foreground">
                No tribunal cases are saved yet. Add or fetch ITAT, GSTAT or CESTAT
                cases from the desktop app.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto rounded-md border">
              <table className="w-full min-w-[44rem] text-sm">
                <caption className="sr-only">Tribunal cases</caption>
                <thead className="bg-muted/50 text-left">
                  <tr>
                    <th scope="col" className="px-3 py-2 font-medium">Forum</th>
                    <th scope="col" className="px-3 py-2 font-medium">Client</th>
                    <th scope="col" className="px-3 py-2 font-medium">Case</th>
                    <th scope="col" className="px-3 py-2 font-medium">Status</th>
                    <th scope="col" className="px-3 py-2 font-medium">Urgency</th>
                    <th scope="col" className="px-3 py-2 font-medium">Issued</th>
                    <th scope="col" className="px-3 py-2 font-medium">Due</th>
                  </tr>
                </thead>
                <tbody>
                  {tribunalCases.map((item) => {
                    const selected = item.uid === tribunalSelectedUid;
                    return (
                      <tr
                        key={item.uid}
                        onClick={() => setTribunalSelectedUid(item.uid)}
                        className={`cursor-pointer border-t align-top ${
                          selected ? "bg-secondary/70" : "hover:bg-muted/40"
                        }`}
                      >
                        <td className="whitespace-nowrap px-3 py-2">
                          <Badge variant="outline">{item.module_label}</Badge>
                        </td>
                        <td className="px-3 py-2">
                          {item.client_name || item.client_pan || "-"}
                        </td>
                        <td className="px-3 py-2 font-medium">{item.title}</td>
                        <td className="whitespace-nowrap px-3 py-2">
                          <Badge variant={statusVariant(item.status, item.closed)}>
                            {item.status || (item.closed ? "Closed" : "Open")}
                          </Badge>
                        </td>
                        <td className="whitespace-nowrap px-3 py-2">
                          {item.urgency ? (
                            <Badge variant={urgencyVariant(item.urgency)}>
                              {item.urgency}
                            </Badge>
                          ) : (
                            "-"
                          )}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2">
                          {item.issued || formatDateIso(item.issued_date)}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2">
                          {item.due || formatDateIso(item.due_date)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <aside className="space-y-4">
          {renderCaseDetail(tribunalSelectedCase)}
        </aside>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-[1600px] space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h1 className="text-2xl font-semibold tracking-tight">Litigation &amp; Drafting</h1>
          <p className="mt-1 text-pretty text-sm text-muted-foreground">
            One cross-module tracker for income tax, GST, TDS and tribunal
            deadlines, hearings, limitation clocks, matters and fees.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setTab("matters");
              setEditingMatter(false);
              resetMatterForm();
              setMatterNotice(null);
              setShowMatterForm(true);
            }}
          >
            <Plus aria-hidden="true" />
            New matter
          </Button>
          <Button asChild>
            <Link to="/litigation/drafting">
              <Scale aria-hidden="true" />
              Open drafting
            </Link>
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              void queryClient.invalidateQueries({ queryKey: queryKeys.litigation });
              void litigationQuery.refetch();
            }}
            disabled={litigationQuery.isFetching}
          >
            <RefreshCw aria-hidden="true" />
            {litigationQuery.isFetching ? "Refreshing..." : "Refresh"}
          </Button>
        </div>
      </div>

      {litigationQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading litigation">
          <p className="text-sm text-muted-foreground">Loading litigation...</p>
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      ) : litigationQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load litigation data</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {errorText(
                litigationQuery.error,
                "Something went wrong. Please try again.",
              )}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void litigationQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
            {kpiCards.map((card) => {
              const isTabCard = card.key === "matters" || card.key === "fee_outstanding";
              const active = isTabCard ? tab === "matters" : kpiFilter === card.key;
              const valueClass =
                card.tone === "danger"
                  ? "text-destructive"
                  : card.tone === "warning"
                    ? "text-amber-700 dark:text-amber-300"
                    : card.tone === "success"
                      ? "text-emerald-700 dark:text-emerald-300"
                      : "";
              return (
                <button
                  key={card.key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => handleKpiClick(card.key)}
                  className={`rounded-xl border bg-card p-3 text-left transition-[border-color,background-color] duration-150 hover:border-primary/40 hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    active ? "border-primary bg-primary/[0.04] ring-1 ring-primary/20" : ""
                  }`}
                >
                  <span className="block text-[11px] font-medium text-muted-foreground">
                    {card.label}
                  </span>
                  <span
                    className={`mt-1 block truncate font-semibold leading-tight tabular-nums ${
                      typeof card.value === "string" ? "text-base" : "text-2xl"
                    } ${valueClass}`}
                    title={String(card.value)}
                  >
                    {card.value}
                  </span>
                  <span className="mt-1 block truncate text-[11px] text-muted-foreground">
                    {card.foot}
                  </span>
                </button>
              );
            })}
          </div>

          <p className="text-xs text-muted-foreground" aria-label="Case breakdown">
            {MODULE_ORDER.filter((key) => (breakdown.module_counts?.[key] ?? 0) > 0).map(
              (key) => (
                <span key={key} className="mr-2">
                  <strong className="text-foreground">
                    {breakdown.module_counts[key]}
                  </strong>{" "}
                  {moduleLabels[key] ?? key.toUpperCase()}
                </span>
              ),
            )}
            <span className="mr-2">
              Under appeal <strong className="text-foreground">{breakdown.under_appeal}</strong>
            </span>
            <span className="mr-2">
              Matters <strong className="text-foreground">{breakdown.matters}</strong>
            </span>
            <span>
              Ignored <strong className="text-foreground">{breakdown.ignored}</strong>
            </span>
          </p>

          <div className="flex flex-wrap items-center gap-2 border-b pb-2" role="tablist" aria-label="Litigation sections">
            {(
              [
                ["dashboard", "Dashboard"],
                ["calendar", "Calendar"],
                ["matters", "Matters"],
                ["tribunals", "Tribunals"],
              ] as const
            ).map(([key, label]) => (
              <Button
                key={key}
                type="button"
                role="tab"
                size="sm"
                variant={tab === key ? "default" : "outline"}
                aria-selected={tab === key}
                aria-pressed={tab === key}
                onClick={() => {
                  setTab(key);
                  setFeedback(null);
                  setActionError(null);
                }}
              >
                {key === "calendar" ? <Calendar aria-hidden="true" /> : null}
                {key === "matters" ? <Link2 aria-hidden="true" /> : null}
                {key === "dashboard" ? <Clock aria-hidden="true" /> : null}
                {label}
              </Button>
            ))}
            <div className="ml-auto">
              <Button asChild variant="outline" size="sm">
                <Link to="/litigation/drafting">Drafting workspace</Link>
              </Button>
            </div>
          </div>

          {feedback ? (
            <Alert variant="success">
              <AlertDescription>{feedback}</AlertDescription>
            </Alert>
          ) : null}
          {actionError ? (
            <Alert variant="destructive">
              <AlertTitle>Action could not be completed</AlertTitle>
              <AlertDescription>{actionError}</AlertDescription>
            </Alert>
          ) : null}
          {clientsQuery.isError ? (
            <Alert>
              <AlertDescription>
                Client list could not be loaded. You can still view litigation
                cases, but adding a new matter needs the client list.
              </AlertDescription>
            </Alert>
          ) : null}

          {tab === "dashboard" ? renderDashboard() : null}
          {tab === "calendar" ? renderCalendar() : null}
          {tab === "matters" ? renderMatters() : null}
          {tab === "tribunals" ? renderTribunals() : null}
        </>
      )}
    </div>
  );
}
