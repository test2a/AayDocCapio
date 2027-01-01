import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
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
import { ApiError, api } from "@/lib/api";
import { queryKeys, useClients, useLitigation } from "@/lib/hooks";

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function formatAmount(value: number): string {
  if (!Number.isFinite(value)) return "INR 0";
  const hasFraction = !Number.isInteger(value);
  return `INR ${value.toLocaleString("en-IN", {
    minimumFractionDigits: hasFraction ? 2 : 0,
    maximumFractionDigits: 2,
  })}`;
}

export function LitigationPage() {
  const queryClient = useQueryClient();
  const litigationQuery = useLitigation();
  const clientsQuery = useClients();

  const data = litigationQuery.data;
  const matters = data?.matters ?? [];
  const fees = data?.fees ?? [];
  const hearings = data?.hearings ?? {};
  const history = data?.history ?? {};
  const clients = clientsQuery.data?.clients ?? [];

  // Add matter form state.
  const [clientId, setClientId] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [matterNotice, setMatterNotice] = useState<string | null>(null);
  const [matterError, setMatterError] = useState<string | null>(null);

  // Drafting section state.
  const [caseUid, setCaseUid] = useState("");
  const [dateLabel, setDateLabel] = useState("");
  const [note, setNote] = useState("");
  const [hearingNotice, setHearingNotice] = useState<string | null>(null);
  const [hearingError, setHearingError] = useState<string | null>(null);
  const [noteNotice, setNoteNotice] = useState<string | null>(null);
  const [noteError, setNoteError] = useState<string | null>(null);

  const caseOptions = useMemo(() => {
    const keys = new Set<string>();
    for (const key of Object.keys(hearings)) keys.add(key);
    for (const key of Object.keys(history)) keys.add(key);
    for (const key of Object.keys(data?.case_matter_map ?? {})) keys.add(key);
    return Array.from(keys);
  }, [hearings, history, data]);

  useEffect(() => {
    if (!caseUid && caseOptions.length > 0) {
      setCaseUid(caseOptions[0]);
    }
  }, [caseOptions, caseUid]);

  const matterMutation = useMutation({
    mutationFn: (body: {
      client_pan: string;
      client_name: string;
      title: string;
      description: string;
    }) => api.createLitigationMatter(body),
    onSuccess: async () => {
      setMatterNotice("Matter added.");
      setMatterError(null);
      setClientId("");
      setTitle("");
      setDescription("");
      await queryClient.invalidateQueries({ queryKey: queryKeys.litigation });
    },
    onError: (error) => {
      setMatterNotice(null);
      setMatterError(errorText(error, "Could not add the matter. Please try again."));
    },
  });

  const hearingMutation = useMutation({
    mutationFn: (body: { case_uid: string; date_label: string }) =>
      api.addLitigationHearing(body),
    onSuccess: async () => {
      setHearingNotice("Hearing added.");
      setHearingError(null);
      setDateLabel("");
      await queryClient.invalidateQueries({ queryKey: queryKeys.litigation });
    },
    onError: (error) => {
      setHearingNotice(null);
      setHearingError(errorText(error, "Could not add the hearing. Please try again."));
    },
  });

  const noteMutation = useMutation({
    mutationFn: (body: { case_uid: string; note: string }) => api.addLitigationNote(body),
    onSuccess: async () => {
      setNoteNotice("Note added.");
      setNoteError(null);
      setNote("");
      await queryClient.invalidateQueries({ queryKey: queryKeys.litigation });
    },
    onError: (error) => {
      setNoteNotice(null);
      setNoteError(errorText(error, "Could not add the note. Please try again."));
    },
  });

  const hearingCount = Object.values(hearings).reduce(
    (total, entries) => total + (Array.isArray(entries) ? entries.length : 0),
    0,
  );
  const tribunalCount =
    (data?.itat_cases?.length ?? 0) +
    (data?.gstat_cases?.length ?? 0) +
    (data?.cestat_cases?.length ?? 0);
  const outstanding = fees
    .filter((fee) => fee.status.toLowerCase() === "outstanding")
    .reduce((sum, fee) => {
      const amount = Number(fee.amount);
      return sum + (Number.isFinite(amount) ? amount : 0);
    }, 0);

  const selectedClient = clients.find((client) => client.id === clientId) ?? null;
  const selectedCase = caseUid.trim();
  const selectedHearings = selectedCase ? (hearings[selectedCase] ?? []) : [];
  const selectedHistory = selectedCase ? (history[selectedCase] ?? []) : [];

  function submitMatter(event: React.FormEvent) {
    event.preventDefault();
    setMatterNotice(null);
    setMatterError(null);
    if (!selectedClient) {
      setMatterError("Choose a client for this matter.");
      return;
    }
    if (!title.trim()) {
      setMatterError("Enter a matter title.");
      return;
    }
    matterMutation.mutate({
      client_pan: selectedClient.pan,
      client_name: selectedClient.name,
      title: title.trim(),
      description: description.trim(),
    });
  }

  function submitHearing(event: React.FormEvent) {
    event.preventDefault();
    setHearingNotice(null);
    setHearingError(null);
    if (!selectedCase) {
      setHearingError("Enter a case first.");
      return;
    }
    if (!dateLabel.trim()) {
      setHearingError("Enter a hearing date.");
      return;
    }
    hearingMutation.mutate({ case_uid: selectedCase, date_label: dateLabel.trim() });
  }

  function submitNote(event: React.FormEvent) {
    event.preventDefault();
    setNoteNotice(null);
    setNoteError(null);
    if (!selectedCase) {
      setNoteError("Enter a case first.");
      return;
    }
    if (!note.trim()) {
      setNoteError("Enter a note.");
      return;
    }
    noteMutation.mutate({ case_uid: selectedCase, note: note.trim() });
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Litigation &amp; Drafting</h1>
        <p className="text-sm text-muted-foreground">
          Track litigation matters, fees, hearings and case notes in one place on
          this server.
        </p>
      </div>

      {litigationQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading litigation">
          <p className="text-sm text-muted-foreground">Loading litigation…</p>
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
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Matters
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-semibold">{matters.length}</p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Fee entries
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-semibold">{fees.length}</p>
                <p className="text-xs text-muted-foreground">
                  Outstanding: {formatAmount(outstanding)}
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Hearings
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-semibold">{hearingCount}</p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-medium text-muted-foreground">
                  Tribunal cases
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-2xl font-semibold">{tribunalCount}</p>
                <p className="text-xs text-muted-foreground">
                  ITAT {data?.itat_cases?.length ?? 0}, GSTAT{" "}
                  {data?.gstat_cases?.length ?? 0}, CESTAT{" "}
                  {data?.cestat_cases?.length ?? 0}
                </p>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                Matters
              </h2>
              <CardDescription>
                Each matter shows the client, the title and any fees linked to it.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6">
              {matters.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No matters yet. Add a matter using the form below.
                </p>
              ) : (
                <ul className="space-y-3">
                  {matters.map((matter) => {
                    const matterFees = fees.filter(
                      (fee) => fee.matter_id === matter.id,
                    );
                    return (
                      <li key={matter.id} className="space-y-2 rounded-md border p-4">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <h3 className="text-sm font-semibold">{matter.title}</h3>
                            <p className="text-sm text-muted-foreground">
                              {matter.client_name}
                              {matter.client_pan ? (
                                <span className="ml-2 font-mono text-xs">
                                  {matter.client_pan}
                                </span>
                              ) : null}
                            </p>
                          </div>
                          {matter.created ? (
                            <span className="text-xs text-muted-foreground">
                              {matter.created}
                            </span>
                          ) : null}
                        </div>
                        {matter.description ? (
                          <p className="text-sm">{matter.description}</p>
                        ) : null}
                        {matterFees.length > 0 ? (
                          <div className="space-y-1">
                            <p className="text-xs font-medium text-muted-foreground">
                              Fees
                            </p>
                            <ul className="space-y-1 text-sm">
                              {matterFees.map((fee) => (
                                <li
                                  key={fee.id}
                                  className="flex flex-wrap items-center gap-2"
                                >
                                  <span className="font-medium">{fee.label}</span>
                                  <Badge variant="secondary">{fee.kind}</Badge>
                                  <span className="font-mono text-xs">
                                    {formatAmount(fee.amount)}
                                  </span>
                                  <Badge
                                    variant={
                                      fee.status.toLowerCase() === "outstanding"
                                        ? "warning"
                                        : "outline"
                                    }
                                  >
                                    {fee.status}
                                  </Badge>
                                  {fee.date ? (
                                    <span className="text-xs text-muted-foreground">
                                      {fee.date}
                                    </span>
                                  ) : null}
                                </li>
                              ))}
                            </ul>
                          </div>
                        ) : (
                          <p className="text-xs text-muted-foreground">
                            No fees recorded for this matter.
                          </p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}

              <div className="space-y-4 rounded-md border p-4">
                <div>
                  <h3 className="text-sm font-semibold">Add a matter</h3>
                  <p className="text-sm text-muted-foreground">
                    Pick a saved client, then give the matter a short title.
                  </p>
                </div>
                {clientsQuery.isPending ? (
                  <p className="text-sm text-muted-foreground">Loading clients…</p>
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
                  <p className="text-sm text-muted-foreground">
                    No clients found. Add a client on the Clients page first.
                  </p>
                ) : (
                  <form className="space-y-4" onSubmit={submitMatter} noValidate>
                    <div className="space-y-2">
                      <Label htmlFor="litigation-client">Client</Label>
                      <select
                        id="litigation-client"
                        className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        value={clientId}
                        onChange={(event) => {
                          setClientId(event.target.value);
                          setMatterNotice(null);
                          setMatterError(null);
                        }}
                      >
                        <option value="">Choose a client</option>
                        {clients.map((client) => (
                          <option key={client.id} value={client.id}>
                            {client.name}
                            {client.pan ? ` (${client.pan})` : ""}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="litigation-title">Matter title</Label>
                      <Input
                        id="litigation-title"
                        value={title}
                        onChange={(event) => setTitle(event.target.value)}
                        placeholder="Sample matter title"
                        autoComplete="off"
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="litigation-description">Description</Label>
                      <textarea
                        id="litigation-description"
                        className="flex min-h-20 w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        value={description}
                        onChange={(event) => setDescription(event.target.value)}
                        placeholder="Short details about this matter"
                      />
                    </div>
                    {matterError ? (
                      <Alert variant="destructive">
                        <AlertTitle>Could not add the matter</AlertTitle>
                        <AlertDescription>{matterError}</AlertDescription>
                      </Alert>
                    ) : null}
                    {matterNotice ? (
                      <Alert variant="success">
                        <AlertTitle>Done</AlertTitle>
                        <AlertDescription>{matterNotice}</AlertDescription>
                      </Alert>
                    ) : null}
                    <Button type="submit" disabled={matterMutation.isPending}>
                      {matterMutation.isPending ? "Adding…" : "Add matter"}
                    </Button>
                  </form>
                )}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                Hearings and notes
              </h2>
              <CardDescription>
                Choose a case reference to see its hearing dates and notes, or add
                a new entry.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="space-y-2">
                <Label htmlFor="litigation-case">Case reference</Label>
                <Input
                  id="litigation-case"
                  value={caseUid}
                  onChange={(event) => {
                    setCaseUid(event.target.value);
                    setHearingNotice(null);
                    setHearingError(null);
                    setNoteNotice(null);
                    setNoteError(null);
                  }}
                  placeholder="Choose or type a case reference"
                  list="litigation-case-options"
                  autoComplete="off"
                />
                <datalist id="litigation-case-options">
                  {caseOptions.map((option) => (
                    <option key={option} value={option} />
                  ))}
                </datalist>
                {caseOptions.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No cases with hearings or notes are saved yet.
                  </p>
                ) : null}
              </div>

              {selectedCase ? (
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="space-y-2 rounded-md border p-4">
                    <h3 className="text-sm font-semibold">Hearings</h3>
                    {selectedHearings.length === 0 ? (
                      <p className="text-sm text-muted-foreground">
                        No hearings recorded for this case yet.
                      </p>
                    ) : (
                      <ul className="list-disc space-y-1 pl-5 text-sm">
                        {selectedHearings.map((entry, index) => (
                          <li key={`${entry}-${index}`}>{entry}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <div className="space-y-2 rounded-md border p-4">
                    <h3 className="text-sm font-semibold">History and notes</h3>
                    {selectedHistory.length === 0 ? (
                      <p className="text-sm text-muted-foreground">
                        No notes or history for this case yet.
                      </p>
                    ) : (
                      <ul className="space-y-2 text-sm">
                        {selectedHistory.map((entry, index) => (
                          <li key={`${entry.ts}-${index}`}>
                            <div className="flex flex-wrap items-center gap-2">
                              <Badge variant="secondary">{entry.action}</Badge>
                              <span className="text-xs text-muted-foreground">
                                {entry.ts}
                              </span>
                            </div>
                            <p>{entry.label}</p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  Enter a case reference to see its hearings and notes.
                </p>
              )}

              <div className="grid gap-4 md:grid-cols-2">
                <form
                  className="space-y-3 rounded-md border p-4"
                  onSubmit={submitHearing}
                  noValidate
                >
                  <h3 className="text-sm font-semibold">Add a hearing</h3>
                  <div className="space-y-2">
                    <Label htmlFor="litigation-hearing-date">Hearing date</Label>
                    <Input
                      id="litigation-hearing-date"
                      value={dateLabel}
                      onChange={(event) => setDateLabel(event.target.value)}
                      placeholder="DD-Mon-YYYY, for example 10-Jan-2026"
                      autoComplete="off"
                    />
                  </div>
                  {hearingError ? (
                    <Alert variant="destructive">
                      <AlertTitle>Could not add the hearing</AlertTitle>
                      <AlertDescription>{hearingError}</AlertDescription>
                    </Alert>
                  ) : null}
                  {hearingNotice ? (
                    <Alert variant="success">
                      <AlertTitle>Done</AlertTitle>
                      <AlertDescription>{hearingNotice}</AlertDescription>
                    </Alert>
                  ) : null}
                  <Button type="submit" disabled={hearingMutation.isPending}>
                    {hearingMutation.isPending ? "Adding…" : "Add hearing"}
                  </Button>
                </form>

                <form
                  className="space-y-3 rounded-md border p-4"
                  onSubmit={submitNote}
                  noValidate
                >
                  <h3 className="text-sm font-semibold">Add a note</h3>
                  <div className="space-y-2">
                    <Label htmlFor="litigation-note">Note</Label>
                    <textarea
                      id="litigation-note"
                      className="flex min-h-20 w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                      placeholder="Write a note about this case"
                    />
                  </div>
                  {noteError ? (
                    <Alert variant="destructive">
                      <AlertTitle>Could not add the note</AlertTitle>
                      <AlertDescription>{noteError}</AlertDescription>
                    </Alert>
                  ) : null}
                  {noteNotice ? (
                    <Alert variant="success">
                      <AlertTitle>Done</AlertTitle>
                      <AlertDescription>{noteNotice}</AlertDescription>
                    </Alert>
                  ) : null}
                  <Button type="submit" disabled={noteMutation.isPending}>
                    {noteMutation.isPending ? "Adding…" : "Add note"}
                  </Button>
                </form>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
