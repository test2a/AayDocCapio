import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, Save } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import { queryKeys, useClients } from "@/lib/hooks";
import type { SettingsEproc, SettingsGroup } from "@/types";
import {
  CheckboxField,
  Feedback,
  NumberField,
  formatStamp,
  useSettingsMutation,
} from "./shared";

const DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function EprocSection({
  eproc,
  groups,
}: {
  eproc: SettingsEproc;
  groups: SettingsGroup[];
}) {
  const clientsQuery = useClients();
  const [enabled, setEnabled] = useState(eproc.enabled);
  const [runTime, setRunTime] = useState(eproc.run_time);
  const [activeDays, setActiveDays] = useState<number[]>(eproc.active_days);
  const [scope, setScope] = useState(eproc.scope);
  const [scopeGroups, setScopeGroups] = useState<string[]>(eproc.scope_groups);
  const [scopePans, setScopePans] = useState<string[]>(eproc.scope_pans);
  const [distribution, setDistribution] = useState(eproc.distribution);
  const [distributeDays, setDistributeDays] = useState(eproc.distribute_days);
  const [splitBoundary, setSplitBoundary] = useState(eproc.split_boundary);
  const [alternateCases, setAlternateCases] = useState(eproc.alternate_cases);
  const [clientsPerDay, setClientsPerDay] = useState(eproc.clients_per_day);
  const [clientCooldown, setClientCooldown] = useState(eproc.client_cooldown_sec);
  const [docCooldown, setDocCooldown] = useState(eproc.doc_cooldown_sec);
  const [jitter, setJitter] = useState(eproc.jitter_sec);
  const [runBudget, setRunBudget] = useState(eproc.run_budget_min);
  const [backoff, setBackoff] = useState(eproc.backoff_min);
  const [onBackoffAction, setOnBackoffAction] = useState(eproc.on_backoff_action);
  const [timeoutRetries, setTimeoutRetries] = useState(eproc.timeout_retries);
  const [stopKeepsRemainder, setStopKeepsRemainder] = useState(
    eproc.stop_keeps_remainder,
  );
  const [fetchIncomeTax, setFetchIncomeTax] = useState(eproc.fetch_income_tax);
  const [fetchGst, setFetchGst] = useState(eproc.fetch_gst);
  const [fetchItat, setFetchItat] = useState(eproc.fetch_itat);
  const [fetchGstat, setFetchGstat] = useState(eproc.fetch_gstat);
  const [fetchCestat, setFetchCestat] = useState(eproc.fetch_cestat);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [warningsFeedback, setWarningsFeedback] = useState<string | null>(null);

  useEffect(() => {
    setEnabled(eproc.enabled);
    setRunTime(eproc.run_time);
    setActiveDays(eproc.active_days);
    setScope(eproc.scope);
    setScopeGroups(eproc.scope_groups);
    setScopePans(eproc.scope_pans);
    setDistribution(eproc.distribution);
    setDistributeDays(eproc.distribute_days);
    setSplitBoundary(eproc.split_boundary);
    setAlternateCases(eproc.alternate_cases);
    setClientsPerDay(eproc.clients_per_day);
    setClientCooldown(eproc.client_cooldown_sec);
    setDocCooldown(eproc.doc_cooldown_sec);
    setJitter(eproc.jitter_sec);
    setRunBudget(eproc.run_budget_min);
    setBackoff(eproc.backoff_min);
    setOnBackoffAction(eproc.on_backoff_action);
    setTimeoutRetries(eproc.timeout_retries);
    setStopKeepsRemainder(eproc.stop_keeps_remainder);
    setFetchIncomeTax(eproc.fetch_income_tax);
    setFetchGst(eproc.fetch_gst);
    setFetchItat(eproc.fetch_itat);
    setFetchGstat(eproc.fetch_gstat);
    setFetchCestat(eproc.fetch_cestat);
  }, [eproc]);

  const mutation = useSettingsMutation(
    (body: Record<string, unknown>) => api.updateSettingsEproc(body),
    [queryKeys.overview],
  );
  const warningsMutation = useSettingsMutation(
    () => api.clearEprocWarnings(),
    [queryKeys.clients, queryKeys.wrongCredentials],
  );

  const clientOptions = useMemo(
    () =>
      (clientsQuery.data?.clients ?? [])
        .map((client) => {
          const key = client.pan
            ? client.pan
            : client.gst_username
              ? `GST:${client.gst_username.toUpperCase()}`
              : "";
          return { key, label: client.name, detail: key };
        })
        .filter((item) => item.key),
    [clientsQuery.data],
  );

  const summaryEntries = Object.entries(eproc.last_run_summary || {}).filter(
    ([, value]) => typeof value === "number" && value > 0,
  );

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">
          e-Proceedings auto-fetch
        </h2>
        <p className="text-sm text-muted-foreground">
          Schedule automatic collection of e-Proceedings notices and tribunal
          updates. Clients whose portal password changed are skipped until the
          password is updated.
        </p>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <CardTitle className="text-base">Auto-fetch status</CardTitle>
              <CardDescription>
                Current schedule and the result of the last automatic run.
              </CardDescription>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button asChild variant="outline">
                <Link to="/clients/wrong-credentials">
                  View wrong credentials
                </Link>
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={warningsMutation.isPending}
                onClick={() => {
                  setWarningsFeedback(null);
                  warningsMutation.mutate(undefined, {
                    onSuccess: () =>
                      setWarningsFeedback(
                        "Password warnings cleared from all clients.",
                      ),
                  });
                }}
              >
                <RefreshCw aria-hidden="true" />
                Clear password warnings
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-border/70 bg-background/60 p-3">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">
                Next run
              </p>
              <p className="mt-1 font-medium">
                {eproc.enabled
                  ? eproc.next_run_at
                    ? formatStamp(eproc.next_run_at)
                    : "Will be scheduled on save"
                  : "Auto-fetch is off"}
              </p>
            </div>
            <div className="rounded-lg border border-border/70 bg-background/60 p-3">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">
                Last run
              </p>
              <p className="mt-1 font-medium">
                {eproc.last_run_finished
                  ? formatStamp(eproc.last_run_finished)
                  : "No automatic run recorded yet"}
              </p>
            </div>
          </div>
          {eproc.backoff_until ? (
            <Alert variant="warning">
              <AlertTitle>Backing off after a portal problem</AlertTitle>
              <AlertDescription>
                The next attempt waits until {formatStamp(eproc.backoff_until)}.
              </AlertDescription>
            </Alert>
          ) : null}
          {eproc.queue_remaining.length > 0 ? (
            <p className="text-xs text-muted-foreground">
              {eproc.queue_remaining.length} client(s) remain in the saved
              queue.
            </p>
          ) : null}
          {summaryEntries.length > 0 ? (
            <p className="text-xs text-muted-foreground">
              Last run counts:{" "}
              {summaryEntries
                .map(([key, value]) => `${key.replace(/_/g, " ")}: ${value}`)
                .join(", ")}
              .
            </p>
          ) : null}
          <Feedback
            error={warningsMutation.isError ? warningsMutation.error : undefined}
            success={warningsFeedback}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Schedule</CardTitle>
          <CardDescription>
            Choose when the automatic run starts and which days it may run.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <CheckboxField
            id="eproc-enabled"
            label="Enable scheduled e-Proceedings auto-fetch"
            description="When off, nothing runs automatically. Manual collection using the desktop app remains available."
            checked={enabled}
            onChange={(checked) => {
              setEnabled(checked);
              setFeedback(null);
            }}
          />
          <div className="grid gap-4 sm:grid-cols-[180px_1fr] sm:items-start">
            <div className="space-y-2">
              <Label htmlFor="eproc-run-time">Run at</Label>
              <input
                id="eproc-run-time"
                type="time"
                value={runTime}
                onChange={(event) => {
                  setRunTime(event.target.value);
                  setFeedback(null);
                }}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
            <div className="space-y-2">
              <p className="text-sm font-medium">Active days</p>
              <div className="flex flex-wrap gap-2">
                {DAY_LABELS.map((label, index) => {
                  const checked = activeDays.includes(index);
                  return (
                    <label
                      key={label}
                      className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-1.5 text-sm transition-colors ${
                        checked
                          ? "border-primary bg-primary/10"
                          : "border-border/70 bg-background/60 hover:border-primary/40"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(event) => {
                          setActiveDays((previous) => {
                            if (event.target.checked) {
                              return [...new Set([...previous, index])].sort(
                                (a, b) => a - b,
                              );
                            }
                            return previous.filter((day) => day !== index);
                          });
                          setFeedback(null);
                        }}
                        className="size-4 accent-[hsl(var(--primary))]"
                      />
                      {label}
                    </label>
                  );
                })}
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Clients and order</CardTitle>
          <CardDescription>
            Pick which clients are in scope and how the work is spread across
            runs.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="eproc-scope">Clients to sync</Label>
              <Select
                value={scope}
                onValueChange={(value) => {
                  setScope(value as "all" | "group" | "pan");
                  setFeedback(null);
                }}
              >
                <SelectTrigger id="eproc-scope" aria-label="Clients to sync">
                  <SelectValue placeholder="Choose clients" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All clients</SelectItem>
                  <SelectItem value="group">Selected group</SelectItem>
                  <SelectItem value="pan">Selected clients</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="eproc-distribution">Distribution</Label>
              <Select
                value={distribution}
                onValueChange={(value) => {
                  setDistribution(value as "every_day" | "distribute");
                  setFeedback(null);
                }}
              >
                <SelectTrigger id="eproc-distribution" aria-label="Distribution">
                  <SelectValue placeholder="Choose distribution" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="every_day">Every active day</SelectItem>
                  <SelectItem value="distribute">Spread across days</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          {scope === "group" ? (
            <div className="space-y-2">
              <p className="text-sm font-medium">Groups to sync</p>
              {groups.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No groups exist yet. Add a group under Years and groups first.
                </p>
              ) : (
                <div className="grid gap-2 sm:grid-cols-2">
                  {groups.map((group, index) => (
                    <CheckboxField
                      key={group.name}
                      id={`eproc-group-${index}`}
                      label={group.name}
                      description={`${group.client_count} client(s)`}
                      className="p-2"
                      checked={scopeGroups.includes(group.name)}
                      onChange={(checked) => {
                        setScopeGroups((previous) =>
                          checked
                            ? [...new Set([...previous, group.name])]
                            : previous.filter((name) => name !== group.name),
                        );
                        setFeedback(null);
                      }}
                    />
                  ))}
                </div>
              )}
            </div>
          ) : null}

          {scope === "pan" ? (
            <div className="space-y-2">
              <p className="text-sm font-medium">Clients to sync</p>
              {clientsQuery.isPending ? (
                <p className="text-xs text-muted-foreground">Loading clients...</p>
              ) : clientOptions.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No clients with a portal login were found.
                </p>
              ) : (
                <div className="max-h-56 grid gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
                  {clientOptions.map((client, index) => (
                    <CheckboxField
                      key={`${client.key}-${index}`}
                      id={`eproc-client-${index}`}
                      label={client.label}
                      description={<span className="font-mono">{client.detail}</span>}
                      className="p-2"
                      checked={scopePans.includes(client.key)}
                      onChange={(checked) => {
                        setScopePans((previous) =>
                          checked
                            ? [...new Set([...previous, client.key])]
                            : previous.filter((key) => key !== client.key),
                        );
                        setFeedback(null);
                      }}
                    />
                  ))}
                </div>
              )}
            </div>
          ) : null}

          {distribution === "distribute" ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="eproc-distribute-days">Spread across</Label>
                <Select
                  value={String(distributeDays)}
                  onValueChange={(value) => {
                    setDistributeDays(Number(value));
                    setFeedback(null);
                  }}
                >
                  <SelectTrigger
                    id="eproc-distribute-days"
                    aria-label="Spread across days"
                  >
                    <SelectValue placeholder="Choose days" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="1">1 day (every active day)</SelectItem>
                    <SelectItem value="2">2 days</SelectItem>
                    <SelectItem value="3">3 days</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="eproc-split-boundary">Split by</Label>
                <Select
                  value={splitBoundary}
                  onValueChange={(value) => {
                    setSplitBoundary(value as "client_count" | "group");
                    setFeedback(null);
                  }}
                >
                  <SelectTrigger id="eproc-split-boundary" aria-label="Split by">
                    <SelectValue placeholder="Choose split" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="client_count">
                      Number of clients (balanced)
                    </SelectItem>
                    <SelectItem value="group">Whole groups per day</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
          ) : null}

          <div className="grid gap-4 sm:grid-cols-2">
            <NumberField
              id="eproc-clients-per-day"
              label="Clients per day"
              value={clientsPerDay}
              min={1}
              max={500}
              onChange={(value) => {
                setClientsPerDay(value);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="eproc-alternate-cases"
              label="Alternate cases between runs"
              description="Rotate through cases so one large matter does not fill every run."
              checked={alternateCases}
              onChange={(checked) => {
                setAlternateCases(checked);
                setFeedback(null);
              }}
            />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Pacing and recovery</CardTitle>
          <CardDescription>
            Delay between requests, run limits and what happens after a portal
            problem. Values are in seconds unless a unit is shown.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <NumberField
              id="eproc-client-cooldown"
              label="Client cooldown (seconds)"
              value={clientCooldown}
              min={0}
              max={86400}
              onChange={(value) => {
                setClientCooldown(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="eproc-doc-cooldown"
              label="Document cooldown (seconds)"
              value={docCooldown}
              min={0}
              max={3600}
              onChange={(value) => {
                setDocCooldown(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="eproc-jitter"
              label="Random jitter (seconds)"
              value={jitter}
              min={0}
              max={600}
              onChange={(value) => {
                setJitter(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="eproc-run-budget"
              label="Run budget (minutes)"
              value={runBudget}
              min={1}
              max={1440}
              onChange={(value) => {
                setRunBudget(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="eproc-backoff"
              label="Backoff (minutes)"
              value={backoff}
              min={1}
              max={1440}
              onChange={(value) => {
                setBackoff(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="eproc-timeout-retries"
              label="Timeout retries"
              value={timeoutRetries}
              min={0}
              max={5}
              onChange={(value) => {
                setTimeoutRetries(value);
                setFeedback(null);
              }}
            />
            <div className="space-y-2">
              <Label htmlFor="eproc-backoff-action">After backoff</Label>
              <Select
                value={onBackoffAction}
                onValueChange={(value) => {
                  setOnBackoffAction(
                    value as "resume_same_evening" | "next_day",
                  );
                  setFeedback(null);
                }}
              >
                <SelectTrigger id="eproc-backoff-action" aria-label="After backoff">
                  <SelectValue placeholder="Choose action" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="resume_same_evening">
                    Resume the same evening
                  </SelectItem>
                  <SelectItem value="next_day">Wait for the next day</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <CheckboxField
              id="eproc-stop-keeps-remainder"
              label="Stopping a run keeps the remainder queued"
              description="Turn off to clear the remaining queue when a run is stopped."
              checked={stopKeepsRemainder}
              onChange={(checked) => {
                setStopKeepsRemainder(checked);
                setFeedback(null);
              }}
            />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Modules</CardTitle>
          <CardDescription>
            Choose which sources the automatic run may collect.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <CheckboxField
              id="eproc-fetch-it"
              label="Income Tax e-Proceedings"
              checked={fetchIncomeTax}
              onChange={(checked) => {
                setFetchIncomeTax(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="eproc-fetch-gst"
              label="GST notices and orders"
              checked={fetchGst}
              onChange={(checked) => {
                setFetchGst(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="eproc-fetch-itat"
              label="ITAT cases"
              checked={fetchItat}
              onChange={(checked) => {
                setFetchItat(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="eproc-fetch-gstat"
              label="GSTAT cases"
              checked={fetchGstat}
              onChange={(checked) => {
                setFetchGstat(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="eproc-fetch-cestat"
              label="CESTAT cases"
              checked={fetchCestat}
              onChange={(checked) => {
                setFetchCestat(checked);
                setFeedback(null);
              }}
            />
          </div>
          <Feedback
            error={mutation.isError ? mutation.error : undefined}
            success={feedback}
          />
          <Button
            type="button"
            disabled={mutation.isPending}
            onClick={() => {
              setFeedback(null);
              mutation.mutate(
                {
                  enabled,
                  run_time: runTime,
                  active_days: activeDays,
                  scope,
                  scope_groups: scopeGroups,
                  scope_pans: scopePans,
                  distribution,
                  distribute_days: distributeDays,
                  split_boundary: splitBoundary,
                  alternate_cases: alternateCases,
                  clients_per_day: clientsPerDay,
                  client_cooldown_sec: clientCooldown,
                  doc_cooldown_sec: docCooldown,
                  jitter_sec: jitter,
                  run_budget_min: runBudget,
                  backoff_min: backoff,
                  on_backoff_action: onBackoffAction,
                  timeout_retries: timeoutRetries,
                  stop_keeps_remainder: stopKeepsRemainder,
                  fetch_income_tax: fetchIncomeTax,
                  fetch_gst: fetchGst,
                  fetch_itat: fetchItat,
                  fetch_gstat: fetchGstat,
                  fetch_cestat: fetchCestat,
                },
                {
                  onSuccess: () => setFeedback("Auto-fetch settings saved."),
                },
              );
            }}
          >
            <Save aria-hidden="true" />
            {mutation.isPending ? "Saving..." : "Save auto-fetch settings"}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
