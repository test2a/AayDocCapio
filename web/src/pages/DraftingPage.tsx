import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Columns2,
  Copy,
  Download,
  Eye,
  FilePlus2,
  FileText,
  History,
  Link2,
  MoreHorizontal,
  PanelRightClose,
  PanelRightOpen,
  Pencil,
  Plus,
  Printer,
  RefreshCw,
  Save,
  Search,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, api } from "@/lib/api";
import {
  queryKeys,
  useDraftingContext,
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
  LitigationCase,
  LitigationOverviewResponse,
} from "@/types";

type ViewMode = "editor" | "split" | "preview";
type RightTab = "ai" | "matter";
type SaveState = "idle" | "saving" | "saved" | "error";

interface AssistMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
}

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

const QUICK_PROMPTS = [
  {
    label: "Review this draft",
    prompt:
      "Review this draft for gaps, unclear facts, tone and anything that needs verification before filing.",
  },
  {
    label: "Suggest next steps",
    prompt: "Suggest the next drafting steps for this matter.",
  },
  {
    label: "Tighten the writing",
    prompt:
      "Tighten the writing without changing the facts or meaning. Return the revised text.",
  },
];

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
  const isTableSeparator = (line: string) =>
    /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);

  while (index < lines.length) {
    const line = lines[index];
    const key = `md-${blockKey}`;
    if (!line.trim()) {
      index += 1;
      continue;
    }
    if (/^###\s+/.test(line)) {
      blocks.push(
        <h3 key={key} className="mt-4 mb-1 text-base font-semibold">
          {renderInline(line.replace(/^###\s+/, ""), key)}
        </h3>,
      );
      blockKey += 1;
      index += 1;
      continue;
    }
    if (/^##\s+/.test(line)) {
      blocks.push(
        <h2 key={key} className="mt-5 mb-2 text-lg font-semibold">
          {renderInline(line.replace(/^##\s+/, ""), key)}
        </h2>,
      );
      blockKey += 1;
      index += 1;
      continue;
    }
    if (/^#\s+/.test(line)) {
      blocks.push(
        <h1 key={key} className="mt-2 mb-3 text-xl font-semibold">
          {renderInline(line.replace(/^#\s+/, ""), key)}
        </h1>,
      );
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
            <li key={`${key}-li-${itemIndex}`}>
              {renderInline(item, `${key}-li-${itemIndex}`)}
            </li>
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
            <li key={`${key}-oli-${itemIndex}`}>
              {renderInline(item, `${key}-oli-${itemIndex}`)}
            </li>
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
                  <th
                    key={`${key}-th-${cellIndex}`}
                    className="border border-border bg-muted px-2 py-1 text-left font-medium"
                  >
                    {renderInline(cell, `${key}-th-${cellIndex}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={`${key}-tr-${rowIndex}`}>
                  {row.map((cell, cellIndex) => (
                    <td
                      key={`${key}-td-${rowIndex}-${cellIndex}`}
                      className="border border-border px-2 py-1 align-top"
                    >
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
      !(
        lines[index].includes("|") &&
        index + 1 < lines.length &&
        isTableSeparator(lines[index + 1])
      )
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
    return `${linkedCase.module_label} - ${linkedCase.client_name} - ${linkedCase.title}`;
  }
  if (caseUid) return caseUid;
  if (matterId && litigation) {
    const matter = litigation.matters.find((item) => item.id === matterId);
    if (matter) return `Matter - ${matter.client_name} - ${matter.title}`;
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

  const [viewMode, setViewMode] = useState<ViewMode>("editor");
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [rightTab, setRightTab] = useState<RightTab>("matter");
  const [rightTabTouched, setRightTabTouched] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [actionsOpen, setActionsOpen] = useState(false);
  const [newDraftOpen, setNewDraftOpen] = useState(false);
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [checksOpen, setChecksOpen] = useState(false);
  const [findOpen, setFindOpen] = useState(false);
  const [printRequested, setPrintRequested] = useState(false);

  const [snapshotLabel, setSnapshotLabel] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [findText, setFindText] = useState("");
  const [replaceText, setReplaceText] = useState("");

  const [hearingDate, setHearingDate] = useState("");
  const [hearingFeedback, setHearingFeedback] = useState<string | null>(null);
  const [hearingError, setHearingError] = useState<string | null>(null);
  const [noteText, setNoteText] = useState("");
  const [noteFeedback, setNoteFeedback] = useState<string | null>(null);
  const [noteError, setNoteError] = useState<string | null>(null);

  const [assistThreads, setAssistThreads] = useState<Record<string, AssistMessage[]>>({});
  const [assistInput, setAssistInput] = useState("");
  const [assistError, setAssistError] = useState<string | null>(null);

  const editorRef = useRef<HTMLTextAreaElement | null>(null);
  const loadedDraftIdRef = useRef<string | null>(null);
  const assistScrollRef = useRef<HTMLDivElement | null>(null);

  const overview = overviewQuery.data;
  const litigation = litigationQuery.data;
  const rawDraft = draftQuery.data?.draft;
  const draft: DraftingDraft | null =
    rawDraft && rawDraft.id === selectedDraftId ? rawDraft : null;
  const contextQuery = useDraftingContext(linkCaseUid, linkMatterId);
  const context = contextQuery.data;

  // Auto-select the first draft when nothing is selected.
  useEffect(() => {
    if (selectedDraftId) return;
    const first = overview?.drafts?.[0];
    if (first) setSelectedDraftId(first.id);
  }, [overview, selectedDraftId]);

  // Default to the AI helper when it is ready; otherwise show matter context.
  useEffect(() => {
    if (rightTabTouched) return;
    setRightTab(overview?.ai?.ready ? "ai" : "matter");
  }, [overview?.ai?.ready, rightTabTouched]);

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
    setAssistError(null);
    setAssistInput("");
    setHearingFeedback(null);
    setHearingError(null);
    setNoteFeedback(null);
    setNoteError(null);
  }, [rawDraft, selectedDraftId]);

  // Close small menus when clicking elsewhere.
  useEffect(() => {
    if (!exportOpen && !actionsOpen) return;
    function handleClick(event: MouseEvent) {
      const target = event.target;
      if (target instanceof Element && target.closest("[data-draft-menu]")) return;
      setExportOpen(false);
      setActionsOpen(false);
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [exportOpen, actionsOpen]);

  // Keep the assistant conversation scrolled to the latest message.
  useEffect(() => {
    const node = assistScrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [assistThreads, selectedDraftId, rightTab]);

  // Render the print-only copy first, then open the browser print dialog.
  useEffect(() => {
    if (!printRequested) return;
    const timer = window.setTimeout(() => {
      try {
        if (typeof window !== "undefined" && typeof window.print === "function") {
          window.print();
        }
      } finally {
        setPrintRequested(false);
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, [printRequested]);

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
      setActionMessage(
        created.template_code ? "Draft created from template." : "Blank draft created.",
      );
      setNewDraftOpen(false);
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
      setVersionsOpen(false);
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
      setActionsOpen(false);
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
    },
    onError: (error) => {
      setActionError(errorText(error, "Could not duplicate the draft."));
      setActionsOpen(false);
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
      setVersionsOpen(false);
      setActionsOpen(false);
      void queryClient.invalidateQueries({ queryKey: queryKeys.draftingOverview });
    },
    onError: (error) => {
      setActionError(errorText(error, "Could not delete the draft."));
      setActionsOpen(false);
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
      void queryClient.invalidateQueries({ queryKey: ["drafting-context"] });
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
      void queryClient.invalidateQueries({ queryKey: ["drafting-context"] });
    },
    onError: (error) => {
      setNoteFeedback(null);
      setNoteError(errorText(error, "Could not add the note."));
    },
  });

  const assistMutation = useMutation({
    mutationFn: (payload: {
      draft_id?: string;
      title?: string;
      content?: string;
      case_uid?: string;
      matter_id?: string;
      question: string;
      selection?: string;
    }) => api.assistDrafting(payload),
  });

  const selectedCase = useMemo(
    () => linkedCaseFor(litigation, linkCaseUid),
    [litigation, linkCaseUid],
  );
  const displayCase = selectedCase ?? context?.case ?? null;
  const linkedMatter =
    litigation?.matters.find((item) => item.id === linkMatterId) ??
    context?.matter ??
    null;
  const documentCount = context?.document_count ?? 0;
  const caseEvents = useMemo(() => {
    if (context) return context.events;
    return (litigation?.events ?? []).filter(
      (event) => event.visible && event.case_uid === linkCaseUid,
    );
  }, [context, litigation, linkCaseUid]);
  const caseHistory = useMemo(() => {
    if (context) return context.history;
    return caseHistoryEntries(litigation, linkCaseUid);
  }, [context, litigation, linkCaseUid]);
  const caseHearings =
    context?.hearings ?? litigation?.hearings?.[linkCaseUid] ?? [];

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
      displayCase?.due_date || displayCase?.due || "",
    );
    if (!iso) return null;
    const days = daysBetweenIso(todayIso(), iso);
    return { iso, days, label: formatDisplayDate(iso) };
  }, [displayCase]);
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
    setChecksOpen(false);
    if (viewMode === "preview") setViewMode("split");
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

  const openNewDraftDialog = () => {
    setActionError(null);
    setNewDraftOpen(true);
  };

  const handleUseTemplate = (templateCode: string) => {
    createMutation.mutate({ template_code: templateCode });
  };

  const handleNewBlankDraft = () => {
    createMutation.mutate({ title: "Untitled draft", content: "" });
  };

  const handleSelectDraft = (id: string) => {
    setSelectedDraftId(id);
    setSnapshotLabel("");
    setConfirmDelete(false);
    setActionMessage(null);
    setAssistError(null);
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
    setActionsOpen(false);
    if (!selectedDraftId) return;
    setPrintRequested(true);
  };

  const handleInsertListOfDates = () => {
    if (!displayCase) {
      setActionMessage("Link a case to build a list of dates.");
      return;
    }
    const lines: string[] = [];
    for (const event of caseEvents) {
      if (!event.visible) continue;
      lines.push(
        `- ${event.date || "Date not set"} - ${event.kind_label || event.kind}: ${event.title}`,
      );
    }
    for (const entry of caseHistory) {
      lines.push(
        `- ${entry.ts || "Time not set"} - ${HISTORY_LABELS[entry.action] ?? entry.action}: ${entry.label}`,
      );
    }
    const body = lines.length ? lines.join("\n") : "- No dated entries yet.";
    appendBlock(`## List of dates\n\n${body}`);
    setActionMessage("Inserted list of dates from linked case.");
  };

  const handleInsertCaseSummary = () => {
    if (!displayCase) {
      setActionMessage("Link a case to build a case summary.");
      return;
    }
    const lines = [
      "## Case summary",
      "",
      `- Client: ${displayCase.client_name}`,
      `- PAN / ID: ${displayCase.client_pan}`,
      `- Module: ${displayCase.module_label}`,
      `- Assessment year / period: ${displayCase.assessment_year || "Not set"}`,
      `- Notice / proceeding: ${displayCase.title}`,
      `- Status: ${displayCase.status}`,
      `- Urgency: ${displayCase.urgency}`,
      `- Issued: ${displayCase.issued || "Not set"}`,
      `- Due: ${displayCase.due || "Not set"}`,
    ];
    if (displayCase.has_limitation) {
      lines.push(`- Limitation: ${displayCase.limitation || "Not set"}`);
    }
    appendBlock(lines.join("\n"));
    setActionMessage("Inserted case summary from linked case.");
  };

  const threadKey = selectedDraftId ?? "";
  const assistMessages = threadKey ? assistThreads[threadKey] ?? [] : [];
  const assistBusy = assistMutation.isPending;

  const pushAssistMessage = (draftId: string, message: AssistMessage) => {
    setAssistThreads((previous) => ({
      ...previous,
      [draftId]: [...(previous[draftId] ?? []), message],
    }));
  };

  const handleSendAssist = async (questionOverride?: string) => {
    const question = (questionOverride ?? assistInput).trim();
    if (!selectedDraftId || !question || assistBusy) return;
    const id = selectedDraftId;
    let selection = "";
    const node = editorRef.current;
    if (node && viewMode !== "preview" && node.selectionStart !== node.selectionEnd) {
      selection = content.slice(node.selectionStart, node.selectionEnd);
    }
    pushAssistMessage(id, {
      id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      role: "user",
      text: question,
    });
    setAssistInput("");
    setAssistError(null);
    try {
      const result = await assistMutation.mutateAsync({
        draft_id: id,
        title,
        content,
        case_uid: linkCaseUid,
        matter_id: linkMatterId,
        question,
        selection,
      });
      pushAssistMessage(id, {
        id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        role: "assistant",
        text: result.reply,
      });
    } catch (error) {
      setAssistError(errorText(error, "The AI helper could not reply."));
    }
  };

  const handleInsertAssistText = (text: string) => {
    if (!selectedDraftId) return;
    if (viewMode === "preview") {
      setViewMode("editor");
      appendBlock(text);
    } else {
      insertPlainAtCursor(text);
    }
    setActionMessage("Inserted suggestion into the draft.");
  };

  const handleCopyAssistText = (text: string) => {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      void navigator.clipboard
        .writeText(text)
        .then(() => setActionMessage("Copied suggestion."))
        .catch(() => setActionMessage("Could not copy the suggestion."));
    } else {
      setActionMessage("Copy is not available in this browser.");
    }
  };

  const selectRightTab = (tab: RightTab) => {
    setRightTab(tab);
    setRightTabTouched(true);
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

  const contextChipLabel = displayCase
    ? `${displayCase.module_label} - ${displayCase.client_name}`
    : linkedMatter
      ? `Matter - ${linkedMatter.title}`
      : "";

  const firstContentLine =
    content
      .replace(/\r\n?/g, "\n")
      .split("\n")
      .find((line) => line.trim()) ?? "";
  const contentHasLeadingHeading = /^#\s+\S/.test(firstContentLine.trim());
  const printableTitle = title.trim() || "Untitled draft";

  return (
    <div className="flex min-h-full flex-col gap-4" onKeyDown={handleKeyDown}>
      <header className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">Litigation Drafting</h1>
          <p className="text-sm text-muted-foreground">
            Draft, review and export litigation documents linked to your cases and matters.
          </p>
          <Link
            to="/litigation"
            className="inline-block text-sm text-primary underline-offset-4 hover:underline"
          >
            Back to Litigation
          </Link>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {statusLabel ? (
            <span
              className="mr-1 text-xs text-muted-foreground"
              aria-live="polite"
            >
              {statusLabel}
            </span>
          ) : null}
          {selectedDraftId ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setChecksOpen(true)}
              aria-label="Before you file checks"
              title="Before you file checks"
            >
              {checklistWarnings === 0 ? (
                <CheckCircle2 aria-hidden="true" className="text-emerald-700 dark:text-emerald-300" />
              ) : (
                <AlertTriangle aria-hidden="true" className="text-amber-700 dark:text-amber-300" />
              )}
              {checklistWarnings === 0
                ? "Ready to file"
                : `${checklistWarnings} ${checklistWarnings === 1 ? "check" : "checks"}`}
            </Button>
          ) : null}
          <Button
            type="button"
            size="sm"
            onClick={() => void handleSave()}
            disabled={!selectedDraftId || !dirty || saveState === "saving"}
          >
            <Save aria-hidden="true" />
            Save
          </Button>
          <div className="relative" data-draft-menu>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => {
                setExportOpen((open) => !open);
                setActionsOpen(false);
              }}
              aria-expanded={exportOpen}
            >
              <Download aria-hidden="true" />
              Export
            </Button>
            {exportOpen ? (
              <div className="absolute right-0 z-20 mt-1 flex w-48 flex-col rounded-md border border-border bg-popover p-1 shadow-md">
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
          {selectedDraftId ? (
            <div className="relative" data-draft-menu>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  setActionsOpen((open) => !open);
                  setExportOpen(false);
                  setConfirmDelete(false);
                }}
                aria-label="Draft actions"
                aria-expanded={actionsOpen}
              >
                <MoreHorizontal aria-hidden="true" />
              </Button>
              {actionsOpen ? (
                <div className="absolute right-0 z-20 mt-1 flex w-52 flex-col rounded-md border border-border bg-popover p-1 shadow-md">
                  <button
                    type="button"
                    className="flex items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                    onClick={() => {
                      setVersionsOpen(true);
                      setActionsOpen(false);
                    }}
                  >
                    <History aria-hidden="true" className="size-4" />
                    Versions &amp; snapshots
                  </button>
                  <button
                    type="button"
                    className="flex items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                    onClick={handleDuplicate}
                    disabled={duplicateMutation.isPending}
                  >
                    <Copy aria-hidden="true" className="size-4" />
                    Duplicate draft
                  </button>
                  <button
                    type="button"
                    className="flex items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                    onClick={handlePrint}
                  >
                    <Printer aria-hidden="true" className="size-4" />
                    Print
                  </button>
                  {confirmDelete ? (
                    <div className="mt-1 rounded border border-destructive/40 bg-destructive/5 p-1.5">
                      <p className="px-1 pb-1 text-xs text-muted-foreground">
                        Delete this draft? This cannot be undone.
                      </p>
                      <div className="flex gap-1">
                        <Button
                          type="button"
                          size="sm"
                          variant="destructive"
                          className="h-7 px-2 text-xs"
                          onClick={handleDelete}
                          disabled={deleteMutation.isPending}
                        >
                          Confirm delete
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-7 px-2 text-xs"
                          onClick={() => setConfirmDelete(false)}
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      className="flex items-center gap-2 rounded px-2 py-1.5 text-left text-sm text-destructive hover:bg-destructive/10"
                      onClick={() => setConfirmDelete(true)}
                    >
                      <Trash2 aria-hidden="true" className="size-4" />
                      Delete draft
                    </button>
                  )}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      </header>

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
        <div className="grid gap-4 lg:grid-cols-[250px_minmax(0,1fr)]">
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-[520px] w-full" />
        </div>
      ) : null}

      {!overviewQuery.isLoading && overviewQuery.isError && !overview ? null : (
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start">
          {/* LEFT: draft library */}
          <aside
            aria-label="Drafts library"
            className="flex w-full shrink-0 flex-col overflow-hidden rounded-xl border bg-card lg:w-60"
          >
            <div className="flex items-center justify-between gap-2 border-b px-3 py-2.5">
              <div>
                <h2 className="text-sm font-semibold">Drafts</h2>
                <p className="text-xs text-muted-foreground">
                  {overview?.drafts.length ?? 0}{" "}
                  {(overview?.drafts.length ?? 0) === 1 ? "draft" : "drafts"}
                </p>
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={openNewDraftDialog}
              >
                <Plus aria-hidden="true" />
                New draft
              </Button>
            </div>
            <div className="max-h-[420px] overflow-y-auto p-2 lg:max-h-[calc(100vh-15rem)]">
              {(overview?.drafts.length ?? 0) === 0 ? (
                <div className="space-y-2 px-1 py-4 text-sm text-muted-foreground">
                  <p>No drafts yet. Create one to start writing.</p>
                </div>
              ) : (
                <ul className="space-y-1">
                  {overview?.drafts.map((item) => (
                    <li key={item.id}>
                      <button
                        type="button"
                        onClick={() => handleSelectDraft(item.id)}
                        aria-current={selectedDraftId === item.id ? "true" : undefined}
                        className={`w-full rounded-md px-2.5 py-2 text-left text-sm transition-colors ${
                          selectedDraftId === item.id
                            ? "bg-primary/10 text-foreground"
                            : "hover:bg-muted/70"
                        }`}
                      >
                        <span className="block truncate font-medium">{item.title}</span>
                        <span className="block truncate text-xs text-muted-foreground">
                          {linkedLabel(litigation, item.case_uid, item.matter_id)}
                        </span>
                        <span className="block text-xs text-muted-foreground">
                          {item.updated} - {item.word_count} words
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </aside>

          {/* CENTER: editor */}
          <section
            className="flex min-h-[540px] min-w-0 flex-1 flex-col overflow-hidden rounded-xl border bg-card"
            aria-label="Draft editor section"
          >
            {!selectedDraftId ? (
              <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
                <FileText className="size-8 text-muted-foreground" aria-hidden="true" />
                <div className="space-y-1">
                  <h2 className="text-base font-semibold">Start a draft</h2>
                  <p className="max-w-sm text-sm text-muted-foreground">
                    Create a blank draft or pick a starting format. You can link a
                    case, matter and documents once you are writing.
                  </p>
                </div>
                <Button type="button" onClick={openNewDraftDialog}>
                  <FilePlus2 aria-hidden="true" />
                  New draft
                </Button>
              </div>
            ) : draftQuery.isLoading || (!draft && !draftQuery.isError) ? (
              <div className="p-4">
                <Skeleton className="h-[480px] w-full" />
              </div>
            ) : draftQuery.isError && !draft ? (
              <div className="p-4">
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
              </div>
            ) : (
              <>
                <div className="space-y-3 border-b px-4 py-3.5 sm:px-5">
                  <div>
                    <Label htmlFor="draft-title" className="sr-only">
                      Draft title
                    </Label>
                    <Input
                      id="draft-title"
                      aria-label="Draft title"
                      value={title}
                      onChange={(event) => {
                        setTitle(event.target.value);
                        markDirty();
                      }}
                      placeholder="Untitled draft"
                      className="h-auto border-0 bg-transparent px-0 font-serif text-xl font-semibold shadow-none focus-visible:ring-0 focus-visible:ring-offset-0 sm:text-2xl"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    {contextChipLabel ? (
                      <>
                        <Badge variant="outline" className="gap-1.5">
                          <Link2 aria-hidden="true" className="size-3" />
                          {contextChipLabel}
                        </Badge>
                        {displayCase ? (
                          <Badge
                            variant={linkedCaseAtRisk ? "warning" : "secondary"}
                          >
                            {displayCase.status}
                            {selectedCaseDeadline
                              ? ` - due ${selectedCaseDeadline.label}`
                              : ""}
                          </Badge>
                        ) : null}
                        {linkedMatter && displayCase ? (
                          <Badge variant="secondary">Matter - {linkedMatter.title}</Badge>
                        ) : null}
                      </>
                    ) : null}
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      className="h-7 px-2 text-xs"
                      onClick={() => {
                        selectRightTab("matter");
                        setRightCollapsed(false);
                      }}
                    >
                      <Link2 aria-hidden="true" className="size-3.5" />
                      {contextChipLabel ? "Case & documents" : "Link case or matter"}
                    </Button>
                    {documentCount > 0 ? (
                      <Badge variant="outline">
                        {documentCount} {documentCount === 1 ? "document" : "documents"}
                      </Badge>
                    ) : null}
                  </div>

                  {saveState === "error" && saveError ? (
                    <Alert variant="destructive">
                      <AlertTriangle aria-hidden="true" />
                      <AlertTitle>Could not save draft</AlertTitle>
                      <AlertDescription>{saveError}</AlertDescription>
                    </Alert>
                  ) : null}

                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                    {viewMode !== "preview" ? (
                      <div
                        className="flex flex-wrap items-center gap-0.5"
                        role="toolbar"
                        aria-label="Formatting toolbar"
                      >
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-8 px-2 text-xs"
                          onClick={() => applyFormat("**", "**", "text")}
                        >
                          Bold
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-8 px-2 text-xs"
                          onClick={() => applyFormat("*", "*", "text")}
                        >
                          Italic
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-8 px-2 text-xs"
                          onClick={() => applyFormat("## ", "", "")}
                        >
                          Heading
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-8 px-2 text-xs"
                          onClick={() => applyFormat("- ", "", "")}
                        >
                          Bullet
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-8 px-2 text-xs"
                          onClick={() => applyFormat("1. ", "", "")}
                        >
                          Numbered
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="h-8 px-2 text-xs"
                          aria-expanded={findOpen}
                          onClick={() => setFindOpen((open) => !open)}
                        >
                          <Search aria-hidden="true" className="size-3.5" />
                          Find
                        </Button>
                      </div>
                    ) : (
                      <span className="text-xs text-muted-foreground">
                        Preview mode
                      </span>
                    )}

                    <div
                      className="flex items-center gap-0.5 rounded-md border border-border/80 p-0.5"
                      role="group"
                      aria-label="View mode"
                    >
                      <Button
                        type="button"
                        size="sm"
                        variant={viewMode === "editor" ? "default" : "ghost"}
                        className="h-7 px-2 text-xs"
                        aria-pressed={viewMode === "editor"}
                        onClick={() => setViewMode("editor")}
                      >
                        <Pencil aria-hidden="true" className="size-3.5" />
                        Editor
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant={viewMode === "split" ? "default" : "ghost"}
                        className="h-7 px-2 text-xs"
                        aria-pressed={viewMode === "split"}
                        onClick={() => setViewMode("split")}
                      >
                        <Columns2 aria-hidden="true" className="size-3.5" />
                        Split
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant={viewMode === "preview" ? "default" : "ghost"}
                        className="h-7 px-2 text-xs"
                        aria-pressed={viewMode === "preview"}
                        onClick={() => setViewMode("preview")}
                      >
                        <Eye aria-hidden="true" className="size-3.5" />
                        Preview
                      </Button>
                    </div>
                  </div>

                  {findOpen && viewMode !== "preview" ? (
                    <div className="flex flex-wrap items-end gap-2 rounded-md border border-border/70 bg-muted/30 p-2">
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
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={() => setFindOpen(false)}
                        aria-label="Close find and replace"
                      >
                        <X aria-hidden="true" />
                      </Button>
                    </div>
                  ) : null}
                </div>

                <div className="flex min-h-[420px] flex-1 flex-col">
                  {viewMode === "split" ? (
                    <div className="grid flex-1 md:grid-cols-2">
                      <div className="flex min-w-0 flex-col border-b border-border/70 md:border-b-0 md:border-r">
                        <Label htmlFor="draft-content" className="sr-only">
                          Draft content
                        </Label>
                        <textarea
                          id="draft-content"
                          ref={editorRef}
                          aria-label="Draft content"
                          className="min-h-[420px] w-full flex-1 resize-y border-0 bg-transparent p-4 font-serif text-[15px] leading-7 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:p-5"
                          value={content}
                          onChange={(event) => {
                            setContent(event.target.value);
                            markDirty();
                          }}
                          placeholder="Start writing your draft here..."
                        />
                      </div>
                      <section
                        className="min-w-0 p-4 sm:p-5"
                        aria-label="Draft preview"
                      >
                        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
                          Preview
                        </p>
                        <h2 className="mb-3 font-serif text-xl font-semibold">
                          {title || "Untitled draft"}
                        </h2>
                        {content.trim() ? (
                          <div className="font-serif text-[15px] leading-7">
                            {renderMarkdown(content)}
                          </div>
                        ) : (
                          <p className="text-sm text-muted-foreground">
                            Nothing to preview yet.
                          </p>
                        )}
                      </section>
                    </div>
                  ) : viewMode === "preview" ? (
                    <div className="p-4 sm:p-6" aria-label="Draft preview">
                      <h2 className="mb-3 font-serif text-xl font-semibold">
                        {title || "Untitled draft"}
                      </h2>
                      {content.trim() ? (
                        <div className="font-serif text-[15px] leading-7">
                          {renderMarkdown(content)}
                        </div>
                      ) : (
                        <p className="text-sm text-muted-foreground">
                          Nothing to preview yet.
                        </p>
                      )}
                    </div>
                  ) : (
                    <div className="flex flex-1 flex-col">
                      <Label htmlFor="draft-content" className="sr-only">
                        Draft content
                      </Label>
                      <textarea
                        id="draft-content"
                        ref={editorRef}
                        aria-label="Draft content"
                        className="min-h-[420px] w-full flex-1 resize-y border-0 bg-transparent p-4 font-serif text-[15px] leading-7 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:p-5"
                        value={content}
                        onChange={(event) => {
                          setContent(event.target.value);
                          markDirty();
                        }}
                        placeholder="Start writing your draft here..."
                      />
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t px-4 py-2 text-xs text-muted-foreground sm:px-5">
                  <span>
                    {words} words - {content.length} characters
                  </span>
                  <span>
                    Ctrl+S saves - preview and export stay in the header
                  </span>
                </div>
              </>
            )}
          </section>

          {/* RIGHT: AI helper / matter context */}
          <div className="flex w-full shrink-0 flex-col gap-2 lg:w-[360px] xl:w-[380px]">
            <div className="flex items-center justify-end">
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => setRightCollapsed((value) => !value)}
                aria-expanded={!rightCollapsed}
              >
                {rightCollapsed ? (
                  <>
                    <PanelRightOpen aria-hidden="true" />
                    Show helper
                  </>
                ) : (
                  <>
                    <PanelRightClose aria-hidden="true" />
                    Hide helper
                  </>
                )}
              </Button>
            </div>
            {!rightCollapsed ? (
              <aside
                aria-label="Drafting side panel"
                className="flex max-h-[720px] min-h-[420px] flex-col overflow-hidden rounded-xl border bg-card"
              >
                <div className="flex items-center gap-1 border-b p-2">
                  <button
                    type="button"
                    className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                      rightTab === "ai"
                        ? "bg-primary/10 text-primary"
                        : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                    }`}
                    aria-label="AI helper"
                    aria-pressed={rightTab === "ai"}
                    onClick={() => selectRightTab("ai")}
                  >
                    <Sparkles aria-hidden="true" className="size-3.5" />
                    AI helper
                  </button>
                  <button
                    type="button"
                    className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                      rightTab === "matter"
                        ? "bg-primary/10 text-primary"
                        : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                    }`}
                    aria-label="Matter"
                    aria-pressed={rightTab === "matter"}
                    onClick={() => selectRightTab("matter")}
                  >
                    <Link2 aria-hidden="true" className="size-3.5" />
                    Matter
                    {documentCount > 0 ? (
                      <span className="rounded-full bg-muted px-1.5 text-[10px] tabular-nums">
                        {documentCount}
                      </span>
                    ) : null}
                  </button>
                </div>

                <div className="min-h-0 flex-1 overflow-hidden">
                  {rightTab === "ai" ? (
                    <div className="flex h-full flex-col">
                      {!selectedDraftId ? (
                        <div className="p-4 text-sm text-muted-foreground">
                          Select or create a draft to use the AI helper.
                        </div>
                      ) : !overview?.ai?.ready ? (
                        <div className="flex h-full flex-col items-start gap-3 p-4">
                          <div className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                            <Sparkles aria-hidden="true" className="size-4" />
                          </div>
                          <div className="space-y-1">
                            <p className="text-sm font-medium">
                              {overview?.ai?.enabled
                                ? "AI helper needs a model"
                                : "AI helper is off"}
                            </p>
                            <p className="text-sm text-muted-foreground">
                              {overview?.ai?.enabled
                                ? "Open Settings and enter a model name and endpoint before using the helper."
                                : "Connect an AI agent in Settings to get drafting, review and context help here."}
                            </p>
                          </div>
                          <Button asChild size="sm" variant="outline">
                            <Link to="/settings?section=ai">
                              Open AI helper settings
                            </Link>
                          </Button>
                        </div>
                      ) : (
                        <>
                          <div className="border-b px-3 py-2 text-xs text-muted-foreground">
                            {overview.ai.model}
                            {documentCount > 0
                              ? ` - sees your draft, case context and ${documentCount} linked ${documentCount === 1 ? "document" : "documents"}`
                              : " - sees your draft and linked case context"}
                          </div>
                          <div
                            ref={assistScrollRef}
                            className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3"
                          >
                            {assistMessages.length === 0 ? (
                              <div className="space-y-2 rounded-lg bg-muted/40 p-3 text-sm text-muted-foreground">
                                <p className="font-medium text-foreground">
                                  Ask for drafting help
                                </p>
                                <p>
                                  Review a paragraph, fill a gap, tighten wording or
                                  draft the next section. Insert any reply straight
                                  into the draft.
                                </p>
                              </div>
                            ) : null}
                            {assistMessages.map((message) => (
                              <div
                                key={message.id}
                                className={`space-y-1.5 ${
                                  message.role === "user" ? "pl-6" : "pr-2"
                                }`}
                              >
                                <div
                                  className={`whitespace-pre-wrap rounded-xl px-3 py-2 text-sm leading-relaxed ${
                                    message.role === "user"
                                      ? "bg-primary text-primary-foreground"
                                      : "border border-border/70 bg-muted/40 text-foreground"
                                  }`}
                                >
                                  {message.text}
                                </div>
                                {message.role === "assistant" ? (
                                  <div className="flex flex-wrap gap-1.5">
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="outline"
                                      className="h-7 px-2 text-xs"
                                      onClick={() =>
                                        handleInsertAssistText(message.text)
                                      }
                                    >
                                      Insert at cursor
                                    </Button>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="ghost"
                                      className="h-7 px-2 text-xs"
                                      onClick={() =>
                                        handleCopyAssistText(message.text)
                                      }
                                    >
                                      <Copy aria-hidden="true" className="size-3" />
                                      Copy
                                    </Button>
                                  </div>
                                ) : null}
                              </div>
                            ))}
                            {assistBusy ? (
                              <p
                                className="flex items-center gap-2 text-xs text-muted-foreground"
                                role="status"
                              >
                                <RefreshCw
                                  aria-hidden="true"
                                  className="size-3.5 animate-spin"
                                />
                                Thinking...
                              </p>
                            ) : null}
                          </div>
                          <div className="space-y-2 border-t p-2.5">
                            <div className="flex flex-wrap gap-1.5">
                              {QUICK_PROMPTS.map((item) => (
                                <Button
                                  key={item.label}
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  className="h-7 px-2 text-xs"
                                  disabled={assistBusy}
                                  onClick={() => void handleSendAssist(item.prompt)}
                                >
                                  {item.label}
                                </Button>
                              ))}
                              {displayCase || linkedMatter ? (
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  className="h-7 px-2 text-xs"
                                  disabled={assistBusy}
                                  onClick={() =>
                                    void handleSendAssist(
                                      "Summarise the linked case or matter and flag deadlines for this draft.",
                                    )
                                  }
                                >
                                  Summarise linked case
                                </Button>
                              ) : null}
                            </div>
                            {assistError ? (
                              <Alert variant="destructive">
                                <AlertTitle>Could not get a reply</AlertTitle>
                                <AlertDescription>{assistError}</AlertDescription>
                              </Alert>
                            ) : null}
                            <form
                              className="space-y-1.5"
                              onSubmit={(event) => {
                                event.preventDefault();
                                void handleSendAssist();
                              }}
                            >
                              <Label htmlFor="assist-input" className="sr-only">
                                Ask the AI helper
                              </Label>
                              <Textarea
                                id="assist-input"
                                aria-label="Ask the AI helper"
                                value={assistInput}
                                onChange={(event) => setAssistInput(event.target.value)}
                                onKeyDown={(event) => {
                                  if (event.key === "Enter" && !event.shiftKey) {
                                    event.preventDefault();
                                    void handleSendAssist();
                                  }
                                }}
                                rows={2}
                                placeholder="Ask the helper to draft, review or improve..."
                                className="min-h-[64px] resize-none"
                              />
                              <div className="flex items-center justify-between gap-2">
                                <span className="text-[11px] text-muted-foreground">
                                  Enter sends - Shift+Enter adds a line
                                </span>
                                <Button
                                  type="submit"
                                  size="sm"
                                  disabled={assistBusy || !assistInput.trim()}
                                >
                                  <Send aria-hidden="true" />
                                  Send
                                </Button>
                              </div>
                            </form>
                            {assistMessages.length > 0 ? (
                              <button
                                type="button"
                                className="text-[11px] text-muted-foreground underline-offset-2 hover:underline"
                                onClick={() => {
                                  if (!selectedDraftId) return;
                                  setAssistThreads((previous) => ({
                                    ...previous,
                                    [selectedDraftId]: [],
                                  }));
                                  setAssistError(null);
                                }}
                              >
                                Clear this conversation
                              </button>
                            ) : null}
                          </div>
                        </>
                      )}
                    </div>
                  ) : (
                    <div className="h-full space-y-4 overflow-y-auto p-3">
                      <div className="space-y-3">
                        <div className="space-y-1">
                          <Label htmlFor="draft-case">Linked case</Label>
                          <select
                            id="draft-case"
                            aria-label="Linked case"
                            className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            value={linkCaseUid}
                            onChange={(event) => handleCaseLinkChange(event.target.value)}
                            disabled={!selectedDraftId || linkMutation.isPending}
                          >
                            <option value="">No case linked</option>
                            {(litigation?.cases ?? []).map((item) => (
                              <option key={item.uid} value={item.uid}>
                                {item.module_label} - {item.client_name} - {item.title}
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
                            disabled={!selectedDraftId || linkMutation.isPending}
                          >
                            <option value="">No matter linked</option>
                            {(litigation?.matters ?? []).map((item) => (
                              <option key={item.id} value={item.id}>
                                {item.client_name} - {item.title}
                              </option>
                            ))}
                          </select>
                        </div>
                        {!selectedDraftId ? (
                          <p className="text-xs text-muted-foreground">
                            Create or select a draft to link a case or matter.
                          </p>
                        ) : null}
                      </div>

                      {contextQuery.isError ? (
                        <p className="rounded-md border border-amber-600/40 bg-amber-50 px-2.5 py-2 text-xs text-amber-950 dark:bg-amber-950/40 dark:text-amber-100">
                          Case or matter context could not be loaded. Links remain
                          saved on the draft.
                        </p>
                      ) : null}

                      {displayCase || linkedMatter ? (
                        <div className="space-y-3">
                          {displayCase ? (
                            <div className="space-y-2 rounded-lg bg-muted/40 p-3">
                              <div className="flex items-start justify-between gap-2">
                                <p className="text-sm font-medium">{displayCase.title}</p>
                                <Badge variant="outline">{displayCase.module_label}</Badge>
                              </div>
                              <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
                                <dt className="text-muted-foreground">Client</dt>
                                <dd className="truncate">
                                  {displayCase.client_name} ({displayCase.client_pan})
                                </dd>
                                <dt className="text-muted-foreground">Year / period</dt>
                                <dd>{displayCase.assessment_year || "Not set"}</dd>
                                <dt className="text-muted-foreground">Status</dt>
                                <dd>{displayCase.status}</dd>
                                <dt className="text-muted-foreground">Urgency</dt>
                                <dd>{displayCase.urgency}</dd>
                                <dt className="text-muted-foreground">Issued</dt>
                                <dd>{displayCase.issued || "Not set"}</dd>
                                <dt className="text-muted-foreground">Due</dt>
                                <dd>{displayCase.due || "Not set"}</dd>
                                {displayCase.has_limitation ? (
                                  <>
                                    <dt className="text-muted-foreground">Limitation</dt>
                                    <dd>{displayCase.limitation || "Not set"}</dd>
                                  </>
                                ) : null}
                              </dl>
                              <p className="text-xs italic text-muted-foreground">
                                Computed guidance, not legal advice.
                              </p>
                              <div className="flex flex-wrap items-center gap-2">
                                <Link
                                  to={openCaseHref(displayCase)}
                                  className="inline-flex items-center gap-1 text-sm text-primary underline-offset-4 hover:underline"
                                >
                                  Open case
                                </Link>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  className="h-7 px-2 text-xs"
                                  onClick={handleInsertCaseSummary}
                                >
                                  Insert case summary
                                </Button>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="outline"
                                  className="h-7 px-2 text-xs"
                                  onClick={handleInsertListOfDates}
                                >
                                  Insert list of dates
                                </Button>
                              </div>
                            </div>
                          ) : null}

                          {linkedMatter ? (
                            <div className="space-y-1 rounded-lg border border-border/70 p-3">
                              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                                Matter
                              </p>
                              <p className="text-sm font-medium">{linkedMatter.title}</p>
                              {!displayCase ||
                              displayCase.client_pan !== linkedMatter.client_pan ? (
                                <p className="text-sm text-muted-foreground">
                                  {linkedMatter.client_name}
                                  {linkedMatter.client_pan
                                    ? ` (${linkedMatter.client_pan})`
                                    : ""}
                                </p>
                              ) : null}
                              {linkedMatter.description ? (
                                <p className="text-sm text-muted-foreground">
                                  {linkedMatter.description}
                                </p>
                              ) : null}
                            </div>
                          ) : null}

                          <section className="space-y-2" aria-label="Linked documents">
                            <div className="flex items-center justify-between gap-2">
                              <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                                Linked documents
                              </h3>
                              <Badge variant="outline">{documentCount}</Badge>
                            </div>
                            {contextQuery.isLoading ? (
                              <div className="space-y-1.5" aria-label="Loading linked documents">
                                <Skeleton className="h-4 w-3/4" />
                                <Skeleton className="h-4 w-1/2" />
                              </div>
                            ) : (context?.documents ?? []).length === 0 ? (
                              <p className="text-sm text-muted-foreground">
                                {context?.client_name
                                  ? `No saved documents found for ${context.client_name}.`
                                  : "No saved documents found for this client."}
                              </p>
                            ) : (
                              <div className="space-y-3">
                                {(context?.documents ?? []).map((folder) => (
                                  <div key={folder.folder} className="space-y-1">
                                    <p className="text-xs font-medium text-foreground">
                                      {folder.label}
                                      <span className="ml-1 font-normal text-muted-foreground">
                                        ({folder.file_count})
                                      </span>
                                    </p>
                                    <ul className="space-y-0.5">
                                      {folder.files.map((file) => (
                                        <li
                                          key={`${folder.folder}:${file.path}`}
                                          className="flex items-center gap-2 rounded px-1.5 py-1 text-sm hover:bg-muted/60"
                                        >
                                          <FileText
                                            aria-hidden="true"
                                            className="size-3.5 shrink-0 text-muted-foreground"
                                          />
                                          <a
                                            href={`/api/files/download?client_id=${encodeURIComponent(
                                              context?.client_id ?? "",
                                            )}&folder=${encodeURIComponent(
                                              folder.folder,
                                            )}&path=${encodeURIComponent(file.path)}`}
                                            download
                                            className="min-w-0 flex-1 truncate text-primary underline-offset-2 hover:underline"
                                            title={`Download ${file.name}`}
                                          >
                                            {file.name}
                                          </a>
                                          <span className="shrink-0 text-[11px] text-muted-foreground">
                                            {file.size_label}
                                          </span>
                                        </li>
                                      ))}
                                    </ul>
                                  </div>
                                ))}
                              </div>
                            )}
                          </section>

                          {displayCase ? (
                            <div className="space-y-2">
                              <details className="rounded-lg border border-border/70 px-3 py-2">
                                <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
                                  Events ({caseEvents.length})
                                </summary>
                                <div className="pt-2">
                                  {caseEvents.length === 0 ? (
                                    <p className="text-sm text-muted-foreground">
                                      No visible events for this case.
                                    </p>
                                  ) : (
                                    <ul className="space-y-1 text-sm">
                                      {caseEvents.map((event) => (
                                        <li
                                          key={event.eid}
                                          className="rounded border border-border/70 px-2 py-1"
                                        >
                                          <span className="font-medium">{event.title}</span>{" "}
                                          <span className="text-xs text-muted-foreground">
                                            {event.date} - {event.kind_label} - {event.state}
                                          </span>
                                        </li>
                                      ))}
                                    </ul>
                                  )}
                                </div>
                              </details>

                              <details className="rounded-lg border border-border/70 px-3 py-2">
                                <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
                                  History ({caseHistory.length})
                                </summary>
                                <div className="pt-2">
                                  {caseHistory.length === 0 ? (
                                    <p className="text-sm text-muted-foreground">
                                      No history entries yet.
                                    </p>
                                  ) : (
                                    <ul className="space-y-1 text-sm">
                                      {caseHistory.map((entry, entryIndex) => (
                                        <li
                                          key={`${entry.ts}-${entryIndex}`}
                                          className="rounded border border-border/70 px-2 py-1"
                                        >
                                          <span className="font-medium">
                                            {HISTORY_LABELS[entry.action] ?? entry.action}
                                          </span>{" "}
                                          <span className="text-xs text-muted-foreground">
                                            {entry.ts}
                                          </span>
                                          <p className="text-sm">{entry.label}</p>
                                        </li>
                                      ))}
                                    </ul>
                                  )}
                                </div>
                              </details>

                              <details className="rounded-lg border border-border/70 px-3 py-2">
                                <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
                                  Hearings ({caseHearings.length})
                                </summary>
                                <div className="space-y-2 pt-2">
                                  {caseHearings.length === 0 ? (
                                    <p className="text-sm text-muted-foreground">
                                      No hearings added.
                                    </p>
                                  ) : (
                                    <ul className="space-y-1 text-sm">
                                      {caseHearings.map((date, dateIndex) => (
                                        <li key={`${date}-${dateIndex}`}>{date}</li>
                                      ))}
                                    </ul>
                                  )}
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
                                      disabled={
                                        hearingMutation.isPending || !hearingDate.trim()
                                      }
                                      onClick={() => {
                                        if (!displayCase || !hearingDate.trim()) return;
                                        hearingMutation.mutate({
                                          case_uid: displayCase.uid,
                                          date_label: hearingDate.trim(),
                                        });
                                      }}
                                    >
                                      Add hearing
                                    </Button>
                                  </div>
                                  {hearingFeedback ? (
                                    <p
                                      className="text-sm text-emerald-700 dark:text-emerald-300"
                                      role="status"
                                    >
                                      {hearingFeedback}
                                    </p>
                                  ) : null}
                                  {hearingError ? (
                                    <p className="text-sm text-destructive" role="alert">
                                      {hearingError}
                                    </p>
                                  ) : null}
                                </div>
                              </details>

                              <details className="rounded-lg border border-border/70 px-3 py-2">
                                <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
                                  Add note
                                </summary>
                                <div className="space-y-2 pt-2">
                                  <Label htmlFor="case-note" className="sr-only">
                                    Case note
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
                                      if (!displayCase || !noteText.trim()) return;
                                      noteMutation.mutate({
                                        case_uid: displayCase.uid,
                                        note: noteText.trim(),
                                      });
                                    }}
                                  >
                                    Add note
                                  </Button>
                                  {noteFeedback ? (
                                    <p
                                      className="text-sm text-emerald-700 dark:text-emerald-300"
                                      role="status"
                                    >
                                      {noteFeedback}
                                    </p>
                                  ) : null}
                                  {noteError ? (
                                    <p className="text-sm text-destructive" role="alert">
                                      {noteError}
                                    </p>
                                  ) : null}
                                </div>
                              </details>
                            </div>
                          ) : null}
                        </div>
                      ) : (
                        <div className="space-y-2 rounded-lg bg-muted/40 p-3 text-sm text-muted-foreground">
                          <p className="font-medium text-foreground">
                            No case or matter linked
                          </p>
                          <p>
                            Link a case or matter above to see its summary, events,
                            hearings and saved client documents here. The AI helper
                            can use the same context when you ask it to draft.
                          </p>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </aside>
            ) : null}
          </div>
        </div>
      )}

      {/* New draft dialog */}
      <Dialog open={newDraftOpen} onOpenChange={setNewDraftOpen}>
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>New draft</DialogTitle>
            <DialogDescription>
              Start blank or pick a format as a starting point. You can edit
              everything afterwards and link a case or matter once it is created.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <button
              type="button"
              className="flex w-full items-start gap-3 rounded-lg border border-border p-3 text-left transition-colors hover:border-primary/50 hover:bg-muted/40 disabled:opacity-60"
              onClick={handleNewBlankDraft}
              disabled={createMutation.isPending}
            >
              <FilePlus2
                aria-hidden="true"
                className="mt-0.5 size-4 shrink-0 text-primary"
              />
              <span className="min-w-0">
                <span className="block text-sm font-medium">Blank draft</span>
                <span className="block text-xs text-muted-foreground">
                  Start with an empty editor and use the AI helper if you need it.
                </span>
              </span>
            </button>
            {(overview?.templates.length ?? 0) > 0 ? (
              <div className="space-y-2">
                <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                  Starting formats
                </p>
                <div className="space-y-1.5">
                  {overview?.templates.map((template) => (
                    <button
                      key={template.code}
                      type="button"
                      aria-label={`Use template ${template.title}`}
                      className="flex w-full items-start justify-between gap-3 rounded-lg border border-border/70 p-3 text-left transition-colors hover:border-primary/50 hover:bg-muted/40 disabled:opacity-60"
                      onClick={() => handleUseTemplate(template.code)}
                      disabled={createMutation.isPending}
                    >
                      <span className="min-w-0 space-y-0.5">
                        <span className="block text-sm font-medium">
                          {template.title}
                        </span>
                        <span className="block text-xs text-muted-foreground">
                          {template.forum}
                        </span>
                        <span className="block text-xs text-muted-foreground">
                          {template.description}
                        </span>
                      </span>
                      <span className="shrink-0 text-xs font-medium text-primary">
                        Use
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        </DialogContent>
      </Dialog>

      {/* Before you file checks dialog */}
      <Dialog open={checksOpen} onOpenChange={setChecksOpen}>
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>Before you file</DialogTitle>
            <DialogDescription>
              Local checks run as you edit. Nothing leaves this server unless you
              use the AI helper.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div
              role="status"
              className={`rounded-lg border p-3 ${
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
            </div>
            <ul className="space-y-2 text-sm">
              <li className="flex items-start gap-2">
                {placeholders.length === 0 ? (
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-emerald-600"
                  />
                ) : (
                  <AlertTriangle
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-amber-600"
                  />
                )}
                <div className="min-w-0 space-y-1">
                  <span>
                    {placeholders.length === 0
                      ? "No unresolved placeholders."
                      : `Unresolved placeholders (${placeholders.length}): ${placeholders.join(", ")}`}
                  </span>
                  {placeholders.length > 0 ? (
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
                  ) : null}
                </div>
              </li>
              <li className="flex items-start gap-2">
                {bracketFields.length === 0 ? (
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-emerald-600"
                  />
                ) : (
                  <AlertTriangle
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-amber-600"
                  />
                )}
                <div className="min-w-0 space-y-1">
                  <span>
                    {bracketFields.length === 0
                      ? "No unresolved bracket fields."
                      : `Unresolved bracket fields (${bracketFields.length}): ${bracketFields.join(", ")}`}
                  </span>
                  {bracketFields.length > 0 ? (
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
                  ) : null}
                </div>
              </li>
              <li className="flex items-start gap-2">
                {verificationOk ? (
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-emerald-600"
                  />
                ) : (
                  <AlertTriangle
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-amber-600"
                  />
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
                        setActionMessage("Inserted verification clause.");
                      }}
                    >
                      Insert verification clause
                    </Button>
                  ) : null}
                </div>
              </li>
              <li className="flex items-start gap-2">
                {filingDateOk ? (
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-emerald-600"
                  />
                ) : (
                  <AlertTriangle
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-amber-600"
                  />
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
                    <AlertTriangle
                      aria-hidden="true"
                      className="mt-0.5 size-4 shrink-0 text-amber-600"
                    />
                  ) : (
                    <CheckCircle2
                      aria-hidden="true"
                      className="mt-0.5 size-4 shrink-0 text-emerald-600"
                    />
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
                {content.trim() ? (
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-emerald-600"
                  />
                ) : (
                  <AlertTriangle
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-amber-600"
                  />
                )}
                <span>
                  {content.trim()
                    ? "Draft content is not empty."
                    : "Draft content is empty. Start writing or insert a template."}
                </span>
              </li>
              <li className="flex items-start gap-2">
                {title.trim() ? (
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-emerald-600"
                  />
                ) : (
                  <AlertTriangle
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-amber-600"
                  />
                )}
                <span>
                  {title.trim()
                    ? "Draft title is set."
                    : "Add a title for this draft."}
                </span>
              </li>
              <li className="flex items-start gap-2">
                {linkCaseUid || linkMatterId ? (
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-emerald-600"
                  />
                ) : (
                  <AlertTriangle
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-amber-600"
                  />
                )}
                <span>
                  {linkCaseUid || linkMatterId
                    ? "Linked to a case or matter."
                    : "Link this draft to a case or matter."}
                </span>
              </li>
              <li className="flex items-start gap-2">
                {dirty || saveState === "error" ? (
                  <AlertTriangle
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-amber-600"
                  />
                ) : (
                  <CheckCircle2
                    aria-hidden="true"
                    className="mt-0.5 size-4 shrink-0 text-emerald-600"
                  />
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
            <div className="flex items-center justify-end gap-2 border-t pt-3">
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setChecksOpen(false)}
              >
                Done
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {printRequested && selectedDraftId && typeof document !== "undefined"
        ? createPortal(
            <div className="draft-print-root" aria-hidden="true">
              <article className="draft-print-document">
                {!contentHasLeadingHeading ? <h1>{printableTitle}</h1> : null}
                {content.trim() ? (
                  <div className="draft-print-body">
                    {renderMarkdown(content)}
                  </div>
                ) : (
                  <>
                    {contentHasLeadingHeading ? null : (
                      <p className="print-muted">Nothing to print yet.</p>
                    )}
                  </>
                )}
              </article>
            </div>,
            document.body,
          )
        : null}

      {/* Versions dialog */}
      <Dialog open={versionsOpen} onOpenChange={setVersionsOpen}>
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Versions &amp; snapshots</DialogTitle>
            <DialogDescription>
              Save a copy of the current draft before large edits. Restoring a
              snapshot replaces the current content.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-[160px] flex-1 space-y-1">
                <Label htmlFor="snapshot-label" className="text-xs">
                  Snapshot label
                </Label>
                <Input
                  id="snapshot-label"
                  aria-label="Snapshot label"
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
                <ClipboardCheck aria-hidden="true" />
                Save snapshot
              </Button>
            </div>
            {(draft?.snapshots.length ?? 0) === 0 ? (
              <p className="text-sm text-muted-foreground">
                No snapshots yet. Save one before a major rewrite so you can
                restore this version later.
              </p>
            ) : (
              <ul className="space-y-2">
                {draft?.snapshots.map((snapshot) => (
                  <li
                    key={snapshot.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 p-2.5 text-sm"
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
            )}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
