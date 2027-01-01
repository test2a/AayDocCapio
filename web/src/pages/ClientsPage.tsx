import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Download,
  FileDown,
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
import { queryKeys, useClients, useClientsMeta } from "@/lib/hooks";
import type { Client, ClientInput, ImportClientsResult } from "@/types";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

type SourceFilter = "all" | "income_tax" | "gst" | "tds";
type SortKey = "name" | "pan" | "group" | "sources" | "email" | "status";
type SortDirection = "asc" | "desc";

const ALL_GROUPS = "__all__";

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
      queryClient.invalidateQueries({ queryKey: queryKeys.overview }),
    ]);
  };
}

interface ClientFormDialogProps {
  open: boolean;
  client: Client | null;
  groups: string[];
  onOpenChange: (open: boolean) => void;
}

function ClientFormDialog({ open, client, groups, onOpenChange }: ClientFormDialogProps) {
  const invalidate = useInvalidateClientData();
  const [form, setForm] = useState<ClientFormState>(() => initialForm(client));
  const isEdit = client !== null;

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

  const [searchParams] = useSearchParams();
  const querySearch = searchParams.get("q") ?? "";
  const [search, setSearch] = useState(querySearch);
  const [groupFilter, setGroupFilter] = useState<string>(ALL_GROUPS);
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>("all");
  const [sortKey, setSortKey] = useState<SortKey>("name");
  const [sortDirection, setSortDirection] = useState<SortDirection>("asc");
  const [formOpen, setFormOpen] = useState(false);
  const [editingClient, setEditingClient] = useState<Client | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Client | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [importResult, setImportResult] = useState<ImportClientsResult | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setSearch(querySearch);
  }, [querySearch]);

  const clients = clientsQuery.data?.clients ?? [];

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
      if (!needle) return true;
      return [client.name, client.pan, client.email, client.group].some((value) =>
        value.toLowerCase().includes(needle),
      );
    });
    const factor = sortDirection === "asc" ? 1 : -1;
    return [...rows].sort(
      (a, b) => sortValue(a, sortKey).localeCompare(sortValue(b, sortKey)) * factor,
    );
  }, [clients, search, groupFilter, sourceFilter, sortKey, sortDirection]);

  const importMutation = useMutation({
    mutationFn: (file: File) => api.importClients(file),
    onSuccess: async (result) => {
      setImportResult(result);
      await invalidate();
    },
  });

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
    setFormOpen(true);
  }

  function openEdit(client: Client) {
    setEditingClient(client);
    setFormOpen(true);
  }

  function clearFilters() {
    setSearch("");
    setGroupFilter(ALL_GROUPS);
    setSourceFilter("all");
  }

  const hasActiveFilters =
    search.trim() !== "" || groupFilter !== ALL_GROUPS || sourceFilter !== "all";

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
            Search by name, PAN/TAN, email or group, then filter by group or
            source.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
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
        </CardContent>
      </Card>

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
              <table className="w-full min-w-[760px] text-sm">
                <caption className="sr-only">Clients saved on this server</caption>
                <thead>
                  <tr className="border-b bg-muted/50">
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
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((client) => (
                    <tr key={client.id} className="border-b last:border-0">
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
                        <span className="flex gap-1">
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
                  ))}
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
        key={editingClient?.id ?? "new-client"}
        open={formOpen}
        client={editingClient}
        groups={groups}
        onOpenChange={(open) => {
          setFormOpen(open);
          if (!open) setEditingClient(null);
        }}
      />
      <DeleteClientDialog
        client={deleteTarget}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        onDeleted={(message) => setNotice(message)}
      />
    </div>
  );
}
