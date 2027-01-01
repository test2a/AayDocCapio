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
import type { MailSendResponse } from "@/types";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

export function MailDocsPage() {
  const queryClient = useQueryClient();
  const optionsQuery = useMailOptions();
  const options = optionsQuery.data;

  const [year, setYear] = useState("");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [sendResult, setSendResult] = useState<MailSendResponse | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);

  useEffect(() => {
    if (!year && options && options.years.length > 0) {
      setYear(options.years[0]);
    }
  }, [options, year]);

  const sendMutation = useMutation({
    mutationFn: (body: { year_label: string; client_ids: string[] }) =>
      api.sendMail(body),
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
    onSuccess: () => {
      setSelectedIds([]);
      setSendResult(null);
      setSendError(null);
    },
  });

  const scanData = scanMutation.data;
  const scanClients = scanData?.clients ?? [];
  const selectableClients = scanClients.filter((client) => client.has_email);
  const selectedCount = selectedIds.length;
  const smtpConfigured = options?.smtp_configured ?? false;
  const activeTemplate =
    options?.templates.find((template) => template.name === options.active_template) ??
    null;

  function toggleClient(clientId: string) {
    setSelectedIds((prev) =>
      prev.includes(clientId)
        ? prev.filter((id) => id !== clientId)
        : [...prev, clientId],
    );
  }

  function selectAll() {
    setSelectedIds(selectableClients.map((client) => client.client_id));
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
    setSendError(null);
    sendMutation.mutate({
      year_label: scanData.year_label || year,
      client_ids: selectedIds,
    });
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
                The server uses the active template for every message.{" "}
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
              <p className="text-sm">
                Active template:{" "}
                <span className="font-medium">
                  {options.active_template || "None"}
                </span>
              </p>
              {activeTemplate ? (
                <p className="text-sm text-muted-foreground">
                  Subject: {activeTemplate.subject}
                </p>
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
                  {scanData.year_label || year}. {selectableClients.length} with an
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

                    <div className="overflow-x-auto rounded-md border">
                      <table className="w-full min-w-[760px] text-sm">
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
                          {scanClients.map((client) => {
                            const checkboxId = `mail-client-${client.client_id}`;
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
                                    disabled={!client.has_email}
                                    onChange={() => toggleClient(client.client_id)}
                                  />
                                </td>
                                <td className="px-3 py-2 font-medium">
                                  {client.name}
                                </td>
                                <td className="px-3 py-2 font-mono text-xs">
                                  {client.pan || "-"}
                                </td>
                                <td className="px-3 py-2">
                                  {client.has_email && client.email ? (
                                    client.email
                                  ) : (
                                    <span className="text-muted-foreground">
                                      No email address
                                    </span>
                                  )}
                                </td>
                                <td className="px-3 py-2">
                                  {client.cc || "-"}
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
                        Email activity is recorded in the email log on the{" "}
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
