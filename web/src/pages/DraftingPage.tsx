import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Download,
  Eye,
  Link2,
  PanelRightClose,
  PanelRightOpen,
  Pencil,
  Plus,
  Printer,
  RefreshCw,
  Save,
  Trash2,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import {
  queryKeys,
  useDraftingDraft,
  useDraftingOverview,
  useLitigation,
} from "@/lib/hooks";
import {
  daysBetweenIso,
  formatDisplayDate,
  parsePortalDate,
  todayIso,
} from "@/lib/notice-triage";
import type {
  DraftingDraft,
  DraftingStandard,
  LitigationCase,
  LitigationOverviewResponse,
} from "@/types";

type ViewMode = "split" | "editor" | "preview";
type RightTab = "sources" | "standards" | "checklist";
type SaveState = "idle" | "saving" | "saved" | "error";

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

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function countWords(text: string): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}

function bracketPlaceholders(text: string): string[] {
  const matches = text.match(/\[[^\[\]\n]*[A-Za-z][^\[\]\n]*\]/g) ?? [];
  return Array.from(new Set(matches)).filter((token) => {
    const index = text.indexOf(token);
    return text[index + token.length] !== "(";
  });
}

function hasVerificationClause(text: string): boolean {
  return /\b(verification|verified|solemnly|declare|declaration|true to the best|signature|signed)\b/i.test(
    text,
  );
}

function hasFilingDate(text: string): boolean {
  return (
    /\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b/.test(text) ||
    /\b\d{1,2}[-/ ](?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[-/ ]\d{2,4}\b/i.test(
      text,
    ) ||
    /\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b/.test(text)
  );
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function downloadTextFile(filename: string, content: string, mime: string) {
  try {
    if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") return;
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  } catch {
    // Download is best-effort in restricted environments.
  }
}

function safeFilename(title: string): string {
  const base = title.trim().replace(/[^a-zA-Z0-9 _-]+/g, "").replace(/\s+/g, "-");
  return base || "draft";
}

interface InsertResult {
  value: string;
  start: number;
  end: number;
}

function insertAtCursor(
  textarea: HTMLTextAreaElement | null,
  before: string,
  after: string,
  placeholder = "",
): InsertResult | null {
  if (!textarea) return null;
  const start = textarea.selectionStart ?? textarea.value.length;
  const end = textarea.selectionEnd ?? start;
  const selected = textarea.value.slice(start, end);
  const inner = selected || placeholder;
  const value =
    textarea.value.slice(0, start) + before + inner + after + textarea.value.slice(end);
  const caretStart = start + before.length;
  return { value, start: caretStart, end: caretStart + inner.length };
}

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|\*[^*]+\*)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    const key = `${keyPrefix}-inline-${index}`;
    index += 1;
    if (token.startsWith("**") && token.endsWith("**")) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("*") && token.endsWith("*")) {
      nodes.push(<em key={key}>{token.slice(1, -1)}</em>);
    } else {
      nodes.push(token);
    }
    lastIndex = match.index + token.length;
  }
  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

function splitTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}

function renderMarkdown(content: string): ReactNode[] {
  const lines = content.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;
  let blockKey = 0;
  const isTableSeparator = (line: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);

  while (index < lines.length) {
    const line = lines[index];
    const key = `md-${blockKey}`;
    if (!line.trim()) {
      index += 1;
      continue;
    }
    if (/^###\s+/.test(line)) {
      blocks.push(<h3 key={key} className="mt-4 mb-1 text-base font-semibold">{renderInline(line.replace(/^###\s+/, ""), key)}</h3>);
      blockKey += 1;
      index += 1;
      continue;
    }
    if (/^##\s+/.test(line)) {
      blocks.push(<h2 key={key} className="mt-5 mb-2 text-lg font-semibold">{renderInline(line.replace(/^##\s+/, ""), key)}</h2>);
      blockKey += 1;
      index += 1;
      continue;
    }
    if (/^#\s+/.test(line)) {
      blocks.push(<h1 key={key} className="mt-2 mb-3 text-xl font-semibold">{renderInline(line.replace(/^#\s+/, ""), key)}</h1>);
      blockKey += 1;
      index += 1;
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && /^\s*[-*]\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^\s*[-*]\s+/, ""));
        index += 1;
      }
      blocks.push(
        <ul key={key} className="my-2 list-disc space-y-1 pl-5">
          {items.map((item, itemIndex) => (
            <li key={`${key}-li-${itemIndex}`}>{renderInline(item, `${key}-li-${itemIndex}`)}</li>
          ))}
        </ul>,
      );
      blockKey += 1;
      continue;
    }
    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && /^\s*\d+\.\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^\s*\d+\.\s+/, ""));
        index += 1;
      }
      blocks.push(
        <ol key={key} className="my-2 list-decimal space-y-1 pl-5">
          {items.map((item, itemIndex) => (
            <li key={`${key}-oli-${itemIndex}`}>{renderInline(item, `${key}-oli-${itemIndex}`)}</li>
          ))}
        </ol>,
      );
      blockKey += 1;
      continue;
    }
    if (line.includes("|") && index + 1 < lines.length && isTableSeparator(lines[index + 1])) {
      const header = splitTableRow(line);
      index += 2;
      const rows: string[][] = [];
      while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
        rows.push(splitTableRow(lines[index]));
        index += 1;
      }
      blocks.push(
        <div key={key} className="my-3 overflow-x-auto">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr>
                {header.map((cell, cellIndex) => (
                  <th key={`${key}-th-${cellIndex}`} className="border border-border bg-muted px-2 py-1 text-left font-medium">
                    {renderInline(cell, `${key}-th-${cellIndex}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={`${key}-tr-${rowIndex}`}>
                  {row.map((cell, cellIndex) => (
                    <td key={`${key}-td-${rowIndex}-${cellIndex}`} className="border border-border px-2 py-1 align-top">
                      {renderInline(cell, `${key}-td-${rowIndex}-${cellIndex}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      blockKey += 1;
      continue;
    }
    const paragraph: string[] = [];
    while (
      index < lines.length &&
      lines[index].trim() &&
      !/^(#{1,3})\s+/.test(lines[index]) &&
      !/^\s*[-*]\s+/.test(lines[index]) &&
      !/^\s*\d+\.\s+/.test(lines[index]) &&
      !(lines[index].includes("|") && index + 1 < lines.length && isTableSeparator(lines[index + 1]))
    ) {
      paragraph.push(lines[index]);
      index += 1;
    }
    blocks.push(
      <p key={key} className="my-2 leading-relaxed">
        {renderInline(paragraph.join(" "), key)}
      </p>,
    );
    blockKey += 1;
  }
  return blocks;
}

function linkedCaseFor(
  litigation: LitigationOverviewResponse | undefined,
  caseUid: string,
): LitigationCase | undefined {
  if (!litigation || !caseUid) return undefined;
  return litigation.cases.find((item) => item.uid === caseUid);
}

function caseHistoryEntries(
  litigation: LitigationOverviewResponse | undefined,
  caseUid: string,
) {
  if (!litigation || !caseUid) return [];
  const entries = [];
  for (const [key, list] of Object.entries(litigation.history ?? {})) {
    if (key === caseUid || key.startsWith(`${caseUid}#`)) {
      entries.push(...(list ?? []));
    }
  }
  return entries;
}

function openCaseHref(litigationCase: LitigationCase): string {
  const nativeId = encodeURIComponent(litigationCase.native_id);
  if (litigationCase.module === "it") {
    return `/income-tax/proceedings?case=${nativeId}`;
  }
  if (litigationCase.module === "gst") {
    return `/gst/proceedings?case=${nativeId}`;
  }
  return "/litigation";
}

function linkedLabel(
  litigation: LitigationOverviewResponse | undefined,
  caseUid: string,
  matterId: string,
): string {
  const linkedCase = linkedCaseFor(litigation, caseUid);
  if (linkedCase) {
    return `${linkedCase.module_label} · ${linkedCase.client_name} · ${linkedCase.title}`;
  }
  if (caseUid) return caseUid;
  if (matterId && litigation) {
    const matter = litigation.matters.find((item) => item.id === matterId);
    if (matter) return `Matter · ${matter.client_name} · ${matter.title}`;
  }
  if (matterId) return `Matter ${matterId}`;
  return "No case or matter linked";
}

export function DraftingPage() {
  const queryClient = useQueryClient();
  const overviewQuery = useDraftingOverview();
  const litigationQuery = useLitigation();

  const [selectedDraftId, setSelectedDraftId] = useState<string | null>(null);
  const draftQuery = useDraftingDraft(selectedDraftId, Boolean(selectedDraftId));

  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const [linkCaseUid, setLinkCaseUid] = useState("");
  const [linkMatterId, setLinkMatterId] = useState("");

  const [viewMode, setViewMode] = useState<ViewMode>("split");
  const [editorPct, setEditorPct] = useState(55);
  const [rightWidth, setRightWidth] = useState(360);
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [rightTab, setRightTab] = useState<RightTab>("sources");
  const [exportOpen, setExportOpen] = useState(false);
  const [showTemplatePicker, setShowTemplatePicker] = useState(false);

  const [snapshotLabel, setSnapshotLabel] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [findText, setFindText] = useState("");
  const [replaceText, setReplaceText] = useState("");
  const [standardChoice, setStandardChoice] = useState("");

  const [hearingDate, setHearingDate] = useState("");
  const [hearingFeedback, setHearingFeedback] = useState<string | null>(null);
  const [hearingError, setHearingError] = useState<string | null>(null);
  const [noteText, setNoteText] = useState("");
  const [noteFeedback, setNoteFeedback] = useState<string | null>(null);
  const [noteError, setNoteError] = useState<string | null>(null);
  const [helperMessage, setHelperMessage] = useState<string | null>(null);

  const editorRef = useRef<HTMLTextAreaElement | null>(null);
  const workspaceRef = useRef<HTMLDivElement | null>(null);
  const templateRef = useRef<HTMLDivElement | null>(null);
  const loadedDraftIdRef = useRef<string | null>(null);

  const overview = overviewQuery.data;
  const litigation = litigationQuery.data;
  const rawDraft = draftQuery.data?.draft;
  const draft: DraftingDraft | null =
    rawDraft && rawDraft.id === selectedDraftId ? rawDraft : null;

  // Auto-select the first draft when nothing is selected.
  useEffect(() => {
    if (selectedDraftId) return;
    const first = overview?.drafts?.[0];
    if (first) setSelectedDraftId(first.id);
  }, [overview, selectedDraftId]);

  // Sync local editor state only when a different draft is loaded.
  useEffect(() => {
    if (!rawDraft) return;
    if (rawDraft.id !== selectedDraftId) return;
    if (loadedDraftIdRef.current === rawDraft.id) return;
    loadedDraftIdRef.current = rawDraft.id;
    setTitle(rawDraft.title);
    setContent(rawDraft.content);
    setDirty(false);
    setSaveState("idle");
    setSaveError(null);
    setLinkCaseUid(rawDraft.case_uid || "");
    setLinkMatterId(rawDraft.matter_id || "");
    setSnapshotLabel("");
    setConfirmDelete(false);
    setHelperMessage(null);
  }, [rawDraft, selectedDraftId]);

  const saveMutation = useMutation({
    mutationFn: (payload: { id: string; title: string; content: string }) =>
      api.updateDraftingDraft(payload.id, {
        title: payload.title,
        content: payload.content,
      }),
  });

  const handleSave = useCallback(async () => {
    const id = selectedDraftId;
    if (!id) return;
    const nextTitle = title.trim() ? title : "Untitled draft";
    setSaveState("saving");
    setSaveError(null);
    try {
      const result = await saveMutation.mutateAsync({
        id,
        title: nextTitle,
        content,
      });
      queryClient.setQueryData(queryKeys.draftingDraft(id), result);
      if (nextTitle !== title) setTitle(nextTitle);
      setDirty(false);
      setSaveState("saved");
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingDraft(id) });
    } catch (error) {
      setSaveState("error");
      setSaveError(errorText(error, "Could not save the draft."));
    }
  }, [content, queryClient, saveMutation, selectedDraftId, title]);

  // Debounced autosave after edits.
  useEffect(() => {
    if (!dirty || !selectedDraftId) return;
    if (loadedDraftIdRef.current !== selectedDraftId) return;
    if (saveState === "saving" || saveState === "error") return;
    const timer = window.setTimeout(() => {
      void handleSave();
    }, 1200);
    return () => window.clearTimeout(timer);
  }, [dirty, handleSave, saveState, selectedDraftId]);

  const createMutation = useMutation({
    mutationFn: (body: {
      title?: string;
      case_uid?: string;
      matter_id?: string;
      template_code?: string;
      content?: string;
    }) => api.createDraftingDraft(body),
    onSuccess: (result) => {
      const created = result.draft;
      loadedDraftIdRef.current = null;
      queryClient.setQueryData(queryKeys.draftingDraft(created.id), result);
      setSelectedDraftId(created.id);
      setActionError(null);
      setActionMessage(created.template_code ? "Draft created from template." : "Blank draft created.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
    },
    onError: (error) => {
      setActionError(errorText(error, "Could not create the draft."));
    },
  });

  const linkMutation = useMutation({
    mutationFn: (payload: { id: string; case_uid: string; matter_id: string }) =>
      api.updateDraftingDraft(payload.id, {
        case_uid: payload.case_uid,
        matter_id: payload.matter_id,
      }),
    onSuccess: (result) => {
      queryClient.setQueryData(queryKeys.draftingDraft(result.draft.id), result);
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
      setActionError(null);
    },
    onError: (error) => {
      setActionError(errorText(error, "Could not update the draft link."));
    },
  });

  const snapshotMutation = useMutation({
    mutationFn: (payload: { id: string; label: string }) =>
      api.createDraftingSnapshot(payload.id, payload.label),
    onSuccess: (result) => {
      queryClient.setQueryData(queryKeys.draftingDraft(result.draft.id), result);
      setSnapshotLabel("");
      setActionError(null);
      setActionMessage("Snapshot saved.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
    },
    onError: (error) => {
      setActionError(errorText(error, "Could not save a snapshot."));
    },
  });

  const restoreMutation = useMutation({
    mutationFn: (payload: { id: string; snapshotId: string }) =>
      api.restoreDraftingSnapshot(payload.id, payload.snapshotId),
    onSuccess: (result) => {
      const restored = result.draft;
      queryClient.setQueryData(queryKeys.draftingDraft(restored.id), result);
      setTitle(restored.title);
      setContent(restored.content);
      setDirty(false);
      setSaveState("saved");
      setSaveError(null);
      setActionError(null);
      setActionMessage("Snapshot restored.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingDraft(restored.id) });
    },
    onError: (error) => {
      setActionError(errorText(error, "Could not restore the snapshot."));
    },
  });

  const duplicateMutation = useMutation({
    mutationFn: (id: string) => api.duplicateDraftingDraft(id),
    onSuccess: (result) => {
      const copy = result.draft;
      loadedDraftIdRef.current = null;
      queryClient.setQueryData(queryKeys.draftingDraft(copy.id), result);
      setSelectedDraftId(copy.id);
      setActionError(null);
      setActionMessage("Draft duplicated.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
    },
    onError: (error) => {
      setActionError(errorText(error, "Could not duplicate the draft."));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteDraftingDraft(id),
    onSuccess: (_result, id) => {
      queryClient.removeQueries({ queryKey: queryKeys.draftingDraft(id) });
      loadedDraftIdRef.current = null;
      setSelectedDraftId(null);
      setConfirmDelete(false);
      setDirty(false);
      setSaveState("idle");
      setActionError(null);
      setActionMessage("Draft deleted.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
    },
    onError: (error) => {
      setActionError(errorText(error, "Could not delete the draft."));
    },
  });

  const hearingMutation = useMutation({
    mutationFn: (payload: { case_uid: string; date_label: string }) =>
      api.addLitigationHearing(payload),
    onSuccess: () => {
      setHearingDate("");
      setHearingError(null);
      setHearingFeedback("Hearing added.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.litigation });
    },
    onError: (error) => {
      setHearingFeedback(null);
      setHearingError(errorText(error, "Could not add the hearing."));
    },
  });

  const noteMutation = useMutation({
    mutationFn: (payload: { case_uid: string; note: string }) =>
      api.addLitigationNote(payload),
    onSuccess: () => {
      setNoteText("");
      setNoteError(null);
      setNoteFeedback("Note added.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.litigation });
    },
    onError: (error) => {
      setNoteFeedback(null);
      setNoteError(errorText(error, "Could not add the note."));
    },
  });

  const selectedCase = useMemo(
    () => linkedCaseFor(litigation, linkCaseUid),
    [litigation, linkCaseUid],
  );
  const words = useMemo(() => countWords(content), [content]);
  const placeholders = useMemo(() => {
    const matches = content.match(/\{\{[^{}]+\}\}/g) ?? [];
    return Array.from(new Set(matches));
  }, [content]);
  const bracketFields = useMemo(() => bracketPlaceholders(content), [content]);
  const verificationOk = useMemo(() => hasVerificationClause(content), [content]);
  const filingDateOk = useMemo(() => hasFilingDate(content), [content]);
  const verificationStandard = useMemo(
    () =>
      (overview?.standards ?? []).find((standard) =>
        /verif|declar|signature/i.test(
          `${standard.title} ${standard.kind} ${standard.text}`,
        ),
      ) ?? null,
    [overview?.standards],
  );
  const selectedCaseDeadline = useMemo(() => {
    const iso = parsePortalDate(
      selectedCase?.due_date || selectedCase?.due || "",
    );
    if (!iso) return null;
    const days = daysBetweenIso(todayIso(), iso);
    return { iso, days, label: formatDisplayDate(iso) };
  }, [selectedCase]);
  const linkedCaseAtRisk =
    selectedCaseDeadline !== null &&
    selectedCaseDeadline.days !== null &&
    selectedCaseDeadline.days <= 7;
  const checklistWarnings =
    (placeholders.length > 0 ? 1 : 0) +
    (bracketFields.length > 0 ? 1 : 0) +
    (!content.trim() ? 1 : 0) +
    (!title.trim() ? 1 : 0) +
    (!linkCaseUid && !linkMatterId ? 1 : 0) +
    (!verificationOk ? 1 : 0) +
    (!filingDateOk ? 1 : 0) +
    (linkedCaseAtRisk ? 1 : 0) +
    (dirty || saveState === "error" ? 1 : 0);

  const markDirty = () => {
    setDirty(true);
    if (saveState === "error") setSaveError(null);
    setSaveState("idle");
  };

  const applyFormat = (before: string, after: string, placeholder = "") => {
    const element = editorRef.current;
    const textarea =
      element ??
      ({
        value: content,
        selectionStart: content.length,
        selectionEnd: content.length,
      } as unknown as HTMLTextAreaElement);
    const result = insertAtCursor(textarea, before, after, placeholder);
    if (!result) {
      setContent(content + before + placeholder + after);
      markDirty();
      return;
    }
    setContent(result.value);
    markDirty();
    const caretStart = result.start;
    const caretEnd = result.end;
    window.setTimeout(() => {
      const node = editorRef.current;
      if (node) {
        node.focus();
        try {
          node.setSelectionRange(caretStart, caretEnd);
        } catch {
          // Selection is not supported in some environments.
        }
      }
    }, 0);
  };

  const insertPlainAtCursor = (text: string) => {
    const element = editorRef.current;
    if (element) {
      const start = element.selectionStart ?? element.value.length;
      const end = element.selectionEnd ?? start;
      const next = element.value.slice(0, start) + text + element.value.slice(end);
      setContent(next);
      markDirty();
      const caret = start + text.length;
      window.setTimeout(() => {
        const node = editorRef.current;
        if (node) {
          node.focus();
          try {
            node.setSelectionRange(caret, caret);
          } catch {
            // Ignore selection issues.
          }
        }
      }, 0);
    } else {
      setContent(content + text);
      markDirty();
    }
  };

  const jumpToPlaceholder = (token: string) => {
    const index = content.indexOf(token);
    if (index < 0) return;
    if (viewMode === "preview") setViewMode("split");
    setHelperMessage(null);
    window.setTimeout(() => {
      const node = editorRef.current;
      if (!node) return;
      node.focus();
      try {
        node.setSelectionRange(index, index + token.length);
      } catch {
        // Selection is not supported in some environments.
      }
      node.scrollIntoView?.({ block: "center" });
    }, 0);
  };

  const appendBlock = (block: string) => {
    setContent((previous) => `${previous}\n\n${block}\n`);
    markDirty();
  };

  const handleKeyDown = (event: ReactKeyboardEvent) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      void handleSave();
    }
  };

  const handleNewFromTemplate = () => {
    setShowTemplatePicker(true);
    templateRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  };

  const handleUseTemplate = (templateCode: string) => {
    const currentCaseUid = linkCaseUid || "";
    const currentMatterId = linkMatterId || "";
    createMutation.mutate({
      template_code: templateCode,
      case_uid: currentCaseUid || undefined,
      matter_id: currentMatterId || undefined,
    });
  };

  const handleNewBlankDraft = () => {
    createMutation.mutate({ title: "Untitled draft", content: "" });
  };

  const handleSelectDraft = (id: string) => {
    setSelectedDraftId(id);
    setSnapshotLabel("");
    setConfirmDelete(false);
    setActionMessage(null);
    setHelperMessage(null);
  };

  const handleSaveSnapshot = () => {
    if (!selectedDraftId) return;
    snapshotMutation.mutate({ id: selectedDraftId, label: snapshotLabel.trim() });
  };

  const handleRestoreSnapshot = (snapshotId: string) => {
    if (!selectedDraftId) return;
    restoreMutation.mutate({ id: selectedDraftId, snapshotId });
  };

  const handleDuplicate = () => {
    if (!selectedDraftId) return;
    duplicateMutation.mutate(selectedDraftId);
  };

  const handleDelete = () => {
    if (!selectedDraftId) return;
    deleteMutation.mutate(selectedDraftId);
  };

  const handleCaseLinkChange = (nextCaseUid: string) => {
    setLinkCaseUid(nextCaseUid);
    if (!selectedDraftId) return;
    linkMutation.mutate({
      id: selectedDraftId,
      case_uid: nextCaseUid,
      matter_id: linkMatterId,
    });
  };

  const handleMatterLinkChange = (nextMatterId: string) => {
    setLinkMatterId(nextMatterId);
    if (!selectedDraftId) return;
    linkMutation.mutate({
      id: selectedDraftId,
      case_uid: linkCaseUid,
      matter_id: nextMatterId,
    });
  };

  const handleReplaceAll = () => {
    if (!findText) return;
    if (!content.includes(findText)) {
      setActionMessage("No matching text found.");
      return;
    }
    setContent(content.split(findText).join(replaceText));
    markDirty();
  };

  const handleInsertStandard = (standard: DraftingStandard) => {
    appendBlock(standard.text);
    setStandardChoice("");
  };

  const handleExportMarkdown = () => {
    downloadTextFile(`${safeFilename(title)}.md`, content, "text/markdown;charset=utf-8");
    setExportOpen(false);
  };

  const handleExportHtml = () => {
    const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>${escapeHtml(title || "Draft")}</title>
</head>
<body>
<h1>${escapeHtml(title || "Draft")}</h1>
<pre style="white-space: pre-wrap; font-family: Georgia, serif;">${escapeHtml(content)}</pre>
</body>
</html>
`;
    downloadTextFile(`${safeFilename(title)}.html`, html, "text/html;charset=utf-8");
    setExportOpen(false);
  };

  const handlePrint = () => {
    setExportOpen(false);
    if (typeof window !== "undefined" && typeof window.print === "function") {
      window.print();
    }
  };

  // Drag resizing helpers.
  const startEditorDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    const startX = event.clientX;
    const startPct = editorPct;
    const width = workspaceRef.current?.clientWidth || 900;
    const onMove = (moveEvent: PointerEvent) => {
      const delta = ((moveEvent.clientX - startX) / width) * 100;
      setEditorPct(clamp(startPct + delta, 20, 80));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const startRightDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = rightWidth;
    const onMove = (moveEvent: PointerEvent) => {
      const delta = startX - moveEvent.clientX;
      setRightWidth(clamp(startWidth + delta, 240, 560));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const handleInsertListOfDates = () => {
    if (!selectedCase) {
      setHelperMessage("Link a case to build a list of dates.");
      return;
    }
    const lines: string[] = [];
    for (const event of litigation?.events ?? []) {
      if (!event.visible || event.case_uid !== selectedCase.uid) continue;
      lines.push(
        `- ${event.date || "Date not set"} — ${event.kind_label || event.kind}: ${event.title}`,
      );
    }
    for (const entry of caseHistoryEntries(litigation, selectedCase.uid)) {
      lines.push(
        `- ${entry.ts || "Time not set"} — ${HISTORY_LABELS[entry.action] ?? entry.action}: ${entry.label}`,
      );
    }
    const body = lines.length ? lines.join("\n") : "- No dated entries yet.";
    appendBlock(`## List of dates\n\n${body}`);
    setHelperMessage("Inserted list of dates from linked case.");
  };

  const handleInsertCaseSummary = () => {
    if (!selectedCase) {
      setHelperMessage("Link a case to build a case summary.");
      return;
    }
    const lines = [
      "## Case summary",
      "",
      `- Client: ${selectedCase.client_name}`,
      `- PAN / ID: ${selectedCase.client_pan}`,
      `- Module: ${selectedCase.module_label}`,
      `- Assessment year / period: ${selectedCase.assessment_year || "Not set"}`,
      `- Notice / proceeding: ${selectedCase.title}`,
      `- Status: ${selectedCase.status}`,
      `- Urgency: ${selectedCase.urgency}`,
      `- Issued: ${selectedCase.issued || "Not set"}`,
      `- Due: ${selectedCase.due || "Not set"}`,
    ];
    if (selectedCase.has_limitation) {
      lines.push(`- Limitation: ${selectedCase.limitation || "Not set"}`);
    }
    appendBlock(lines.join("\n"));
    setHelperMessage("Inserted case summary from linked case.");
  };

  const statusLabel = !selectedDraftId
    ? null
    : saveState === "saving"
      ? "Saving..."
      : saveState === "error"
        ? `Save failed: ${saveError ?? "Unknown error"}`
        : dirty
          ? "Unsaved changes"
          : "Saved";

  const linkedCaseLabel = selectedCase
    ? `${selectedCase.module_label} · ${selectedCase.client_name}`
    : "";
  const linkedMatter = litigation?.matters.find((item) => item.id === linkMatterId);

  return (
    <div className="flex min-h-full flex-col gap-4" onKeyDown={handleKeyDown}>
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">Litigation Drafting</h1>
            {linkedCaseLabel ? (
              <Badge variant="outline">{linkedCaseLabel}</Badge>
            ) : null}
          </div>
          <p className="text-sm text-muted-foreground">
            Draft, review and export litigation documents linked to your cases and matters.
          </p>
          <Link to="/litigation" className="text-sm text-primary underline-offset-4 hover:underline">
            Back to Litigation
          </Link>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            onClick={() => void handleSave()}
            disabled={!selectedDraftId || !dirty || saveState === "saving"}
          >
            <Save aria-hidden="true" />
            Save
          </Button>
          <Button type="button" variant="outline" onClick={handleNewFromTemplate}>
            <Plus aria-hidden="true" />
            New from template
          </Button>
          <div className="relative">
            <Button
              type="button"
              variant="outline"
              onClick={() => setExportOpen((open) => !open)}
              aria-expanded={exportOpen}
            >
              <Download aria-hidden="true" />
              Export
            </Button>
            {exportOpen ? (
              <div className="absolute right-0 z-20 mt-1 flex w-44 flex-col rounded-md border border-border bg-popover p-1 shadow-md">
                <button
                  type="button"
                  className="rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                  onClick={handleExportMarkdown}
                >
                  Export Markdown
                </button>
                <button
                  type="button"
                  className="rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                  onClick={handleExportHtml}
                >
                  Export HTML
                </button>
                <button
                  type="button"
                  className="rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                  onClick={handlePrint}
                >
                  Print
                </button>
              </div>
            ) : null}
          </div>
        </div>
      </div>

      {overviewQuery.isError ? (
        <Alert variant="destructive">
          <AlertTriangle aria-hidden="true" />
          <AlertTitle>Could not load drafting workspace</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {errorText(overviewQuery.error, "The drafting workspace could not be loaded.")}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void overviewQuery.refetch()}
            >
              <RefreshCw aria-hidden="true" />
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {actionError ? (
        <Alert variant="destructive">
          <AlertTriangle aria-hidden="true" />
          <AlertTitle>Action failed</AlertTitle>
          <AlertDescription>{actionError}</AlertDescription>
        </Alert>
      ) : null}

      {actionMessage ? (
        <p className="text-sm text-muted-foreground" role="status">
          {actionMessage}
        </p>
      ) : null}

      {overviewQuery.isLoading ? (
        <div className="grid gap-4 md:grid-cols-[260px_1fr]">
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-96 w-full" />
        </div>
      ) : null}

      {!overviewQuery.isLoading && overviewQuery.isError && !overview ? null : (
        <div className="flex flex-col gap-4 md:flex-row">
          {/* LEFT SIDEBAR */}
          <aside className="flex w-full shrink-0 flex-col gap-3 md:w-[260px]">
            <Card>
              <CardHeader className="p-3">
                <CardTitle className="text-sm">Drafts</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 p-3 pt-0">
                {overviewQuery.isLoading ? (
                  <Skeleton className="h-16 w-full" />
                ) : (overview?.drafts.length ?? 0) === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No drafts yet. Pick a template below to create your first draft.
                  </p>
                ) : (
                  <ul className="space-y-1">
                    {overview?.drafts.map((item) => (
                      <li key={item.id}>
                        <button
                          type="button"
                          onClick={() => handleSelectDraft(item.id)}
                          aria-current={selectedDraftId === item.id ? "true" : undefined}
                          className={`w-full rounded-md border px-2 py-2 text-left text-sm transition-colors ${
                            selectedDraftId === item.id
                              ? "border-primary bg-muted"
                              : "border-transparent hover:bg-muted"
                          }`}
                        >
                          <span className="block truncate font-medium">{item.title}</span>
                          <span className="block truncate text-xs text-muted-foreground">
                            {linkedLabel(litigation, item.case_uid, item.matter_id)}
                          </span>
                          <span className="block text-xs text-muted-foreground">
                            {item.updated} · {item.word_count} words
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="w-full"
                  onClick={handleNewBlankDraft}
                  disabled={createMutation.isPending}
                >
                  <Plus aria-hidden="true" />
                  New blank draft
                </Button>
              </CardContent>
            </Card>

            <Card ref={templateRef} className={showTemplatePicker ? "ring-2 ring-primary/40" : undefined}>
              <CardHeader className="p-3">
                <CardTitle className="text-sm">Templates</CardTitle>
                <CardDescription className="text-xs">
                  Start from a standard litigation template.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 p-3 pt-0">
                {(overview?.templates ?? []).map((template) => (
                  <div key={template.code} className="rounded-md border border-border p-2">
                    <p className="text-sm font-medium">{template.title}</p>
                    <p className="text-xs text-muted-foreground">{template.forum}</p>
                    <p className="mt-1 text-xs text-muted-foreground">{template.description}</p>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      className="mt-2 w-full"
                      onClick={() => handleUseTemplate(template.code)}
                      disabled={createMutation.isPending}
                    >
                      Use template
                    </Button>
                  </div>
                ))}
                {(overview?.templates.length ?? 0) === 0 ? (
                  <p className="text-sm text-muted-foreground">No templates available.</p>
                ) : null}
              </CardContent>
            </Card>
          </aside>

          {/* CENTER + RIGHT */}
          <div className="flex min-w-0 flex-1 flex-col gap-3 md:flex-row md:items-start">
            <div
              ref={workspaceRef}
              className="flex min-h-[520px] min-w-0 flex-1 flex-col gap-3 md:flex-row md:items-stretch md:gap-0"
            >
              <section
                className="flex min-w-0 flex-col gap-3 md:flex-1"
                style={viewMode === "split" ? { width: `${editorPct}%`, flex: "none" } : undefined}
                aria-label="Draft editor section"
              >
                {!selectedDraftId ? (
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-base">Start a draft</CardTitle>
                      <CardDescription>
                        No drafts yet. Choose a template from the sidebar or create a blank draft.
                      </CardDescription>
                    </CardHeader>
                    <CardContent>
                      <Button type="button" variant="outline" onClick={handleNewFromTemplate}>
                        <Plus aria-hidden="true" />
                        New from template
                      </Button>
                    </CardContent>
                  </Card>
                ) : draftQuery.isLoading || (!draft && !draftQuery.isError) ? (
                  <Skeleton className="h-[420px] w-full" />
                ) : draftQuery.isError && !draft ? (
                  <Alert variant="destructive">
                    <AlertTriangle aria-hidden="true" />
                    <AlertTitle>Could not load draft</AlertTitle>
                    <AlertDescription className="space-y-2">
                      <p>{errorText(draftQuery.error, "The draft could not be loaded.")}</p>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => void draftQuery.refetch()}
                      >
                        <RefreshCw aria-hidden="true" />
                        Try again
                      </Button>
                    </AlertDescription>
                  </Alert>
                ) : (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1" role="group" aria-label="View mode">
                        <Button
                          type="button"
                          size="sm"
                          variant={viewMode === "split" ? "default" : "outline"}
                          aria-pressed={viewMode === "split"}
                          onClick={() => setViewMode("split")}
                        >
                          Split
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant={viewMode === "editor" ? "default" : "outline"}
                          aria-pressed={viewMode === "editor"}
                          onClick={() => setViewMode("editor")}
                        >
                          <Pencil aria-hidden="true" />
                          Editor
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant={viewMode === "preview" ? "default" : "outline"}
                          aria-pressed={viewMode === "preview"}
                          onClick={() => setViewMode("preview")}
                        >
                          <Eye aria-hidden="true" />
                          Preview
                        </Button>
                      </div>
                      <p className="text-xs text-muted-foreground" aria-live="polite">
                        {statusLabel}
                      </p>
                    </div>

                    {saveState === "error" && saveError ? (
                      <Alert variant="destructive">
                        <AlertTriangle aria-hidden="true" />
                        <AlertTitle>Could not save draft</AlertTitle>
                        <AlertDescription>{saveError}</AlertDescription>
                      </Alert>
                    ) : null}

                    <div className="flex flex-col gap-2">
                      <Label htmlFor="draft-title">Draft title</Label>
                      <Input
                        id="draft-title"
                        aria-label="Draft title"
                        value={title}
                        onChange={(event) => {
                          setTitle(event.target.value);
                          markDirty();
                        }}
                        placeholder="Untitled draft"
                      />
                    </div>

                    <div className="grid gap-2 sm:grid-cols-2">
                      <div className="space-y-1">
                        <Label htmlFor="draft-case">Linked case</Label>
                        <select
                          id="draft-case"
                          aria-label="Linked case"
                          className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          value={linkCaseUid}
                          onChange={(event) => handleCaseLinkChange(event.target.value)}
                        >
                          <option value="">No case linked</option>
                          {(litigation?.cases ?? []).map((item) => (
                            <option key={item.uid} value={item.uid}>
                              {item.module_label} · {item.client_name} · {item.title}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="draft-matter">Linked matter</Label>
                        <select
                          id="draft-matter"
                          aria-label="Linked matter"
                          className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          value={linkMatterId}
                          onChange={(event) => handleMatterLinkChange(event.target.value)}
                        >
                          <option value="">No matter linked</option>
                          {(litigation?.matters ?? []).map((item) => (
                            <option key={item.id} value={item.id}>
                              {item.client_name} · {item.title}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    {selectedCase || linkedMatter ? (
                      <div className="flex flex-wrap items-center gap-2">
                        {selectedCase ? (
                          <>
                            <Badge variant="outline">
                              <Link2 aria-hidden="true" className="size-3" />
                              {selectedCase.module_label}
                            </Badge>
                            <Badge variant="secondary">{selectedCase.client_name}</Badge>
                            <Badge variant="secondary">{selectedCase.status}</Badge>
                            <Badge variant="warning">{selectedCase.urgency}</Badge>
                          </>
                        ) : null}
                        {linkedMatter ? (
                          <Badge variant="outline">Matter · {linkedMatter.title}</Badge>
                        ) : null}
                      </div>
                    ) : null}

                    <div
                      className="flex flex-wrap items-center gap-1 rounded-md border border-border p-1.5"
                      role="toolbar"
                      aria-label="Formatting toolbar"
                    >
                      <Button type="button" size="sm" variant="ghost" onClick={() => applyFormat("**", "**", "text")}>
                        Bold
                      </Button>
                      <Button type="button" size="sm" variant="ghost" onClick={() => applyFormat("*", "*", "text")}>
                        Italic
                      </Button>
                      <Button type="button" size="sm" variant="ghost" onClick={() => applyFormat("# ", "", "")}>
                        H1
                      </Button>
                      <Button type="button" size="sm" variant="ghost" onClick={() => applyFormat("## ", "", "")}>
                        H2
                      </Button>
                      <Button type="button" size="sm" variant="ghost" onClick={() => applyFormat("- ", "", "")}>
                        Bullet
                      </Button>
                      <Button type="button" size="sm" variant="ghost" onClick={() => applyFormat("1. ", "", "")}>
                        Numbered
                      </Button>
                      <select
                        aria-label="Insert standard clause"
                        className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                        value={standardChoice}
                        onChange={(event) => {
                          const value = event.target.value;
                          setStandardChoice(value);
                          const standard = overview?.standards.find((item) => item.id === value);
                          if (standard) insertPlainAtCursor(`\n\n${standard.text}\n`);
                          setStandardChoice("");
                        }}
                      >
                        <option value="">Insert standard clause</option>
                        {(overview?.standards ?? []).map((standard) => (
                          <option key={standard.id} value={standard.id}>
                            {standard.title}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="flex flex-wrap items-end gap-2">
                      <div className="min-w-[120px] flex-1 space-y-1">
                        <Label htmlFor="find-text" className="text-xs">
                          Find
                        </Label>
                        <Input
                          id="find-text"
                          aria-label="Find text"
                          className="h-8"
                          value={findText}
                          onChange={(event) => setFindText(event.target.value)}
                        />
                      </div>
                      <div className="min-w-[120px] flex-1 space-y-1">
                        <Label htmlFor="replace-text" className="text-xs">
                          Replace with
                        </Label>
                        <Input
                          id="replace-text"
                          aria-label="Replace with"
                          className="h-8"
                          value={replaceText}
                          onChange={(event) => setReplaceText(event.target.value)}
                        />
                      </div>
                      <Button type="button" size="sm" variant="outline" onClick={handleReplaceAll}>
                        Replace all
                      </Button>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={handleSave}
                        disabled={!dirty || saveState === "saving"}
                      >
                        <Save aria-hidden="true" />
                        Save
                      </Button>
                      <span className="text-xs text-muted-foreground">
                        {words} words · {content.length} characters
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 rounded-md border border-border p-2">
                      <div className="flex min-w-[160px] flex-1 items-center gap-2">
                        <Label htmlFor="snapshot-label" className="whitespace-nowrap text-xs">
                          Snapshot label
                        </Label>
                        <Input
                          id="snapshot-label"
                          aria-label="Snapshot label"
                          className="h-8"
                          value={snapshotLabel}
                          onChange={(event) => setSnapshotLabel(event.target.value)}
                          placeholder="Before revisions"
                        />
                      </div>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={handleSaveSnapshot}
                        disabled={snapshotMutation.isPending || !selectedDraftId}
                      >
                        Save snapshot
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={handleDuplicate}
                        disabled={duplicateMutation.isPending || !selectedDraftId}
                      >
                        <Copy aria-hidden="true" />
                        Duplicate
                      </Button>
                      {confirmDelete ? (
                        <>
                          <Button
                            type="button"
                            size="sm"
                            variant="destructive"
                            onClick={handleDelete}
                            disabled={deleteMutation.isPending}
                          >
                            Confirm delete
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            onClick={() => setConfirmDelete(false)}
                          >
                            Cancel
                          </Button>
                        </>
                      ) : (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => setConfirmDelete(true)}
                        >
                          <Trash2 aria-hidden="true" />
                          Delete
                        </Button>
                      )}
                      <Button type="button" size="sm" variant="outline" onClick={handleExportMarkdown}>
                        <Download aria-hidden="true" />
                        Export Markdown
                      </Button>
                      <Button type="button" size="sm" variant="outline" onClick={handleExportHtml}>
                        <Download aria-hidden="true" />
                        Export HTML
                      </Button>
                      <Button type="button" size="sm" variant="outline" onClick={handlePrint}>
                        <Printer aria-hidden="true" />
                        Print
                      </Button>
                    </div>

                    {(draft?.snapshots.length ?? 0) > 0 ? (
                      <div className="rounded-md border border-border p-2">
                        <p className="mb-1 text-xs font-medium text-muted-foreground">
                          Snapshots
                        </p>
                        <ul className="space-y-1">
                          {draft?.snapshots.map((snapshot) => (
                            <li
                              key={snapshot.id}
                              className="flex flex-wrap items-center justify-between gap-2 text-sm"
                            >
                              <span>
                                {snapshot.label || "Snapshot"}{" "}
                                <span className="text-xs text-muted-foreground">
                                  {snapshot.created}
                                </span>
                              </span>
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                onClick={() => handleRestoreSnapshot(snapshot.id)}
                                disabled={restoreMutation.isPending}
                              >
                                Restore
                              </Button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    {viewMode !== "preview" ? (
                      <div className="flex min-h-[320px] flex-col">
                        <Label htmlFor="draft-content" className="mb-1">
                          Draft content
                        </Label>
                        <textarea
                          id="draft-content"
                          ref={editorRef}
                          aria-label="Draft content"
                          className="min-h-[320px] w-full flex-1 resize-y rounded-md border border-input bg-background p-3 font-mono text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          value={content}
                          onChange={(event) => {
                            setContent(event.target.value);
                            markDirty();
                          }}
                          placeholder="Start writing your draft here..."
                        />
                      </div>
                    ) : null}

                    {viewMode === "preview" ? (
                      <div className="rounded-md border border-border p-4">
                        <h2 className="mb-3 text-lg font-semibold">{title || "Untitled draft"}</h2>
                        {content.trim() ? (
                          <div className="space-y-1">{renderMarkdown(content)}</div>
                        ) : (
                          <p className="text-sm text-muted-foreground">Nothing to preview yet.</p>
                        )}
                      </div>
                    ) : null}
                  </>
                )}
              </section>

              {viewMode === "split" && selectedDraftId ? (
                <div
                  role="separator"
                  aria-orientation="vertical"
                  aria-label="Resize editor and preview"
                  aria-valuenow={Math.round(editorPct)}
                  aria-valuemin={20}
                  aria-valuemax={80}
                  tabIndex={0}
                  onPointerDown={startEditorDrag}
                  onKeyDown={(event) => {
                    if (event.key === "ArrowLeft") setEditorPct((value) => clamp(value - 5, 20, 80));
                    if (event.key === "ArrowRight") setEditorPct((value) => clamp(value + 5, 20, 80));
                  }}
                  className="hidden w-2 shrink-0 cursor-col-resize items-center justify-center rounded bg-border/60 hover:bg-border md:flex"
                >
                  <span className="h-8 w-0.5 rounded bg-muted-foreground/40" />
                </div>
              ) : null}

              {viewMode === "split" && selectedDraftId ? (
                <section
                  className="flex min-w-0 flex-1 flex-col gap-2 rounded-md border border-border p-3 md:min-h-[420px]"
                  aria-label="Draft preview"
                >
                  <p className="text-xs font-medium text-muted-foreground">
                    Preview
                  </p>
                  <h2 className="text-lg font-semibold">{title || "Untitled draft"}</h2>
                  {content.trim() ? (
                    <div className="space-y-1">{renderMarkdown(content)}</div>
                  ) : (
                    <p className="text-sm text-muted-foreground">Nothing to preview yet.</p>
                  )}
                </section>
              ) : null}

            </div>

            {!rightCollapsed ? (
              <div
                role="separator"
                aria-orientation="vertical"
                aria-label="Resize right panel"
                aria-valuenow={Math.round(rightWidth)}
                aria-valuemin={240}
                aria-valuemax={560}
                tabIndex={0}
                onPointerDown={startRightDrag}
                onKeyDown={(event) => {
                  if (event.key === "ArrowLeft") setRightWidth((value) => clamp(value + 10, 240, 560));
                  if (event.key === "ArrowRight") setRightWidth((value) => clamp(value - 10, 240, 560));
                }}
                className="hidden w-2 shrink-0 cursor-col-resize items-center justify-center rounded bg-border/60 hover:bg-border md:flex"
              >
                <span className="h-8 w-0.5 rounded bg-muted-foreground/40" />
              </div>
            ) : null}

            {/* RIGHT PANEL */}
            <div className="flex shrink-0 flex-col gap-2">
              <div className="flex items-center justify-end">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setRightCollapsed((value) => !value)}
                  aria-expanded={!rightCollapsed}
                >
                  {rightCollapsed ? (
                    <>
                      <PanelRightOpen aria-hidden="true" />
                      Show panel
                    </>
                  ) : (
                    <>
                      <PanelRightClose aria-hidden="true" />
                      Hide panel
                    </>
                  )}
                </Button>
              </div>
              {!rightCollapsed ? (
                <aside
                  aria-label="Drafting side panel"
                  className="w-full shrink-0 rounded-md border border-border bg-card md:w-auto"
                  style={{ width: rightWidth, maxWidth: "100%" }}
                >
                  <div className="flex flex-wrap gap-1 border-b border-border p-2" role="group" aria-label="Side panel tabs">
                    <Button
                      type="button"
                      size="sm"
                      variant={rightTab === "sources" ? "default" : "outline"}
                      aria-pressed={rightTab === "sources"}
                      onClick={() => setRightTab("sources")}
                    >
                      Sources
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant={rightTab === "standards" ? "default" : "outline"}
                      aria-pressed={rightTab === "standards"}
                      onClick={() => setRightTab("standards")}
                    >
                      Standards
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant={rightTab === "checklist" ? "default" : "outline"}
                      aria-pressed={rightTab === "checklist"}
                      onClick={() => setRightTab("checklist")}
                    >
                      Checklist
                      {checklistWarnings > 0 ? (
                        <span
                          aria-hidden="true"
                          className="ml-1 inline-flex min-w-4 items-center justify-center rounded-full bg-amber-500/20 px-1 text-[10px] font-semibold text-amber-900 dark:text-amber-100"
                        >
                          {checklistWarnings}
                        </span>
                      ) : null}
                    </Button>
                  </div>

                  <div className="max-h-[640px] space-y-3 overflow-y-auto p-3">
                    {rightTab === "sources" ? (
                      <div className="space-y-3">
                        {litigationQuery.isError ? (
                          <p className="rounded-md border border-amber-500/50 bg-amber-50 px-2 py-1.5 text-xs text-amber-900 dark:bg-amber-950/40 dark:text-amber-100">
                            Litigation data could not be loaded. Case links may be incomplete.
                          </p>
                        ) : null}
                        {!selectedCase ? (
                          <p className="text-sm text-muted-foreground">
                            Link a case to see its summary, events, history and hearings here.
                          </p>
                        ) : (
                          <>
                            <div className="space-y-1 rounded-md border border-border p-2 text-sm">
                              <div className="flex items-center justify-between gap-2">
                                <p className="font-medium">{selectedCase.title}</p>
                                <Badge variant="outline">{selectedCase.module_label}</Badge>
                              </div>
                              <p>
                                Client: {selectedCase.client_name} ({selectedCase.client_pan})
                              </p>
                              <p>Module: {selectedCase.module_label}</p>
                              <p>
                                Assessment year / period: {selectedCase.assessment_year || "Not set"}
                              </p>
                              <p>Status: {selectedCase.status}</p>
                              <p>Urgency: {selectedCase.urgency}</p>
                              <p>Issued: {selectedCase.issued || "Not set"}</p>
                              <p>Due: {selectedCase.due || "Not set"}</p>
                              {selectedCase.has_limitation ? (
                                <p>Limitation: {selectedCase.limitation || "Not set"}</p>
                              ) : null}
                              <p className="text-xs italic text-muted-foreground">
                                Computed guidance, not legal advice.
                              </p>
                              <Link
                                to={openCaseHref(selectedCase)}
                                className="inline-block text-sm text-primary underline-offset-4 hover:underline"
                              >
                                Open case
                              </Link>
                            </div>

                            <div>
                              <p className="mb-1 text-xs font-medium text-muted-foreground">
                                Events
                              </p>
                              {(() => {
                                const events = (litigation?.events ?? []).filter(
                                  (event) => event.visible && event.case_uid === selectedCase.uid,
                                );
                                if (events.length === 0) {
                                  return (
                                    <p className="text-sm text-muted-foreground">
                                      No visible events for this case.
                                    </p>
                                  );
                                }
                                return (
                                  <ul className="space-y-1 text-sm">
                                    {events.map((event) => (
                                      <li key={event.eid} className="rounded border border-border px-2 py-1">
                                        <span className="font-medium">{event.title}</span>{" "}
                                        <span className="text-xs text-muted-foreground">
                                          {event.date} · {event.kind_label} · {event.state}
                                        </span>
                                      </li>
                                    ))}
                                  </ul>
                                );
                              })()}
                            </div>

                            <div>
                              <p className="mb-1 text-xs font-medium text-muted-foreground">
                                History
                              </p>
                              {(() => {
                                const entries = caseHistoryEntries(litigation, selectedCase.uid);
                                if (entries.length === 0) {
                                  return (
                                    <p className="text-sm text-muted-foreground">
                                      No history entries yet.
                                    </p>
                                  );
                                }
                                return (
                                  <ul className="space-y-1 text-sm">
                                    {entries.map((entry, entryIndex) => (
                                      <li key={`${entry.ts}-${entryIndex}`} className="rounded border border-border px-2 py-1">
                                        <span className="font-medium">
                                          {HISTORY_LABELS[entry.action] ?? entry.action}
                                        </span>{" "}
                                        <span className="text-xs text-muted-foreground">{entry.ts}</span>
                                        <p className="text-sm">{entry.label}</p>
                                      </li>
                                    ))}
                                  </ul>
                                );
                              })()}
                            </div>

                            <div className="space-y-2">
                              <p className="text-xs font-medium text-muted-foreground">
                                Hearings
                              </p>
                              {(() => {
                                const hearings = litigation?.hearings?.[selectedCase.uid] ?? [];
                                if (hearings.length === 0) {
                                  return (
                                    <p className="text-sm text-muted-foreground">No hearings added.</p>
                                  );
                                }
                                return (
                                  <ul className="space-y-1 text-sm">
                                    {hearings.map((date, dateIndex) => (
                                      <li key={`${date}-${dateIndex}`}>{date}</li>
                                    ))}
                                  </ul>
                                );
                              })()}
                              <div className="flex flex-wrap items-center gap-2">
                                <Input
                                  aria-label="Hearing date"
                                  className="h-8 min-w-[120px] flex-1"
                                  value={hearingDate}
                                  onChange={(event) => setHearingDate(event.target.value)}
                                  placeholder="e.g. 15-Feb-2027"
                                />
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  disabled={hearingMutation.isPending || !hearingDate.trim()}
                                  onClick={() => {
                                    if (!selectedCase || !hearingDate.trim()) return;
                                    hearingMutation.mutate({
                                      case_uid: selectedCase.uid,
                                      date_label: hearingDate.trim(),
                                    });
                                  }}
                                >
                                  Add hearing
                                </Button>
                              </div>
                              {hearingFeedback ? (
                                <p className="text-sm text-emerald-700 dark:text-emerald-300" role="status">
                                  {hearingFeedback}
                                </p>
                              ) : null}
                              {hearingError ? (
                                <p className="text-sm text-destructive" role="alert">
                                  {hearingError}
                                </p>
                              ) : null}
                            </div>

                            <div className="space-y-2">
                              <Label htmlFor="case-note" className="text-xs text-muted-foreground">
                                Add note
                              </Label>
                              <textarea
                                id="case-note"
                                aria-label="Case note"
                                className="min-h-[72px] w-full rounded-md border border-input bg-background p-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                                value={noteText}
                                onChange={(event) => setNoteText(event.target.value)}
                                placeholder="Add a short case note..."
                              />
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                disabled={noteMutation.isPending || !noteText.trim()}
                                onClick={() => {
                                  if (!selectedCase || !noteText.trim()) return;
                                  noteMutation.mutate({
                                    case_uid: selectedCase.uid,
                                    note: noteText.trim(),
                                  });
                                }}
                              >
                                Add note
                              </Button>
                              {noteFeedback ? (
                                <p className="text-sm text-emerald-700 dark:text-emerald-300" role="status">
                                  {noteFeedback}
                                </p>
                              ) : null}
                              {noteError ? (
                                <p className="text-sm text-destructive" role="alert">
                                  {noteError}
                                </p>
                              ) : null}
                            </div>
                          </>
                        )}
                      </div>
                    ) : null}

                    {rightTab === "standards" ? (
                      <div className="space-y-2">
                        {(overview?.standards ?? []).length === 0 ? (
                          <p className="text-sm text-muted-foreground">No standard clauses available.</p>
                        ) : (
                          (overview?.standards ?? []).map((standard) => (
                            <div key={standard.id} className="space-y-1 rounded-md border border-border p-2">
                              <div className="flex items-center justify-between gap-2">
                                <p className="text-sm font-medium">{standard.title}</p>
                                <Badge variant="secondary">{standard.kind}</Badge>
                              </div>
                              <p className="text-xs text-muted-foreground">{standard.text}</p>
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                onClick={() => handleInsertStandard(standard)}
                              >
                                Insert
                              </Button>
                            </div>
                          ))
                        )}
                      </div>
                    ) : null}

                    {rightTab === "checklist" ? (
                      <div className="space-y-3">
                        <div
                          role="status"
                          className={`rounded-md border p-2 ${
                            checklistWarnings === 0
                              ? "border-emerald-600/30 bg-emerald-50/60 dark:border-emerald-400/20 dark:bg-emerald-950/20"
                              : "border-amber-600/30 bg-amber-50/60 dark:border-amber-400/20 dark:bg-amber-950/20"
                          }`}
                        >
                          <p className="text-sm font-medium">
                            {checklistWarnings === 0
                              ? "Ready to file"
                              : `${checklistWarnings} ${
                                  checklistWarnings === 1 ? "item needs" : "items need"
                                } attention before filing`}
                          </p>
                          <p className="text-xs text-muted-foreground">
                            Checks run locally as you edit.
                          </p>
                        </div>
                        <ul className="space-y-1 text-sm">
                          <li className="flex items-start gap-2">
                            {placeholders.length === 0 ? (
                              <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            ) : (
                              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                            )}
                            <span>
                              {placeholders.length === 0
                                ? "No unresolved placeholders."
                                : `Unresolved placeholders (${placeholders.length}): ${placeholders.join(", ")}`}
                            </span>
                          </li>
                          {placeholders.length > 0 ? (
                            <li className="pl-6">
                              <div className="flex flex-wrap gap-1">
                                {placeholders.map((token) => (
                                  <Button
                                    key={token}
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    className="h-7 px-2 text-xs"
                                    aria-label={`Go to placeholder ${token}`}
                                    onClick={() => jumpToPlaceholder(token)}
                                  >
                                    Go to {token}
                                  </Button>
                                ))}
                              </div>
                            </li>
                          ) : null}
                          <li className="flex items-start gap-2">
                            {bracketFields.length === 0 ? (
                              <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            ) : (
                              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                            )}
                            <span>
                              {bracketFields.length === 0
                                ? "No unresolved bracket fields."
                                : `Unresolved bracket fields (${bracketFields.length}): ${bracketFields.join(", ")}`}
                            </span>
                          </li>
                          {bracketFields.length > 0 ? (
                            <li className="pl-6">
                              <div className="flex flex-wrap gap-1">
                                {bracketFields.map((token) => (
                                  <Button
                                    key={token}
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    className="h-7 px-2 text-xs"
                                    aria-label={`Go to bracket field ${token}`}
                                    onClick={() => jumpToPlaceholder(token)}
                                  >
                                    Go to {token}
                                  </Button>
                                ))}
                              </div>
                            </li>
                          ) : null}
                          <li className="flex items-start gap-2">
                            {verificationOk ? (
                              <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            ) : (
                              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                            )}
                            <div className="min-w-0 space-y-1">
                              <span>
                                {verificationOk
                                  ? "Verification or declaration clause found."
                                  : "Add a verification or declaration clause before filing."}
                              </span>
                              {!verificationOk && verificationStandard ? (
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  className="h-7 px-2 text-xs"
                                  onClick={() => {
                                    appendBlock(verificationStandard.text);
                                    setHelperMessage("Inserted verification clause.");
                                  }}
                                >
                                  Insert verification clause
                                </Button>
                              ) : null}
                            </div>
                          </li>
                          <li className="flex items-start gap-2">
                            {filingDateOk ? (
                              <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            ) : (
                              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                            )}
                            <span>
                              {filingDateOk
                                ? "A filing date appears in the draft."
                                : "Add the date of filing to the draft."}
                            </span>
                          </li>
                          {selectedCaseDeadline ? (
                            <li className="flex items-start gap-2">
                              {linkedCaseAtRisk ? (
                                <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                              ) : (
                                <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                              )}
                              <span>
                                Linked case due {selectedCaseDeadline.label}
                                {selectedCaseDeadline.days !== null
                                  ? selectedCaseDeadline.days < 0
                                    ? ` (overdue by ${Math.abs(selectedCaseDeadline.days)}d).`
                                    : selectedCaseDeadline.days === 0
                                      ? " (today)."
                                      : selectedCaseDeadline.days === 1
                                        ? " (tomorrow)."
                                        : ` (in ${selectedCaseDeadline.days}d).`
                                  : "."}
                              </span>
                            </li>
                          ) : null}
                          <li className="flex items-start gap-2">
                            <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            <span>Word count: {words} words.</span>
                          </li>
                          <li className="flex items-start gap-2">
                            {content.trim() ? (
                              <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            ) : (
                              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                            )}
                            <span>
                              {content.trim()
                                ? "Draft content is not empty."
                                : "Draft content is empty. Start writing or insert a template."}
                            </span>
                          </li>
                          <li className="flex items-start gap-2">
                            {title.trim() ? (
                              <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            ) : (
                              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                            )}
                            <span>
                              {title.trim()
                                ? "Draft title is set."
                                : "Add a title for this draft."}
                            </span>
                          </li>
                          <li className="flex items-start gap-2">
                            {linkCaseUid || linkMatterId ? (
                              <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            ) : (
                              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                            )}
                            <span>
                              {linkCaseUid || linkMatterId
                                ? "Linked to a case or matter."
                                : "Link this draft to a case or matter."}
                            </span>
                          </li>
                          <li className="flex items-start gap-2">
                            {dirty || saveState === "error" ? (
                              <AlertTriangle aria-hidden="true" className="mt-0.5 size-4 text-amber-600" />
                            ) : (
                              <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 text-emerald-600" />
                            )}
                            <span>
                              {saveState === "error"
                                ? "Last save failed. Save again before exporting."
                                : dirty
                                  ? "Save changes before exporting."
                                  : "Draft is saved."}
                            </span>
                          </li>
                        </ul>
                        <div className="space-y-2 rounded-md border border-border p-2">
                          <p className="text-sm font-medium">Draft helper</p>
                          <p className="text-xs text-muted-foreground">
                            Built locally from your linked case data. No AI service is used.
                          </p>
                          <div className="flex flex-wrap gap-2">
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={handleInsertListOfDates}
                            >
                              Insert list of dates
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={handleInsertCaseSummary}
                            >
                              Insert case summary
                            </Button>
                          </div>
                          {helperMessage ? (
                            <p className="text-xs text-muted-foreground" role="status">
                              {helperMessage}
                            </p>
                          ) : null}
                        </div>
                      </div>
                    ) : null}
                  </div>
                </aside>
              ) : null}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
