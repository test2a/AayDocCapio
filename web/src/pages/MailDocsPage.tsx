import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Mail, RefreshCw } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import { queryKeys, useMailOptions } from "@/lib/hooks";
import type { MailClient, MailClientOverride, MailSendResponse } from "@/types";

interface RecipientEdit {
  email: string;
  cc: string;
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function validEmail(value: string): boolean {
  const text = value.trim();
  return (
    text.length > 0 &&
    text.length <= 254 &&
    /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(text)
  );
}

function splitCc(raw: string): string[] {
  return raw
    .split(/[;,]/)
    .map((part) => part.trim())
    .filter(Boolean);
}

export function MailDocsPage() {
  const queryClient = useQueryClient();
  const optionsQuery = useMailOptions();
  const options = optionsQuery.data;

  const [year, setYear] = useState("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [edits, setEdits] = useState<Record<string, RecipientEdit>>({});
  const [filter, setFilter] = useState("");
  const [sendResult, setSendResult] = useState<MailSendResponse | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);

  useEffect(() => {
    if (!year && options && options.years.length > 0) {
      setYear(options.years[0]);
    }
  }, [options, year]);

  const sendMutation = useMutation({
    mutationFn: (body: {
      year_label: string;
      client_ids: string[];
      overrides?: MailClientOverride[];
    }) => api.sendMail(body),
    onSuccess: async (result) => {
      setSendResult(result);
      setSendError(null);
      await queryClient.invalidateQueries({ queryKey: queryKeys.activity(200) });
    },
    onError: (error) => {
      setSendResult(null);
      setSendError(errorText(error, "Could not send the mail. Please try again."));
    },
  });

  const scanMutation = useMutation({
    mutationFn: (yearLabel: string) => api.scanMail(yearLabel),
    onSuccess: (data) => {
      setSelectedIds([]);
      setEdits(
        Object.fromEntries(
          data.clients.map((client) => [
            client.client_id,
            { email: client.email, cc: client.cc },
          ]),
        ),
      );
      setFilter("");
      setSendResult(null);
      setSendError(null);
    },
  });

  const scanData = scanMutation.data;
  const scanClients = scanData?.clients ?? [];
  const smtpConfigured = options?.smtp_configured ?? false;
  const activeTemplate =
    options?.templates.find((template) => template.name === options.active_template) ??
    null;
  const activeSubject =
    options?.active_template_subject ?? activeTemplate?.subject ?? "";
  const activeBody = options?.active_template_body ?? "";

  function editFor(client: MailClient): RecipientEdit {
    return edits[client.client_id] ?? { email: client.email, cc: client.cc };
  }

  function hasEmail(client: MailClient): boolean {
    return editFor(client).email.trim() !== "";
  }

  function updateEdit(client: MailClient, field: keyof RecipientEdit, value: string) {
    setEdits((prev) => {
      const current = prev[client.client_id] ?? {
        email: client.email,
        cc: client.cc,
      };
      return {
        ...prev,
        [client.client_id]: { ...current, [field]: value },
      };
    });
  }

  const query = filter.trim().toLowerCase();
  const visibleClients = query
    ? scanClients.filter((client) => {
        const edit = editFor(client);
        return (
          client.name.toLowerCase().includes(query) ||
          client.pan.toLowerCase().includes(query) ||
          edit.email.toLowerCase().includes(query) ||
          edit.cc.toLowerCase().includes(query)
        );
      })
    : scanClients;
  const selectableClients = visibleClients.filter((client) => hasEmail(client));
  const selectedCount = selectedIds.length;

  function toggleClient(client: MailClient) {
    setSelectedIds((prev) =>
      prev.includes(client.client_id)
        ? prev.filter((id) => id !== client.client_id)
        : [...prev, client.client_id],
    );
  }

  function selectAll() {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const client of selectableClients) next.add(client.client_id);
      return Array.from(next);
    });
  }

  function clearSelection() {
    setSelectedIds([]);
  }

  function handleScan() {
    if (!year) return;
    scanMutation.mutate(year);
  }

  function handleSend() {
    if (!scanData || selectedIds.length === 0 || !smtpConfigured) return;
    const selectedClients = scanClients.filter((client) =>
      selectedIds.includes(client.client_id),
    );
    const overrides: MailClientOverride[] = [];
    for (const client of selectedClients) {
      const edit = editFor(client);
      const email = edit.email.trim();
      const cc = edit.cc.trim();
      const label = client.name || "this client";
      if (!email) {
        setSendResult(null);
        setSendError(`Enter an email address for ${label}.`);
        return;
      }
      if (!validEmail(email)) {
        setSendResult(null);
        setSendError(`Enter a valid email address for ${label}.`);
        return;
      }
      const ccParts = splitCc(cc);
      if (ccParts.some((address) => !validEmail(address))) {
        setSendResult(null);
        setSendError(`Enter a valid CC email address for ${label}.`);
        return;
      }
      if (email !== client.email.trim() || cc !== client.cc.trim()) {
        overrides.push({
          client_id: client.client_id,
          email,
          cc: ccParts.join("; "),
        });
      }
    }
    setSendError(null);
    const body: {
      year_label: string;
      client_ids: string[];
      overrides?: MailClientOverride[];
    } = {
      year_label: scanData.year_label || year,
      client_ids: selectedIds,
    };
    if (overrides.length > 0) body.overrides = overrides;
    sendMutation.mutate(body);
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Mail Docs to Clients</h1>
        <p className="text-sm text-muted-foreground">
          Pick a year, scan the saved documents for each client and email the
          documents from this server.
        </p>
      </div>

      {optionsQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading mail options">
          <p className="text-sm text-muted-foreground">Loading mail options…</p>
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      ) : optionsQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load mail options</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {errorText(
                optionsQuery.error,
                "Something went wrong. Please try again.",
              )}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void optionsQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : options ? (
        <>
          {!smtpConfigured ? (
            <Alert variant="warning">
              <AlertTriangle aria-hidden="true" />
              <AlertTitle>Email is not set up yet</AlertTitle>
              <AlertDescription>
                Email is not set up yet. Configure SMTP under Settings &gt;
                Email before sending.{" "}
                <Link
                  to="/settings?section=email"
                  className="font-medium text-primary underline underline-offset-4 hover:no-underline"
                >
                  Open Email settings
                </Link>
              </AlertDescription>
            </Alert>
          ) : null}

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                Email template
              </h2>
              <CardDescription>
                The server uses the active template for every message and for
                choosing which documents are attached.{" "}
                <Link
                  to="/settings?section=email"
                  className="font-medium text-primary underline underline-offset-4 hover:no-underline"
                >
                  Manage templates and SMTP in Settings
                </Link>
                .
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex flex-wrap items-center gap-3">
                <p className="text-sm">
                  Active template:{" "}
                  <span className="font-medium">
                    {options.active_template || "None"}
                  </span>
                </p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void optionsQuery.refetch()}
                  disabled={optionsQuery.isFetching}
                >
                  {optionsQuery.isFetching ? "Refreshing…" : "Refresh template"}
                </Button>
              </div>
              {activeSubject ? (
                <p className="text-sm text-muted-foreground">
                  Subject: {activeSubject}
                </p>
              ) : null}
              {activeBody ? (
                <div className="space-y-1">
                  <p className="text-sm font-medium">Message preview</p>
                  <pre
                    aria-label="Active email template body"
                    tabIndex={0}
                    className="max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-md border bg-muted/40 p-3 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {activeBody}
                  </pre>
                  <p className="text-xs text-muted-foreground">
                    Placeholders such as {"{client_name}"}, {"{pan}"}, {"{ay}"},{" "}
                    {"{firm_name}"} and {"{documents}"} are filled in for each
                    client when sending.
                  </p>
                </div>
              ) : null}
              {options.templates.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No email templates are available.
                </p>
              ) : (
                <ul className="space-y-1 text-sm">
                  {options.templates.map((template) => (
                    <li
                      key={template.name}
                      className="flex flex-wrap items-center gap-2"
                    >
                      <span className="font-medium">{template.name}</span>
                      <span className="text-muted-foreground">
                        {template.subject}
                      </span>
                      {template.name === options.active_template ? (
                        <Badge variant="success">Active</Badge>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
              {options.firm_name ? (
                <p className="text-xs text-muted-foreground">
                  Sender firm: {options.firm_name}
                </p>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                Scan clients
              </h2>
              <CardDescription>
                Find saved documents for each client in the selected year. If
                email is not set up you can still scan the files.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-wrap items-end gap-3">
                <div className="w-full space-y-2 sm:w-56">
                  <Label htmlFor="mail-year">Year</Label>
                  <select
                    id="mail-year"
                    className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    value={year}
                    onChange={(event) => setYear(event.target.value)}
                    disabled={options.years.length === 0}
                  >
                    {options.years.length === 0 ? (
                      <option value="">No years available</option>
                    ) : (
                      options.years.map((item) => (
                        <option key={item} value={item}>
                          {item}
                        </option>
                      ))
                    )}
                  </select>
                </div>
                <Button
                  type="button"
                  onClick={handleScan}
                  disabled={scanMutation.isPending || !year}
                >
                  {scanMutation.isPending ? (
                    "Scanning…"
                  ) : (
                    <>
                      <RefreshCw aria-hidden="true" />
                      Scan clients
                    </>
                  )}
                </Button>
              </div>

              {options.years.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No years are available from the server yet.
                </p>
              ) : null}

              {scanMutation.isError ? (
                <Alert variant="destructive">
                  <AlertTitle>Could not scan clients</AlertTitle>
                  <AlertDescription>
                    {errorText(
                      scanMutation.error,
                      "Something went wrong while scanning. Please try again.",
                    )}
                  </AlertDescription>
                </Alert>
              ) : null}

              {scanMutation.isPending ? (
                <div className="space-y-2" aria-label="Scanning clients">
                  <Skeleton className="h-8 w-full" />
                  <Skeleton className="h-8 w-full" />
                </div>
              ) : null}
            </CardContent>
          </Card>

          {scanData ? (
            <Card>
              <CardHeader>
                <h2 className="text-lg font-semibold leading-none tracking-tight">
                  Clients ready for mail
                </h2>
                <CardDescription>
                  {scanClients.length}{" "}
                  {scanClients.length === 1 ? "client" : "clients"} found for{" "}
                  {scanData.year_label || year}.{" "}
                  {scanClients.filter((client) => hasEmail(client)).length} with an
                  email address.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {scanClients.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No matching clients were found for this year. Run a download
                    first or choose another year.
                  </p>
                ) : (
                  <>
                    <div className="space-y-2 sm:max-w-sm">
                      <Label htmlFor="mail-filter">Filter clients</Label>
                      <input
                        id="mail-filter"
                        type="search"
                        value={filter}
                        onChange={(event) => setFilter(event.target.value)}
                        placeholder="Search by name, PAN or email"
                        className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      />
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={selectAll}
                        disabled={selectableClients.length === 0}
                      >
                        Select all
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={clearSelection}
                        disabled={selectedCount === 0}
                      >
                        Clear
                      </Button>
                      <span
                        className="text-sm text-muted-foreground"
                        aria-live="polite"
                      >
                        {selectedCount}{" "}
                        {selectedCount === 1 ? "client" : "clients"} selected
                      </span>
                    </div>

                    {visibleClients.length === 0 ? (
                      <p className="text-sm text-muted-foreground">
                        No clients match your filter.
                      </p>
                    ) : (
                      <div className="overflow-x-auto rounded-md border">
                        <table className="w-full min-w-[880px] text-sm">
                          <caption className="sr-only">
                            Clients and documents found for the selected year
                          </caption>
                          <thead className="bg-muted/50 text-left text-muted-foreground">
                            <tr>
                              <th scope="col" className="px-3 py-2 font-medium">
                                Select
                              </th>
                              <th scope="col" className="px-3 py-2 font-medium">
                                Name
                              </th>
                              <th scope="col" className="px-3 py-2 font-medium">
                                PAN
                              </th>
                              <th scope="col" className="px-3 py-2 font-medium">
                                Email
                              </th>
                              <th scope="col" className="px-3 py-2 font-medium">
                                CC
                              </th>
                              <th scope="col" className="px-3 py-2 font-medium">
                                Attachments
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {visibleClients.map((client) => {
                              const edit = editFor(client);
                              const checkboxId = `mail-client-${client.client_id}`;
                              const emailPresent = edit.email.trim() !== "";
                              return (
                                <tr
                                  key={client.client_id}
                                  className="border-t align-top"
                                >
                                  <td className="px-3 py-2">
                                    <input
                                      id={checkboxId}
                                      type="checkbox"
                                      className="mt-0.5 size-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                                      aria-label={`Select ${client.name}`}
                                      checked={selectedIds.includes(client.client_id)}
                                      disabled={
                                        !emailPresent &&
                                        !selectedIds.includes(client.client_id)
                                      }
                                      onChange={() => toggleClient(client)}
                                    />
                                  </td>
                                  <td className="px-3 py-2 font-medium">
                                    {client.name}
                                  </td>
                                  <td className="px-3 py-2 font-mono text-xs">
                                    {client.pan || "-"}
                                  </td>
                                  <td className="px-3 py-2">
                                    <input
                                      type="email"
                                      aria-label={`Email for ${client.name}`}
                                      value={edit.email}
                                      onChange={(event) =>
                                        updateEdit(client, "email", event.target.value)
                                      }
                                      placeholder="name@example.com"
                                      className="h-8 w-full min-w-[180px] rounded-md border border-input bg-background px-2 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                                    />
                                    {!emailPresent ? (
                                      <span className="mt-1 block text-xs text-muted-foreground">
                                        No email address
                                      </span>
                                    ) : null}
                                  </td>
                                  <td className="px-3 py-2">
                                    <input
                                      type="text"
                                      aria-label={`CC for ${client.name}`}
                                      value={edit.cc}
                                      onChange={(event) =>
                                        updateEdit(client, "cc", event.target.value)
                                      }
                                      placeholder="optional; separate with ;"
                                      className="h-8 w-full min-w-[160px] rounded-md border border-input bg-background px-2 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                                    />
                                  </td>
                                  <td className="px-3 py-2">
                                    {client.attachments.length === 0 ? (
                                      <span className="text-muted-foreground">
                                        No attachments
                                      </span>
                                    ) : (
                                      <div className="space-y-1">
                                        <p className="text-xs text-muted-foreground">
                                          {client.attachments.length}{" "}
                                          {client.attachments.length === 1
                                            ? "file"
                                            : "files"}
                                        </p>
                                        <ul className="list-disc space-y-1 pl-4 text-xs">
                                          {client.attachments.map((attachment) => (
                                            <li key={attachment.name}>
                                              <span className="break-all font-mono">
                                                {attachment.name}
                                              </span>{" "}
                                              <span className="text-muted-foreground">
                                                ({attachment.size_label})
                                              </span>
                                            </li>
                                          ))}
                                        </ul>
                                      </div>
                                    )}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}

                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center gap-3">
                        <Button
                          type="button"
                          onClick={handleSend}
                          disabled={
                            !smtpConfigured ||
                            selectedCount === 0 ||
                            sendMutation.isPending
                          }
                        >
                          <Mail aria-hidden="true" />
                          {sendMutation.isPending ? "Sending…" : "Send mail"}
                        </Button>
                        {!smtpConfigured ? (
                          <span className="text-sm text-muted-foreground">
                            Sending is turned off until email is set up in
                            Settings &gt; Email.
                          </span>
                        ) : null}
                      </div>
                      <p className="text-xs text-muted-foreground">
                        You can change the email or CC for a client before
                        sending. Changed addresses are also saved to the client
                        record. Email activity is recorded in the email log on
                        the{" "}
                        <Link
                          to="/activity"
                          className="underline underline-offset-4"
                        >
                          Activity Log
                        </Link>{" "}
                        page.
                      </p>
                    </div>

                    {sendError ? (
                      <Alert variant="destructive">
                        <AlertTitle>Could not send the mail</AlertTitle>
                        <AlertDescription>{sendError}</AlertDescription>
                      </Alert>
                    ) : null}

                    {sendResult ? (
                      <Alert
                        variant={sendResult.failed > 0 ? "warning" : "success"}
                      >
                        <AlertTitle>Mail finished</AlertTitle>
                        <AlertDescription className="space-y-3">
                          <p>
                            {sendResult.sent} sent, {sendResult.failed} failed.
                          </p>
                          <div className="overflow-x-auto rounded-md border bg-background">
                            <table className="w-full min-w-[420px] text-sm">
                              <caption className="sr-only">
                                Mail sending results
                              </caption>
                              <thead className="bg-muted/50 text-left text-muted-foreground">
                                <tr>
                                  <th
                                    scope="col"
                                    className="px-3 py-2 font-medium"
                                  >
                                    Client
                                  </th>
                                  <th
                                    scope="col"
                                    className="px-3 py-2 font-medium"
                                  >
                                    Status
                                  </th>
                                  <th
                                    scope="col"
                                    className="px-3 py-2 font-medium"
                                  >
                                    Message
                                  </th>
                                </tr>
                              </thead>
                              <tbody>
                                {sendResult.results.map((row) => (
                                  <tr
                                    key={row.client_id}
                                    className="border-t align-top"
                                  >
                                    <td className="px-3 py-2 font-medium">
                                      {row.name}
                                    </td>
                                    <td className="px-3 py-2">
                                      <Badge
                                        variant={
                                          row.status === "sent"
                                            ? "success"
                                            : "destructive"
                                        }
                                      >
                                        {row.status === "sent"
                                          ? "Sent"
                                          : "Failed"}
                                      </Badge>
                                    </td>
                                    <td className="px-3 py-2">
                                      {row.message || "-"}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </AlertDescription>
                      </Alert>
                    ) : null}
                  </>
                )}
              </CardContent>
            </Card>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
