import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Download,
  FileDown,
  History,
  Pencil,
  Plus,
  Trash2,
  Upload,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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
import { ApiError, api } from "@/lib/api";
import {
  queryKeys,
  useClientHistory,
  useClients,
  useClientsHistory,
  useClientsMeta,
} from "@/lib/hooks";
import type {
  Client,
  ClientHistorySummary,
  ClientInput,
  ImportClientsResult,
} from "@/types";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

type SourceFilter = "all" | "income_tax" | "gst" | "tds";
type DownloadStatusFilter =
  | "all"
  | "downloaded"
  | "failed"
  | "partial"
  | "queued"
  | "not_run"
  | "other";
type SortKey = "name" | "pan" | "group" | "sources" | "email" | "status";
type SortDirection = "asc" | "desc";

const ALL_GROUPS = "__all__";

function historyBadgeVariant(
  category: string,
): "success" | "destructive" | "warning" | "secondary" | "outline" {
  if (category === "downloaded") return "success";
  if (category === "failed") return "destructive";
  if (category === "partial") return "warning";
  if (category === "queued") return "secondary";
  return "outline";
}

function formatHistoryTime(value: string | undefined): string {
  if (!value) return "Time not recorded";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function sourceLabels(client: Client): string[] {
  const labels: string[] = [];
  if (client.enable_income_tax) labels.push("Income Tax");
  if (client.enable_gst) labels.push("GST");
  if (client.enable_tds) labels.push("TDS");
  return labels;
}

function statusLabel(client: Client): string {
  return client.credential_invalid ? "Check sign-in details" : "OK";
}

function sortValue(client: Client, key: SortKey): string {
  switch (key) {
    case "pan":
      return client.pan.toLowerCase();
    case "group":
      return client.group.toLowerCase();
    case "sources":
      return sourceLabels(client).join(", ").toLowerCase();
    case "email":
      return client.email.toLowerCase();
    case "status":
      return statusLabel(client).toLowerCase();
    default:
      return client.name.toLowerCase();
  }
}

function matchesSource(client: Client, source: SourceFilter): boolean {
  if (source === "income_tax") return client.enable_income_tax;
  if (source === "gst") return client.enable_gst;
  if (source === "tds") return client.enable_tds;
  return true;
}

interface ClientFormState {
  name: string;
  pan: string;
  dob: string;
  password: string;
  email: string;
  cc: string;
  group: string;
  enableIncomeTax: boolean;
  gstUsername: string;
  gstPassword: string;
  enableGst: boolean;
  tdsUsername: string;
  tdsPassword: string;
  enableTds: boolean;
}

function initialForm(client: Client | null): ClientFormState {
  return {
    name: client?.name ?? "",
    pan: client?.pan ?? "",
    dob: "",
    password: "",
    email: client?.email ?? "",
    cc: client?.cc ?? "",
    group: client?.group ?? "",
    enableIncomeTax: client?.enable_income_tax ?? true,
    gstUsername: client?.gst_username ?? "",
    gstPassword: "",
    enableGst: client?.enable_gst ?? false,
    tdsUsername: client?.tds_username ?? "",
    tdsPassword: "",
    enableTds: client?.enable_tds ?? false,
  };
}

function buildBody(form: ClientFormState): ClientInput {
  const body: ClientInput = {
    name: form.name.trim(),
    pan: form.pan.trim(),
    email: form.email.trim(),
    cc: form.cc.trim(),
    group: form.group.trim(),
    gst_username: form.gstUsername.trim(),
    tds_username: form.tdsUsername.trim(),
    enable_income_tax: form.enableIncomeTax,
    enable_gst: form.enableGst,
    enable_tds: form.enableTds,
  };
  // Blank secrets are omitted on edit so the server keeps the saved value.
  if (form.dob.trim()) body.dob = form.dob.trim();
  if (form.password) body.password = form.password;
  if (form.gstPassword) body.gst_password = form.gstPassword;
  if (form.tdsPassword) body.tds_password = form.tdsPassword;
  return body;
}

function useInvalidateClientData() {
  const queryClient = useQueryClient();
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.clients }),
      queryClient.invalidateQueries({ queryKey: queryKeys.clientsMeta }),
      queryClient.invalidateQueries({ queryKey: ["clients-history"] }),
      queryClient.invalidateQueries({ queryKey: ["client-history"] }),
      queryClient.invalidateQueries({ queryKey: queryKeys.overview }),
      queryClient.invalidateQueries({ queryKey: queryKeys.wrongCredentials }),
    ]);
  };
}

const PORTAL_FOCUS_FIELDS: Record<string, string> = {
  income_tax: "client-password",
  gst: "client-gst-password",
  tds: "client-tds-password",
};

interface ClientFormDialogProps {
  open: boolean;
  client: Client | null;
  groups: string[];
  onOpenChange: (open: boolean) => void;
  focusPortal?: string | null;
}

export function ClientFormDialog({
  open,
  client,
  groups,
  onOpenChange,
  focusPortal,
}: ClientFormDialogProps) {
  const invalidate = useInvalidateClientData();
  const [form, setForm] = useState<ClientFormState>(() => initialForm(client));
  const isEdit = client !== null;

  useEffect(() => {
    if (!open || !focusPortal) return;
    const fieldId = PORTAL_FOCUS_FIELDS[focusPortal];
    if (!fieldId) return;
    const timer = window.setTimeout(() => {
      const field = document.getElementById(fieldId);
      if (field instanceof HTMLElement) {
        field.focus();
        field.scrollIntoView?.({ block: "center" });
      }
    }, 50);
    return () => window.clearTimeout(timer);
  }, [open, focusPortal, client?.id]);

  const update = (patch: Partial<ClientFormState>) =>
    setForm((prev) => ({ ...prev, ...patch }));

  const mutation = useMutation({
    mutationFn: (body: ClientInput) =>
      client ? api.updateClient(client.id, body) : api.createClient(body),
    onSuccess: async () => {
      await invalidate();
      onOpenChange(false);
    },
  });

  const dobHint =
    isEdit && client.has_birth_date
      ? "A date of birth is saved. Leave blank to keep it."
      : "Use DD-MM-YYYY, for example 01-01-1990.";
  const passwordHint =
    isEdit && client.has_it_credential
      ? "A password is saved. Leave blank to keep it."
      : "Leave blank only if this client does not use Income Tax sign-in.";
  const gstPasswordHint =
    isEdit && client.has_gst_credential
      ? "A GST password is saved. Leave blank to keep it."
      : "Leave blank if there is no GST password.";
  const tdsPasswordHint =
    isEdit && client.has_tds_credential
      ? "A TDS password is saved. Leave blank to keep it."
      : "Leave blank if there is no TDS password.";

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{isEdit ? "Edit client" : "Add client"}</DialogTitle>
          <DialogDescription>
            {isEdit
              ? "Saved passwords and date of birth stay as they are unless you type a new value."
              : "Fill in the details for this client. Passwords are saved only on this server."}
          </DialogDescription>
        </DialogHeader>

        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault();
            mutation.mutate(buildBody(form));
          }}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="client-name">Name</Label>
              <Input
                id="client-name"
                value={form.name}
                onChange={(e) => update({ name: e.target.value })}
                placeholder="Sample Client"
                autoComplete="off"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="client-pan">PAN/TAN</Label>
              <Input
                id="client-pan"
                value={form.pan}
                onChange={(e) => update({ pan: e.target.value.toUpperCase() })}
                placeholder="AABCP1234F"
                autoComplete="off"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="client-email">Email</Label>
              <Input
                id="client-email"
                type="email"
                value={form.email}
                onChange={(e) => update({ email: e.target.value })}
                placeholder="client@example.com"
                autoComplete="off"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="client-cc">CC</Label>
              <Input
                id="client-cc"
                value={form.cc}
                onChange={(e) => update({ cc: e.target.value })}
                placeholder="cc@example.com"
                autoComplete="off"
              />
              <p className="text-xs text-muted-foreground">
                Another email address to copy on messages, if any.
              </p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="client-group">Group</Label>
              <Input
                id="client-group"
                value={form.group}
                onChange={(e) => update({ group: e.target.value })}
                placeholder="Sample Group"
                autoComplete="off"
                list="client-groups"
              />
              <datalist id="client-groups">
                {groups.map((group) => (
                  <option key={group} value={group} />
                ))}
              </datalist>
            </div>
          </div>

          <fieldset className="space-y-3 rounded-md border p-4">
            <legend className="px-1 text-sm font-medium">Income Tax</legend>
            <div className="flex items-center gap-2">
              <input
                id="client-enable-income-tax"
                type="checkbox"
                className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                checked={form.enableIncomeTax}
                onChange={(e) => update({ enableIncomeTax: e.target.checked })}
              />
              <Label htmlFor="client-enable-income-tax">
                Enable Income Tax downloads
              </Label>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="client-dob">Date of birth (DOB)</Label>
                <Input
                  id="client-dob"
                  value={form.dob}
                  onChange={(e) => update({ dob: e.target.value })}
                  placeholder="01-01-1990"
                  autoComplete="off"
                />
                <p className="text-xs text-muted-foreground">{dobHint}</p>
              </div>
              <div className="space-y-2">
                <Label htmlFor="client-password">Income Tax password</Label>
                <Input
                  id="client-password"
                  type="password"
                  value={form.password}
                  onChange={(e) => update({ password: e.target.value })}
                  placeholder={isEdit ? "Leave blank to keep saved password" : "testpass"}
                  autoComplete="new-password"
                />
                <p className="text-xs text-muted-foreground">{passwordHint}</p>
              </div>
            </div>
          </fieldset>

          <fieldset className="space-y-3 rounded-md border p-4">
            <legend className="px-1 text-sm font-medium">GST</legend>
            <div className="flex items-center gap-2">
              <input
                id="client-enable-gst"
                type="checkbox"
                className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                checked={form.enableGst}
                onChange={(e) => update({ enableGst: e.target.checked })}
              />
              <Label htmlFor="client-enable-gst">Enable GST downloads</Label>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="client-gst-username">GST username</Label>
                <Input
                  id="client-gst-username"
                  value={form.gstUsername}
                  onChange={(e) => update({ gstUsername: e.target.value })}
                  placeholder="samplegst"
                  autoComplete="off"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="client-gst-password">GST password</Label>
                <Input
                  id="client-gst-password"
                  type="password"
                  value={form.gstPassword}
                  onChange={(e) => update({ gstPassword: e.target.value })}
                  placeholder={isEdit ? "Leave blank to keep saved password" : "testpass"}
                  autoComplete="new-password"
                />
                <p className="text-xs text-muted-foreground">{gstPasswordHint}</p>
              </div>
            </div>
          </fieldset>

          <fieldset className="space-y-3 rounded-md border p-4">
            <legend className="px-1 text-sm font-medium">TDS</legend>
            <div className="flex items-center gap-2">
              <input
                id="client-enable-tds"
                type="checkbox"
                className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                checked={form.enableTds}
                onChange={(e) => update({ enableTds: e.target.checked })}
              />
              <Label htmlFor="client-enable-tds">Enable TDS downloads</Label>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="client-tds-username">TDS username</Label>
                <Input
                  id="client-tds-username"
                  value={form.tdsUsername}
                  onChange={(e) => update({ tdsUsername: e.target.value })}
                  placeholder="sampletds"
                  autoComplete="off"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="client-tds-password">TDS password</Label>
                <Input
                  id="client-tds-password"
                  type="password"
                  value={form.tdsPassword}
                  onChange={(e) => update({ tdsPassword: e.target.value })}
                  placeholder={isEdit ? "Leave blank to keep saved password" : "testpass"}
                  autoComplete="new-password"
                />
                <p className="text-xs text-muted-foreground">{tdsPasswordHint}</p>
              </div>
            </div>
          </fieldset>

          {mutation.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not save the client</AlertTitle>
              <AlertDescription>
                {errorText(mutation.error, "Please check the details and try again.")}
              </AlertDescription>
            </Alert>
          ) : null}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={mutation.isPending}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending
                ? "Saving…"
                : isEdit
                  ? "Save changes"
                  : "Save client"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

interface DeleteClientDialogProps {
  client: Client | null;
  onOpenChange: (open: boolean) => void;
  onDeleted: (message: string) => void;
}

function DeleteClientDialog({ client, onOpenChange, onDeleted }: DeleteClientDialogProps) {
  const invalidate = useInvalidateClientData();
  const mutation = useMutation({
    mutationFn: (id: string) => api.deleteClient(id),
    onSuccess: async (result) => {
      await invalidate();
      onDeleted(result.message);
      onOpenChange(false);
    },
  });

  return (
    <Dialog
      open={client !== null}
      onOpenChange={(open) => {
        if (!open) onOpenChange(false);
      }}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Delete client?</DialogTitle>
          <DialogDescription>
            {client
              ? `Are you sure you want to delete ${client.name} (${client.pan})? This removes the client and its saved sign-in details from this server. This cannot be undone.`
              : ""}
          </DialogDescription>
        </DialogHeader>
        {mutation.isError ? (
          <Alert variant="destructive">
            <AlertTitle>Could not delete the client</AlertTitle>
            <AlertDescription>
              {errorText(mutation.error, "Please try again.")}
            </AlertDescription>
          </Alert>
        ) : null}
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={mutation.isPending}
          >
            Cancel
          </Button>
          <Button
            type="button"
            variant="destructive"
            disabled={!client || mutation.isPending}
            onClick={() => {
              if (client) mutation.mutate(client.id);
            }}
          >
            <Trash2 aria-hidden="true" />
            {mutation.isPending ? "Deleting…" : "Delete client"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

interface BulkDeleteClientsDialogProps {
  clients: Client[];
  onOpenChange: (open: boolean) => void;
  onDeleted: (message: string) => void;
}

function BulkDeleteClientsDialog({
  clients,
  onOpenChange,
  onDeleted,
}: BulkDeleteClientsDialogProps) {
  const invalidate = useInvalidateClientData();
  const open = clients.length > 0;
  const mutation = useMutation({
    mutationFn: (ids: string[]) => api.bulkDeleteClients(ids),
    onSuccess: async (result) => {
      await invalidate();
      onDeleted(result.message);
      onOpenChange(false);
    },
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onOpenChange(false);
      }}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Delete selected clients?</DialogTitle>
          <DialogDescription>
            {open
              ? `Are you sure you want to delete ${clients.length} ${
                  clients.length === 1 ? "client" : "clients"
                } (${clients.map((client) => client.name).join(", ")})? This removes them and their saved sign-in details from this server. This cannot be undone.`
              : ""}
          </DialogDescription>
        </DialogHeader>
        {mutation.isError ? (
          <Alert variant="destructive">
            <AlertTitle>Could not delete the selected clients</AlertTitle>
            <AlertDescription>
              {errorText(mutation.error, "Please try again.")}
            </AlertDescription>
          </Alert>
        ) : null}
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => onOpenChange(false)}
            disabled={mutation.isPending}
          >
            Cancel
          </Button>
          <Button
            type="button"
            variant="destructive"
            disabled={!open || mutation.isPending}
            onClick={() => {
              if (open) mutation.mutate(clients.map((client) => client.id));
            }}
          >
            <Trash2 aria-hidden="true" />
            {mutation.isPending ? "Deleting…" : "Delete clients"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

interface ClientHistoryDialogProps {
  client: Client | null;
  onOpenChange: (open: boolean) => void;
}

function ClientHistoryDialog({ client, onOpenChange }: ClientHistoryDialogProps) {
  const historyQuery = useClientHistory(client?.id ?? null, client !== null);

  return (
    <Dialog
      open={client !== null}
      onOpenChange={(next) => {
        if (!next) onOpenChange(false);
      }}
    >
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>
            {client ? `${client.name} history` : "Client history"}
          </DialogTitle>
          <DialogDescription>
            {client
              ? `${client.pan || "No PAN/TAN"} | saved download results and portal runs.`
              : ""}
          </DialogDescription>
        </DialogHeader>

        {historyQuery.isPending ? (
          <p className="text-sm text-muted-foreground">Loading history…</p>
        ) : historyQuery.isError ? (
          <Alert variant="destructive">
            <AlertTitle>Could not load the client history</AlertTitle>
            <AlertDescription className="space-y-2">
              <p>
                {errorText(
                  historyQuery.error,
                  "Something went wrong. Please try again.",
                )}
              </p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void historyQuery.refetch()}
              >
                Try again
              </Button>
            </AlertDescription>
          </Alert>
        ) : historyQuery.data ? (
          <div className="space-y-5">
            <section aria-label="Download history" className="space-y-2">
              <h3 className="text-sm font-semibold">Download history</h3>
              {historyQuery.data.downloads.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No downloads recorded yet.
                </p>
              ) : (
                historyQuery.data.downloads.map((group) => (
                  <div key={`downloads-${group.year}`} className="space-y-1">
                    <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {group.year}
                    </h4>
                    <ul className="space-y-1">
                      {group.entries.map((entry) => (
                        <li
                          key={`${group.year}-${entry.doc_type}`}
                          className="flex flex-wrap items-start justify-between gap-2 rounded-md border bg-background p-3 text-sm"
                        >
                          <div>
                            <p className="font-medium">{entry.label}</p>
                            <p className="text-xs text-muted-foreground">
                              {formatHistoryTime(entry.ts)}
                            </p>
                          </div>
                          <Badge variant={historyBadgeVariant(entry.category)}>
                            {entry.status_label}
                          </Badge>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))
              )}
            </section>

            <section aria-label="Portal runs" className="space-y-2">
              <h3 className="text-sm font-semibold">
                Portal runs ({historyQuery.data.total_runs})
              </h3>
              {historyQuery.data.runs.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No portal runs recorded yet.
                </p>
              ) : (
                historyQuery.data.runs.map((group) => (
                  <div key={`runs-${group.year}`} className="space-y-1">
                    <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {group.year}
                    </h4>
                    <ol className="space-y-1">
                      {group.entries.map((entry, index) => (
                        <li
                          key={`${group.year}-${entry.ts}-${index}`}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-md border bg-background px-3 py-2 text-sm"
                        >
                          <span>{formatHistoryTime(entry.ts)}</span>
                          <span className="text-muted-foreground">
                            {entry.status || "Finished"}
                          </span>
                        </li>
                      ))}
                    </ol>
                  </div>
                ))
              )}
            </section>
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

function SortHeader({
  label,
  sortKey,
  activeKey,
  direction,
  onSort,
}: {
  label: string;
  sortKey: SortKey;
  activeKey: SortKey;
  direction: SortDirection;
  onSort: (key: SortKey) => void;
}) {
  const active = activeKey === sortKey;
  return (
    <th
      scope="col"
      aria-sort={active ? (direction === "asc" ? "ascending" : "descending") : undefined}
      className="px-3 py-2 text-left font-medium"
    >
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className="-ml-2 h-auto px-2 py-1 text-left"
        aria-label={`Sort by ${label}`}
        onClick={() => onSort(sortKey)}
      >
        {label}
        {active ? (
          <span aria-hidden="true">{direction === "asc" ? "↑" : "↓"}</span>
        ) : null}
      </Button>
    </th>
  );
}

export function ClientsPage() {
  const clientsQuery = useClients();
  const metaQuery = useClientsMeta();
  const invalidate = useInvalidateClientData();

  const [searchParams, setSearchParams] = useSearchParams();
  const querySearch = searchParams.get("q") ?? "";
  const [search, setSearch] = useState(querySearch);
  const [groupFilter, setGroupFilter] = useState<string>(ALL_GROUPS);
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>("all");
  const [downloadStatusFilter, setDownloadStatusFilter] =
    useState<DownloadStatusFilter>("all");
  const [historyYear, setHistoryYear] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("name");
  const [sortDirection, setSortDirection] = useState<SortDirection>("asc");
  const [formOpen, setFormOpen] = useState(false);
  const [editingClient, setEditingClient] = useState<Client | null>(null);
  const [focusPortal, setFocusPortal] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Client | null>(null);
  const [historyClient, setHistoryClient] = useState<Client | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkGroup, setBulkGroup] = useState("");
  const [bulkDeleteOpen, setBulkDeleteOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [importResult, setImportResult] = useState<ImportClientsResult | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setSearch(querySearch);
  }, [querySearch]);

  const clients = clientsQuery.data?.clients ?? [];
  const editId = searchParams.get("edit");
  const editPortal = searchParams.get("portal");
  const invalidClientCount = clients.filter((client) => client.credential_invalid).length;

  useEffect(() => {
    if (!editId || clients.length === 0) return;
    const target = clients.find((client) => client.id === editId);
    if (!target) return;
    setEditingClient(target);
    setFocusPortal(editPortal);
    setFormOpen(true);
    const next = new URLSearchParams(searchParams);
    next.delete("edit");
    next.delete("portal");
    setSearchParams(next, { replace: true });
  }, [editId, editPortal, clients, searchParams, setSearchParams]);

  const historyQuery = useClientsHistory(historyYear);
  const historyYears = historyQuery.data?.years ?? [];
  const selectedYear = historyYear || historyQuery.data?.year || "";
  const historyByClient = historyQuery.data?.clients;

  useEffect(() => {
    const known = new Set(clients.map((client) => client.id));
    setSelectedIds((current) => {
      const next = current.filter((id) => known.has(id));
      return next.length === current.length ? current : next;
    });
  }, [clients]);

  const groups = useMemo(() => {
    const ordered: string[] = [];
    const seen = new Set<string>();
    for (const group of [...(metaQuery.data?.groups ?? []), ...clients.map((c) => c.group)]) {
      const trimmed = group.trim();
      if (trimmed && !seen.has(trimmed)) {
        seen.add(trimmed);
        ordered.push(trimmed);
      }
    }
    return ordered;
  }, [metaQuery.data, clients]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const rows = clients.filter((client) => {
      if (groupFilter !== ALL_GROUPS && client.group !== groupFilter) return false;
      if (!matchesSource(client, sourceFilter)) return false;
      if (downloadStatusFilter !== "all" && historyByClient) {
        const category = historyByClient[client.id]?.category ?? "not_run";
        if (category !== downloadStatusFilter) return false;
      }
      if (!needle) return true;
      return [client.name, client.pan, client.email, client.group].some((value) =>
        value.toLowerCase().includes(needle),
      );
    });
    const factor = sortDirection === "asc" ? 1 : -1;
    return [...rows].sort(
      (a, b) => sortValue(a, sortKey).localeCompare(sortValue(b, sortKey)) * factor,
    );
  }, [
    clients,
    search,
    groupFilter,
    sourceFilter,
    downloadStatusFilter,
    historyByClient,
    sortKey,
    sortDirection,
  ]);

  const importMutation = useMutation({
    mutationFn: (file: File) => api.importClients(file),
    onSuccess: async (result) => {
      setImportResult(result);
      await invalidate();
    },
  });

  const bulkGroupMutation = useMutation({
    mutationFn: (vars: { ids: string[]; group: string }) =>
      api.bulkGroupClients(vars.ids, vars.group),
    onSuccess: async (result) => {
      await invalidate();
      setSelectedIds([]);
      setBulkGroup("");
      setNotice(result.message);
    },
  });

  const selectedClients = useMemo(
    () => clients.filter((client) => selectedIds.includes(client.id)),
    [clients, selectedIds],
  );

  function toggleSelected(id: string) {
    setSelectedIds((current) =>
      current.includes(id)
        ? current.filter((entry) => entry !== id)
        : [...current, id],
    );
  }

  function toggleAllVisible() {
    const visibleIds = filtered.map((client) => client.id);
    const allSelected =
      visibleIds.length > 0 && visibleIds.every((id) => selectedIds.includes(id));
    setSelectedIds((current) => {
      if (allSelected) {
        return current.filter((id) => !visibleIds.includes(id));
      }
      return Array.from(new Set([...current, ...visibleIds]));
    });
  }

  function toggleSort(key: SortKey) {
    if (key === sortKey) {
      setSortDirection((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDirection("asc");
    }
  }

  function openAdd() {
    setEditingClient(null);
    setFocusPortal(null);
    setFormOpen(true);
  }

  function openEdit(client: Client) {
    setEditingClient(client);
    setFocusPortal(null);
    setFormOpen(true);
  }

  function clearFilters() {
    setSearch("");
    setGroupFilter(ALL_GROUPS);
    setSourceFilter("all");
    setDownloadStatusFilter("all");
  }

  const hasActiveFilters =
    search.trim() !== "" ||
    groupFilter !== ALL_GROUPS ||
    sourceFilter !== "all" ||
    downloadStatusFilter !== "all";

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Clients</h1>
          <p className="text-sm text-muted-foreground">
            Clients saved on this server, with their sign-in details kept only
            here.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {invalidClientCount > 0 ? (
            <Button asChild variant="outline">
              <Link to="/clients/wrong-credentials">
                <AlertTriangle aria-hidden="true" />
                Wrong credentials ({invalidClientCount})
              </Link>
            </Button>
          ) : null}
          <Button type="button" onClick={openAdd}>
            <Plus aria-hidden="true" />
            Add client
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={importMutation.isPending}
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload aria-hidden="true" />
            {importMutation.isPending ? "Importing…" : "Import"}
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".xlsx,.csv"
            className="sr-only"
            aria-label="Import clients file"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) {
                setImportResult(null);
                importMutation.mutate(file);
              }
            }}
          />
          <Button asChild variant="outline">
            <a href="/api/clients/template" download>
              <FileDown aria-hidden="true" />
              Download template
            </a>
          </Button>
          <Button asChild variant="outline">
            <a href="/api/clients/export" download>
              <Download aria-hidden="true" />
              Export
            </a>
          </Button>
        </div>
      </div>

      <Alert variant="warning">
        <AlertTriangle aria-hidden="true" />
        <AlertTitle>Keep the export file safe</AlertTitle>
        <AlertDescription>
          The export file includes saved passwords in plain text. Keep it
          somewhere safe.
        </AlertDescription>
      </Alert>

      {invalidClientCount > 0 ? (
        <Alert variant="warning">
          <AlertTriangle aria-hidden="true" />
          <AlertTitle>
            {invalidClientCount}{" "}
            {invalidClientCount === 1 ? "client needs" : "clients need"} updated
            sign-in details
          </AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              Portal sign-in was rejected. Those clients are skipped by
              automatic sync until the password is updated.
            </p>
            <Button asChild variant="outline" size="sm">
              <Link to="/clients/wrong-credentials">
                Open wrong credentials
              </Link>
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {notice ? (
        <Alert variant="success">
          <AlertTitle>Done</AlertTitle>
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      ) : null}

      {importMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not import clients</AlertTitle>
          <AlertDescription>
            {errorText(importMutation.error, "Please try again with an Excel or CSV file.")}
          </AlertDescription>
        </Alert>
      ) : null}

      {importResult ? (
        <Alert variant={importResult.errors.length > 0 ? "warning" : "success"}>
          <AlertTitle>Import finished</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              Added {importResult.added}{" "}
              {importResult.added === 1 ? "client" : "clients"}. Updated{" "}
              {importResult.updated}{" "}
              {importResult.updated === 1 ? "client" : "clients"}.
            </p>
            {importResult.errors.length > 0 ? (
              <ul className="max-h-40 list-disc space-y-1 overflow-y-auto pl-5">
                {importResult.errors.map((error, index) => (
                  <li key={`${error}-${index}`}>{error}</li>
                ))}
              </ul>
            ) : null}
          </AlertDescription>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Find a client</CardTitle>
          <CardDescription>
            Search by name, PAN/TAN, email or group, then filter by group,
            source or last download status.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <div className="space-y-2">
            <Label htmlFor="clients-search">Search clients</Label>
            <Input
              id="clients-search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search name, PAN, email or group"
              type="search"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="clients-group-filter">Filter by group</Label>
            <Select value={groupFilter} onValueChange={setGroupFilter}>
              <SelectTrigger id="clients-group-filter" aria-label="Filter by group">
                <SelectValue placeholder="All groups" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL_GROUPS}>All groups</SelectItem>
                {groups.map((group) => (
                  <SelectItem key={group} value={group}>
                    {group}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="clients-source-filter">Source</Label>
            <Select
              value={sourceFilter}
              onValueChange={(value) => setSourceFilter(value as SourceFilter)}
            >
              <SelectTrigger id="clients-source-filter" aria-label="Filter by source">
                <SelectValue placeholder="All sources" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All sources</SelectItem>
                <SelectItem value="income_tax">Income Tax</SelectItem>
                <SelectItem value="gst">GST</SelectItem>
                <SelectItem value="tds">TDS</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="clients-history-year">History year</Label>
            <Select
              value={selectedYear}
              onValueChange={setHistoryYear}
              disabled={historyYears.length === 0}
            >
              <SelectTrigger id="clients-history-year" aria-label="History year">
                <SelectValue placeholder="Choose a year" />
              </SelectTrigger>
              <SelectContent>
                {historyYears.map((year) => (
                  <SelectItem key={year} value={year}>
                    {year}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="clients-status-filter">Download status</Label>
            <Select
              value={downloadStatusFilter}
              onValueChange={(value) =>
                setDownloadStatusFilter(value as DownloadStatusFilter)
              }
            >
              <SelectTrigger id="clients-status-filter" aria-label="Filter by download status">
                <SelectValue placeholder="All statuses" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All statuses</SelectItem>
                <SelectItem value="downloaded">Downloaded</SelectItem>
                <SelectItem value="failed">Failed</SelectItem>
                <SelectItem value="partial">Partially completed</SelectItem>
                <SelectItem value="queued">Requested</SelectItem>
                <SelectItem value="not_run">Not run yet</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      {historyQuery.isError ? (
        <Alert variant="warning">
          <AlertTriangle aria-hidden="true" />
          <AlertTitle>Could not load download history</AlertTitle>
          <AlertDescription>
            {errorText(
              historyQuery.error,
              "The client list still works, but last download statuses are not available.",
            )}
          </AlertDescription>
        </Alert>
      ) : null}

      {selectedIds.length > 0 ? (
        <Card aria-label="Bulk client actions">
          <CardContent className="flex flex-wrap items-end gap-3 p-4">
            <p className="mr-auto text-sm font-medium">
              {selectedIds.length}{" "}
              {selectedIds.length === 1 ? "client" : "clients"} selected
            </p>
            <div className="min-w-[13rem] space-y-1">
              <Label htmlFor="clients-bulk-group">Group for selected clients</Label>
              <Input
                id="clients-bulk-group"
                value={bulkGroup}
                onChange={(event) => setBulkGroup(event.target.value)}
                placeholder="Sample Group"
                list="clients-bulk-groups"
              />
              <datalist id="clients-bulk-groups">
                {groups.map((group) => (
                  <option key={group} value={group} />
                ))}
              </datalist>
            </div>
            <Button
              type="button"
              size="sm"
              disabled={!bulkGroup.trim() || bulkGroupMutation.isPending}
              onClick={() =>
                bulkGroupMutation.mutate({
                  ids: selectedIds,
                  group: bulkGroup.trim(),
                })
              }
            >
              {bulkGroupMutation.isPending ? "Saving…" : "Add to group"}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={bulkGroupMutation.isPending}
              onClick={() =>
                bulkGroupMutation.mutate({ ids: selectedIds, group: "" })
              }
            >
              Remove from group
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => setSelectedIds([])}
            >
              Clear selection
            </Button>
            <Button
              type="button"
              size="sm"
              variant="destructive"
              onClick={() => setBulkDeleteOpen(true)}
            >
              <Trash2 aria-hidden="true" />
              Delete selected
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {bulkGroupMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not update the selected clients</AlertTitle>
          <AlertDescription>
            {errorText(bulkGroupMutation.error, "Please try again.")}
          </AlertDescription>
        </Alert>
      ) : null}

      {clientsQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading clients">
          <p className="text-sm text-muted-foreground">Loading clients…</p>
          <Skeleton className="h-10 w-full" />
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
              There are no clients on this server yet. Use Add client to add
              one by hand, or Import to bring in a list from a spreadsheet
              file. You can download the template above to see the right
              columns.
            </CardDescription>
          </CardHeader>
        </Card>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[960px] text-sm">
                <caption className="sr-only">Clients saved on this server</caption>
                <thead>
                  <tr className="border-b bg-muted/50">
                    <th scope="col" className="w-8 px-3 py-2 text-left font-medium">
                      <input
                        type="checkbox"
                        className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        aria-label="Select all visible clients"
                        checked={
                          filtered.length > 0 &&
                          filtered.every((client) => selectedIds.includes(client.id))
                        }
                        disabled={filtered.length === 0}
                        onChange={toggleAllVisible}
                      />
                    </th>
                    <SortHeader
                      label="Name"
                      sortKey="name"
                      activeKey={sortKey}
                      direction={sortDirection}
                      onSort={toggleSort}
                    />
                    <SortHeader
                      label="PAN/TAN"
                      sortKey="pan"
                      activeKey={sortKey}
                      direction={sortDirection}
                      onSort={toggleSort}
                    />
                    <SortHeader
                      label="Group"
                      sortKey="group"
                      activeKey={sortKey}
                      direction={sortDirection}
                      onSort={toggleSort}
                    />
                    <SortHeader
                      label="Sources"
                      sortKey="sources"
                      activeKey={sortKey}
                      direction={sortDirection}
                      onSort={toggleSort}
                    />
                    <SortHeader
                      label="Email"
                      sortKey="email"
                      activeKey={sortKey}
                      direction={sortDirection}
                      onSort={toggleSort}
                    />
                    <SortHeader
                      label="Status"
                      sortKey="status"
                      activeKey={sortKey}
                      direction={sortDirection}
                      onSort={toggleSort}
                    />
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Download
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((client) => {
                    const history: ClientHistorySummary | undefined =
                      historyByClient?.[client.id];
                    return (
                    <tr key={client.id} className="border-b last:border-0">
                      <td className="px-3 py-2">
                        <input
                          type="checkbox"
                          className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          aria-label={`Select ${client.name}`}
                          checked={selectedIds.includes(client.id)}
                          onChange={() => toggleSelected(client.id)}
                        />
                      </td>
                      <td className="px-3 py-2 font-medium">{client.name}</td>
                      <td className="px-3 py-2 font-mono text-xs">{client.pan}</td>
                      <td className="px-3 py-2">{client.group || "—"}</td>
                      <td className="px-3 py-2">
                        {sourceLabels(client).length > 0 ? (
                          <span className="flex flex-wrap gap-1">
                            {sourceLabels(client).map((label) => (
                              <Badge key={label} variant="secondary">
                                {label}
                              </Badge>
                            ))}
                          </span>
                        ) : (
                          "None"
                        )}
                      </td>
                      <td className="px-3 py-2">{client.email || "—"}</td>
                      <td className="px-3 py-2">
                        <Badge
                          variant={client.credential_invalid ? "warning" : "success"}
                        >
                          {statusLabel(client)}
                        </Badge>
                      </td>
                      <td className="px-3 py-2">
                        {history ? (
                          <Badge variant={historyBadgeVariant(history.category)}>
                            {history.status_label}
                          </Badge>
                        ) : historyQuery.isPending ? (
                          <span className="text-xs text-muted-foreground">…</span>
                        ) : (
                          <span className="text-xs text-muted-foreground">—</span>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <span className="flex flex-wrap gap-1">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            aria-label={`History for ${client.name}`}
                            onClick={() => setHistoryClient(client)}
                          >
                            <History aria-hidden="true" />
                            History
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            aria-label={`Edit ${client.name}`}
                            onClick={() => openEdit(client)}
                          >
                            <Pencil aria-hidden="true" />
                            Edit
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            aria-label={`Delete ${client.name}`}
                            onClick={() => {
                              setNotice(null);
                              setDeleteTarget(client);
                            }}
                          >
                            <Trash2 aria-hidden="true" />
                            Delete
                          </Button>
                        </span>
                      </td>
                    </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {filtered.length === 0 ? (
              <div className="space-y-3 p-6 text-center">
                <p className="text-sm font-medium">No clients match your filters</p>
                <p className="text-sm text-muted-foreground">
                  Try a different search, or clear the filters to see every
                  client.
                </p>
                {hasActiveFilters ? (
                  <Button type="button" variant="outline" onClick={clearFilters}>
                    Clear filters
                  </Button>
                ) : null}
              </div>
            ) : null}
          </CardContent>
        </Card>
      )}

      <ClientFormDialog
        // Remount per client so editing a different row starts from scratch.
        key={`${editingClient?.id ?? "new-client"}-${focusPortal ?? ""}`}
        open={formOpen}
        client={editingClient}
        groups={groups}
        focusPortal={focusPortal}
        onOpenChange={(open) => {
          setFormOpen(open);
          if (!open) {
            setEditingClient(null);
            setFocusPortal(null);
          }
        }}
      />
      <DeleteClientDialog
        client={deleteTarget}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        onDeleted={(message) => setNotice(message)}
      />
      <ClientHistoryDialog
        client={historyClient}
        onOpenChange={(open) => {
          if (!open) setHistoryClient(null);
        }}
      />
      <BulkDeleteClientsDialog
        clients={bulkDeleteOpen ? selectedClients : []}
        onOpenChange={(open) => {
          if (!open) setBulkDeleteOpen(false);
        }}
        onDeleted={(message) => {
          setSelectedIds([]);
          setBulkDeleteOpen(false);
          setNotice(message);
        }}
      />
    </div>
  );
}
