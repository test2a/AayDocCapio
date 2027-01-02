import type { EprocCase, EprocDoc, GstProceedingCase } from "@/types";

export type TriageTone =
  | "destructive"
  | "warning"
  | "secondary"
  | "success"
  | "info";

export interface TriageActionItem {
  id: string;
  caseId: string;
  client: string;
  title: string;
  meta: string;
  deadline: string;
  dueLabel: string;
  tone: TriageTone;
  /** Days until the deadline; null when undated. Lower sorts first. */
  sortDays: number | null;
}

export interface TriageDueSummary {
  label: string;
  tone: TriageTone;
  days: number | null;
}

const MONTHS: Record<string, number> = {
  jan: 1,
  january: 1,
  feb: 2,
  february: 2,
  mar: 3,
  march: 3,
  apr: 4,
  april: 4,
  may: 5,
  jun: 6,
  june: 6,
  jul: 7,
  july: 7,
  aug: 8,
  august: 8,
  sep: 9,
  sept: 9,
  september: 9,
  oct: 10,
  october: 10,
  nov: 11,
  november: 11,
  dec: 12,
  december: 12,
};

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

function isoFromParts(year: number, month: number, day: number): string | null {
  if (!Number.isFinite(year) || !Number.isFinite(month) || !Number.isFinite(day)) {
    return null;
  }
  const fullYear = year < 100 ? 2000 + year : year;
  const check = new Date(Date.UTC(fullYear, month - 1, day));
  if (
    check.getUTCFullYear() !== fullYear ||
    check.getUTCMonth() !== month - 1 ||
    check.getUTCDate() !== day
  ) {
    return null;
  }
  return `${fullYear}-${pad(month)}-${pad(day)}`;
}

/** Local calendar date as YYYY-MM-DD. */
export function todayIso(): string {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** Parse a portal date into a YYYY-MM-DD string; null for unset or junk. */
export function parsePortalDate(value: string | null | undefined): string | null {
  if (!value) return null;
  const text = String(value).trim();
  if (!text) return null;
  const lowered = text.toLowerCase();
  if (
    lowered.startsWith("as ") ||
    lowered === "na" ||
    lowered === "n/a" ||
    lowered === "-" ||
    lowered === "null"
  ) {
    return null;
  }

  if (/^\d{4}-\d{2}-\d{2}/.test(text)) {
    const [year, month, day] = text.slice(0, 10).split("-").map(Number);
    return isoFromParts(year, month, day);
  }

  if (/^\d{10,13}$/.test(text)) {
    const seconds = Number(text) / (text.length >= 12 ? 1000 : 1);
    const stamp = new Date(seconds * 1000 + 5.5 * 60 * 60 * 1000);
    if (!Number.isNaN(stamp.getTime())) {
      return `${stamp.getUTCFullYear()}-${pad(stamp.getUTCMonth() + 1)}-${pad(
        stamp.getUTCDate(),
      )}`;
    }
    return null;
  }

  const head = text
    .replace(/[T\s]+\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*$/, "")
    .trim();
  const parts = head.split(/[-/.]/);
  if (parts.length === 3) {
    const [first, second, third] = parts;
    if (/^\d{4}$/.test(first)) {
      return isoFromParts(Number(first), Number(second), Number(third));
    }
    if (/^\d{1,2}$/.test(first) && /^\d{1,2}$/.test(second) && /^\d{2,4}$/.test(third)) {
      return isoFromParts(Number(third), Number(second), Number(first));
    }
    const month = MONTHS[second.toLowerCase()];
    if (month && /^\d{1,2}$/.test(first) && /^\d{2,4}$/.test(third)) {
      return isoFromParts(Number(third), month, Number(first));
    }
  }

  // Space-separated month names such as "17 Nov 2025".
  const spaced = head.match(/^(\d{1,2})[-/ ]([A-Za-z]{3,9})[-/ ](\d{2,4})$/);
  if (spaced) {
    const month = MONTHS[spaced[2].toLowerCase()];
    if (month) return isoFromParts(Number(spaced[3]), month, Number(spaced[1]));
  }
  return null;
}

/** Whole-day difference between two ISO dates (to - from). */
export function daysBetweenIso(fromIso: string, toIso: string): number | null {
  const from = parsePortalDate(fromIso);
  const to = parsePortalDate(toIso);
  if (!from || !to) return null;
  const fromDate = Date.parse(`${from}T00:00:00Z`);
  const toDate = Date.parse(`${to}T00:00:00Z`);
  if (Number.isNaN(fromDate) || Number.isNaN(toDate)) return null;
  return Math.round((toDate - fromDate) / 86_400_000);
}

export function formatDisplayDate(iso: string): string {
  const parsed = parsePortalDate(iso);
  if (!parsed) return iso;
  const [year, month, day] = parsed.split("-");
  const names = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  return `${day}-${names[Number(month) - 1] ?? month}-${year}`;
}

function dueStatusFromDays(days: number | null): TriageDueSummary {
  if (days === null) {
    return { label: "No due date", tone: "secondary", days: null };
  }
  if (days < 0) {
    return {
      label: `Overdue by ${Math.abs(days)}d`,
      tone: "destructive",
      days,
    };
  }
  if (days === 0) return { label: "Due today", tone: "warning", days };
  if (days === 1) return { label: "Due tomorrow", tone: "warning", days };
  if (days <= 7) return { label: `Due in ${days}d`, tone: "warning", days };
  return { label: `Due in ${days}d`, tone: "secondary", days };
}

function deadlineText(raw: string, iso: string | null): string {
  const trimmed = raw.trim();
  if (trimmed && parsePortalDate(trimmed)) return trimmed;
  if (iso) return formatDisplayDate(iso);
  return trimmed || "Not set";
}

function sortQueue(items: TriageActionItem[]): TriageActionItem[] {
  return [...items].sort((a, b) => {
    const left = a.sortDays === null ? Number.POSITIVE_INFINITY : a.sortDays;
    const right = b.sortDays === null ? Number.POSITIVE_INFINITY : b.sortDays;
    if (left !== right) return left - right;
    const client = a.client.localeCompare(b.client, undefined, {
      sensitivity: "base",
    });
    if (client !== 0) return client;
    return a.title.localeCompare(b.title, undefined, { sensitivity: "base" });
  });
}

// ---------------------------------------------------------------------------
// Income Tax e-Proceedings
// ---------------------------------------------------------------------------

export type ItKpiKey =
  | "cases"
  | "open_cases"
  | "fresh_notices"
  | "due7"
  | "due15"
  | "under_appeal"
  | "overdue_limitations";

export const IT_KPI_KEYS: ItKpiKey[] = [
  "cases",
  "open_cases",
  "fresh_notices",
  "due7",
  "due15",
  "under_appeal",
  "overdue_limitations",
];

export function isItKpiKey(value: string | null): value is ItKpiKey {
  return Boolean(value) && IT_KPI_KEYS.includes(value as ItKpiKey);
}

export function isUnrepliedItDoc(doc: EprocDoc): boolean {
  return (
    (doc.kind === "notice" || doc.kind === "penalty") &&
    (doc.status === "Open" || doc.status === "Overdue")
  );
}

function itDocDeadlineDays(doc: EprocDoc, today: string): number | null {
  const deadline = parsePortalDate(doc.reply_deadline);
  if (!deadline) return null;
  return daysBetweenIso(today, deadline);
}

export function itCaseMatchesKpi(
  caseItem: EprocCase,
  key: ItKpiKey,
  today: string = todayIso(),
): boolean {
  if (key === "cases") return true;
  if (key === "open_cases") return Boolean(caseItem.case_open);
  if (key === "under_appeal") {
    return (
      Boolean(caseItem.case_open) &&
      (caseItem.appeals ?? []).some((appeal) => appeal.status === "Pending")
    );
  }
  if (key === "overdue_limitations") {
    return (caseItem.limitations ?? []).some((row) => row.status === "Overdue");
  }
  const unreplied = (caseItem.docs ?? []).filter(isUnrepliedItDoc);
  if (key === "fresh_notices") {
    return unreplied.some((doc) => {
      const days = itDocDeadlineDays(doc, today);
      return doc.status !== "Overdue" && (days === null || days > 15);
    });
  }
  if (key === "due7") {
    return unreplied.some((doc) => {
      const days = itDocDeadlineDays(doc, today);
      return days !== null && days >= 0 && days <= 7;
    });
  }
  if (key === "due15") {
    return unreplied.some((doc) => {
      const days = itDocDeadlineDays(doc, today);
      return days !== null && days >= 0 && days <= 15;
    });
  }
  return true;
}

export function buildItActionQueue(
  cases: EprocCase[],
  today: string = todayIso(),
): TriageActionItem[] {
  const items: TriageActionItem[] = [];
  for (const caseItem of cases) {
    if (!caseItem.case_open) continue;
    const client = caseItem.name || caseItem.pan || caseItem.id;
    for (const doc of caseItem.docs ?? []) {
      if (!isUnrepliedItDoc(doc)) continue;
      const deadlineIso = parsePortalDate(doc.reply_deadline);
      const days = deadlineIso ? daysBetweenIso(today, deadlineIso) : null;
      const due = dueStatusFromDays(days);
      const section = (doc.section || "").trim();
      const proceeding = caseItem.proc_name || "Income Tax proceeding";
      const title = section
        ? `${proceeding} · Section ${section}`
        : `${proceeding} · ${doc.title || "Notice"}`;
      const metaParts = [
        doc.title,
        caseItem.year_label,
        doc.urg ? `${doc.urg} priority` : "",
      ].filter(Boolean);
      items.push({
        id: `${caseItem.id}:${doc.id}`,
        caseId: caseItem.id,
        client,
        title,
        meta: metaParts.join(" · "),
        deadline: deadlineText(doc.reply_deadline || "", deadlineIso),
        dueLabel: due.label,
        tone: due.tone,
        sortDays: days,
      });
    }
  }
  return sortQueue(items);
}

/** Earliest open-notice deadline for a case row; null when nothing is due. */
export function itCaseDueSummary(
  caseItem: EprocCase,
  today: string = todayIso(),
): TriageDueSummary | null {
  if (!caseItem.case_open) return null;
  const unreplied = (caseItem.docs ?? []).filter(isUnrepliedItDoc);
  if (unreplied.length === 0) return null;
  let earliest: number | null = null;
  let undated = false;
  for (const doc of unreplied) {
    const days = itDocDeadlineDays(doc, today);
    if (days === null) {
      undated = true;
      continue;
    }
    if (earliest === null || days < earliest) earliest = days;
  }
  if (earliest !== null) return dueStatusFromDays(earliest);
  return undated ? dueStatusFromDays(null) : null;
}

// ---------------------------------------------------------------------------
// GST Notices & Orders
// ---------------------------------------------------------------------------

export type GstKpiKey =
  | "total"
  | "open_cases"
  | "fresh_notices"
  | "due7"
  | "due15"
  | "overdue"
  | "orders"
  | "replied"
  | "under_appeal"
  | "closed_by_order"
  | "remanded"
  | "overdue_limitations";

export const GST_KPI_KEYS: GstKpiKey[] = [
  "total",
  "open_cases",
  "fresh_notices",
  "due7",
  "due15",
  "overdue",
  "orders",
  "replied",
  "under_appeal",
  "closed_by_order",
  "remanded",
  "overdue_limitations",
];

export function isGstKpiKey(value: string | null): value is GstKpiKey {
  return Boolean(value) && GST_KPI_KEYS.includes(value as GstKpiKey);
}

export function gstDueIso(caseItem: GstProceedingCase): string | null {
  for (const value of [caseItem.due, caseItem.reply_due_date, caseItem.payment_due_date]) {
    const parsed = parsePortalDate(value);
    if (parsed) return parsed;
  }
  return null;
}

type GstNoticeBucket = "" | "fresh" | "due7" | "due15";

function gstNoticeBucket(caseItem: GstProceedingCase, today: string): GstNoticeBucket {
  if (caseItem.is_order || caseItem.responded || !caseItem.case_open) return "";
  const due = gstDueIso(caseItem);
  if (!due) return "fresh";
  const days = daysBetweenIso(today, due);
  if (days === null || days < 0) return "";
  if (days <= 7) return "due7";
  if (days <= 15) return "due15";
  return "fresh";
}

export function gstCaseMatchesKpi(
  caseItem: GstProceedingCase,
  key: GstKpiKey,
  today: string = todayIso(),
): boolean {
  if (key === "total") return true;
  if (key === "open_cases") return Boolean(caseItem.case_open);
  if (key === "fresh_notices" || key === "due7" || key === "due15") {
    return (
      gstNoticeBucket(caseItem, today) ===
      key.replace("fresh_notices", "fresh")
    );
  }
  if (key === "overdue") {
    const due = gstDueIso(caseItem);
    if (!due) return false;
    const days = daysBetweenIso(today, due);
    return (
      Boolean(caseItem.case_open) &&
      !caseItem.responded &&
      !caseItem.is_order &&
      days !== null &&
      days < 0
    );
  }
  if (key === "orders") return Boolean(caseItem.is_order);
  if (key === "replied") return Boolean(caseItem.responded);
  if (key === "under_appeal") {
    return Boolean(caseItem.case_open) && Boolean(caseItem.has_appeal_order);
  }
  if (key === "closed_by_order") {
    return Boolean(caseItem.portal_closed) && !caseItem.case_open;
  }
  if (key === "remanded") {
    return Boolean(caseItem.remanded) && Boolean(caseItem.case_open);
  }
  if (key === "overdue_limitations") {
    return (caseItem.limitations ?? []).some((row) => row.status === "Overdue");
  }
  return true;
}

export function buildGstActionQueue(
  cases: GstProceedingCase[],
  today: string = todayIso(),
): TriageActionItem[] {
  const items: TriageActionItem[] = [];
  for (const caseItem of cases) {
    if (!caseItem.case_open || caseItem.responded || caseItem.is_order) continue;
    const deadlineIso = gstDueIso(caseItem);
    const days = deadlineIso ? daysBetweenIso(today, deadlineIso) : null;
    const due = dueStatusFromDays(days);
    const section = (caseItem.section || "").trim();
    const notice = caseItem.notice_type || caseItem.title || "GST notice";
    const title = section ? `${notice} · Section ${section}` : notice;
    const metaParts = [
      caseItem.title && caseItem.title !== notice ? caseItem.title : "",
      caseItem.reference || caseItem.case_id,
      caseItem.amount_value > 0 ? caseItem.amount : "",
    ].filter(Boolean);
    items.push({
      id: caseItem.id,
      caseId: caseItem.id,
      client: caseItem.client_name || caseItem.gstin || "Client",
      title,
      meta: metaParts.join(" · "),
      deadline: deadlineText(caseItem.due || "", deadlineIso),
      dueLabel: due.label,
      tone: due.tone,
      sortDays: days,
    });
  }
  return sortQueue(items);
}

export function gstCaseDueSummary(
  caseItem: GstProceedingCase,
  today: string = todayIso(),
): TriageDueSummary | null {
  if (!caseItem.case_open) return null;
  if (caseItem.responded) return null;
  if (!caseItem.is_order) {
    const due = gstDueIso(caseItem);
    if (!due) return dueStatusFromDays(null);
    return dueStatusFromDays(daysBetweenIso(today, due));
  }
  const payment = parsePortalDate(caseItem.payment_due_date);
  if (!payment) return null;
  return dueStatusFromDays(daysBetweenIso(today, payment));
}
