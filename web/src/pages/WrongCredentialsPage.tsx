import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Download,
  Pencil,
  RefreshCw,
  Upload,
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
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api, wrongCredentialsExportUrl } from "@/lib/api";
import {
  queryKeys,
  useClients,
  useClientsMeta,
  useWrongCredentials,
} from "@/lib/hooks";
import { formatStamp } from "@/pages/settings/shared";
import type {
  ClearWrongCredentialsResponse,
  Client,
  CredentialImportResponse,
  CredentialImportReportRow,
  WrongCredentialItem,
} from "@/types";
import { ClientFormDialog } from "./ClientsPage";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function itemKey(item: WrongCredentialItem): string {
  return `${item.client_id}|${item.client_key}|${item.portal}`;
}

function formatAttempt(value: string): string {
  if (!value) return "Not recorded";
  return formatStamp(value);
}

function findClientForItem(
  clients: Client[],
  item: WrongCredentialItem,
): Client | null {
  const byId = clients.find(
    (client) => item.client_id && client.id === item.client_id,
  );
  if (byId) return byId;
  const key = item.client_key.trim().toUpperCase();
  if (!key) return null;
  return (
    clients.find(
      (client) =>
        (client.pan && client.pan.toUpperCase() === key) ||
        (client.gst_username &&
          `GST:${client.gst_username.toUpperCase()}` === key) ||
        (client.tds_username &&
          `TDS:${client.tds_username.toUpperCase()}` === key),
    ) ?? null
  );
}

function ReportSection({
  title,
  rows,
  emptyLabel,
}: {
  title: string;
  rows: CredentialImportReportRow[];
  emptyLabel?: string;
}) {
  if (rows.length === 0) {
    return emptyLabel ? (
      <p className="text-xs text-muted-foreground">{emptyLabel}</p>
    ) : null;
  }
  return (
    <div className="space-y-1">
      <p className="text-xs font-semibold uppercase tracking-wide">{title}</p>
      <ul className="max-h-48 list-disc space-y-1 overflow-y-auto pl-5 text-xs">
        {rows.map((row, index) => (
          <li key={`${title}-${row.row}-${index}`}>
            Row {row.row} — {row.client || "Unknown client"}
            {row.portal ? ` (${row.portal})` : ""}:{" "}
            {row.reason || row.message || "No detail provided."}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function WrongCredentialsPage() {
  const queryClient = useQueryClient();
  const wrongQuery = useWrongCredentials();
  const clientsQuery = useClients();
  const metaQuery = useClientsMeta();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [clearResult, setClearResult] = useState<ClearWrongCredentialsResponse | null>(
    null,
  );
  const [importResult, setImportResult] = useState<CredentialImportResponse | null>(
    null,
  );
  const [formOpen, setFormOpen] = useState(false);
  const [editingClient, setEditingClient] = useState<Client | null>(null);
  const [focusPortal, setFocusPortal] = useState<string | null>(null);

  const items = wrongQuery.data?.items ?? [];
  const clients = clientsQuery.data?.clients ?? [];

  useEffect(() => {
    const known = new Set(items.map(itemKey));
    setSelectedKeys((current) => {
      const next = current.filter((key) => known.has(key));
      return next.length === current.length ? current : next;
    });
  }, [items]);

  const groups = useMemo(() => {
    const ordered: string[] = [];
    const seen = new Set<string>();
    for (const group of [
      ...(metaQuery.data?.groups ?? []),
      ...clients.map((client) => client.group),
    ]) {
      const trimmed = group.trim();
      if (trimmed && !seen.has(trimmed)) {
        seen.add(trimmed);
        ordered.push(trimmed);
      }
    }
    return ordered;
  }, [metaQuery.data, clients]);

  async function refreshData() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.wrongCredentials }),
      queryClient.invalidateQueries({ queryKey: queryKeys.clients }),
      queryClient.invalidateQueries({ queryKey: queryKeys.overview }),
    ]);
  }

  const clearMutation = useMutation({
    mutationFn: () =>
      api.clearWrongCredentials(
        items
          .filter((item) => selectedKeys.includes(itemKey(item)))
          .map((item) => ({
            client_id: item.client_id,
            client_key: item.client_key,
            portal: item.portal,
          })),
      ),
    onSuccess: async (result) => {
      setClearResult(result);
      setNotice(null);
      setSelectedKeys([]);
      await refreshData();
    },
  });

  const importMutation = useMutation({
    mutationFn: (file: File) => api.importWrongCredentials(file),
    onSuccess: async (result) => {
      setImportResult(result);
      setNotice(null);
      setClearResult(null);
      await refreshData();
    },
  });

  const selectedItems = useMemo(
    () => items.filter((item) => selectedKeys.includes(itemKey(item))),
    [items, selectedKeys],
  );

  function toggleSelected(item: WrongCredentialItem) {
    const key = itemKey(item);
    setSelectedKeys((current) =>
      current.includes(key)
        ? current.filter((entry) => entry !== key)
        : [...current, key],
    );
  }

  function toggleAllVisible() {
    const allSelected =
      items.length > 0 && items.every((item) => selectedKeys.includes(itemKey(item)));
    setSelectedKeys(allSelected ? [] : items.map(itemKey));
  }

  function openEdit(item: WrongCredentialItem) {
    const client = findClientForItem(clients, item);
    if (!client) {
      setNotice(
        "That client record was not found. Refresh the list and try again.",
      );
      return;
    }
    setNotice(null);
    setEditingClient(client);
    setFocusPortal(item.portal);
    setFormOpen(true);
  }

  const count = wrongQuery.data?.count ?? items.length;
  const clientCount =
    wrongQuery.data?.client_count ??
    new Set(items.map((item) => item.client_id || item.client_key)).size;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Wrong credentials
          </h1>
          <p className="text-sm text-muted-foreground">
            Portal sign-ins rejected for saved clients. These clients are
            skipped by automatic sync until the password is updated.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={clearMutation.isPending || selectedItems.length === 0}
            onClick={() => {
              setNotice(null);
              setClearResult(null);
              clearMutation.mutate();
            }}
          >
            <RefreshCw aria-hidden="true" />
            {clearMutation.isPending
              ? "Clearing..."
              : `Clear flags${selectedItems.length > 0 ? ` (${selectedItems.length})` : ""}`}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={importMutation.isPending}
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload aria-hidden="true" />
            {importMutation.isPending ? "Importing..." : "Import updated list"}
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".xlsx,.csv"
            className="sr-only"
            aria-label="Import wrong credentials file"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) {
                setImportResult(null);
                setNotice(null);
                setClearResult(null);
                importMutation.mutate(file);
              }
            }}
          />
          <Button asChild variant="outline">
            <a href={wrongCredentialsExportUrl("csv")} download>
              <Download aria-hidden="true" />
              Export CSV
            </a>
          </Button>
          <Button asChild variant="outline">
            <a href={wrongCredentialsExportUrl("xlsx")} download>
              <Download aria-hidden="true" />
              Export XLSX
            </a>
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={count > 0 ? "warning" : "success"}>
          {count} rejected {count === 1 ? "sign-in" : "sign-ins"}
        </Badge>
        <Badge variant="outline">
          {clientCount} {clientCount === 1 ? "client" : "clients"}
        </Badge>
      </div>

      <Alert variant="warning">
        <AlertTriangle aria-hidden="true" />
        <AlertTitle>Keep the exported list safe</AlertTitle>
        <AlertDescription>
          Exports include client names, portal usernames and a blank New
          Password column so you can fill in corrected passwords and import the
          list back. Saved passwords are never exported.
        </AlertDescription>
      </Alert>

      {notice ? (
        <Alert variant="success">
          <AlertTitle>Done</AlertTitle>
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      ) : null}

      {clearMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not clear the selected flags</AlertTitle>
          <AlertDescription>
            {errorText(clearMutation.error, "Please try again.")}
          </AlertDescription>
        </Alert>
      ) : null}

      {clearResult ? (
        <Alert variant={clearResult.skipped.length > 0 ? "warning" : "success"}>
          <AlertTitle>Flags cleared</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              Cleared {clearResult.cleared}{" "}
              {clearResult.cleared === 1 ? "warning" : "warnings"}.
              {clearResult.cleared > 0
                ? " Those clients can join automatic sync again."
                : ""}
            </p>
            {clearResult.skipped.length > 0 ? (
              <ul className="max-h-40 list-disc space-y-1 overflow-y-auto pl-5 text-xs">
                {clearResult.skipped.map((entry, index) => (
                  <li key={`${entry.client_id}-${entry.portal}-${index}`}>
                    {entry.client_id || entry.client_key || "Unknown client"}
                    {entry.portal ? ` (${entry.portal})` : ""}: {entry.reason}
                  </li>
                ))}
              </ul>
            ) : null}
          </AlertDescription>
        </Alert>
      ) : null}

      {importMutation.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not import the wrong-credentials list</AlertTitle>
          <AlertDescription>
            {errorText(
              importMutation.error,
              "Choose a CSV or XLSX wrong-credentials export and try again.",
            )}
          </AlertDescription>
        </Alert>
      ) : null}

      {importResult ? (
        <Alert
          variant={
            importResult.counts.unmatched > 0 || importResult.counts.invalid > 0
              ? "warning"
              : "success"
          }
        >
          <AlertTitle>Import finished</AlertTitle>
          <AlertDescription className="space-y-3">
            <p>
              Updated {importResult.counts.updated}, unmatched{" "}
              {importResult.counts.unmatched}, invalid{" "}
              {importResult.counts.invalid}.
            </p>
            <ReportSection
              title="Updated rows"
              rows={importResult.updated}
              emptyLabel="No rows were updated."
            />
            <ReportSection
              title="Unmatched rows"
              rows={importResult.unmatched}
            />
            <ReportSection title="Invalid rows" rows={importResult.invalid} />
          </AlertDescription>
        </Alert>
      ) : null}

      {wrongQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load wrong credentials</AlertTitle>
          <AlertDescription>
            {errorText(wrongQuery.error, "Please try again.")}
          </AlertDescription>
        </Alert>
      ) : wrongQuery.isPending ? (
        <Card>
          <CardContent className="space-y-3 p-4">
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
            <Skeleton className="h-8 w-full" />
          </CardContent>
        </Card>
      ) : items.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">No wrong credentials</CardTitle>
            <CardDescription>
              Every saved client portal login is currently in good standing.
              When a portal rejects a saved password, it will show up here and
              automatic sync will skip that client until it is fixed.
            </CardDescription>
          </CardHeader>
        </Card>
      ) : (
        <Card>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1000px] text-sm">
                <caption className="sr-only">
                  Clients with rejected portal credentials
                </caption>
                <thead>
                  <tr className="border-b bg-muted/50">
                    <th scope="col" className="w-8 px-3 py-2 text-left font-medium">
                      <input
                        type="checkbox"
                        className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        aria-label="Select all wrong credentials"
                        checked={
                          items.length > 0 &&
                          items.every((item) =>
                            selectedKeys.includes(itemKey(item)),
                          )
                        }
                        disabled={items.length === 0}
                        onChange={toggleAllVisible}
                      />
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Client
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Portal
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Username
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      First flagged
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Last failed
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Reason
                    </th>
                    <th scope="col" className="px-3 py-2 text-left font-medium">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => {
                    const key = itemKey(item);
                    const client = findClientForItem(clients, item);
                    return (
                      <tr key={key} className="border-b last:border-0">
                        <td className="px-3 py-2">
                          <input
                            type="checkbox"
                            className="size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                            aria-label={`Select ${item.name || item.client_key} ${item.portal_label || item.portal}`}
                            checked={selectedKeys.includes(key)}
                            onChange={() => toggleSelected(item)}
                          />
                        </td>
                        <td className="px-3 py-2">
                          <p className="font-medium">
                            {item.name || "Unnamed client"}
                          </p>
                          <p className="font-mono text-xs text-muted-foreground">
                            {item.pan || item.client_key}
                          </p>
                        </td>
                        <td className="px-3 py-2">
                          <span className="flex flex-wrap items-center gap-1">
                            <Badge variant="warning">
                              {item.portal_label || item.portal}
                            </Badge>
                            {item.legacy ? (
                              <Badge variant="outline">Legacy flag</Badge>
                            ) : null}
                          </span>
                        </td>
                        <td className="px-3 py-2">
                          {item.username || (
                            <span className="text-muted-foreground">Not set</span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-xs">
                          {formatAttempt(item.flagged_at)}
                        </td>
                        <td className="px-3 py-2 text-xs">
                          {formatAttempt(item.last_attempt)}
                        </td>
                        <td className="max-w-64 px-3 py-2">
                          {item.reason || "Portal rejected the saved credentials."}
                        </td>
                        <td className="px-3 py-2">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={!client}
                            aria-label={`Edit password for ${item.name || item.client_key}`}
                            onClick={() => openEdit(item)}
                          >
                            <Pencil aria-hidden="true" />
                            Edit password
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      <ClientFormDialog
        key={`${editingClient?.id ?? "wrong-credential"}-${focusPortal ?? ""}`}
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
    </div>
  );
}
