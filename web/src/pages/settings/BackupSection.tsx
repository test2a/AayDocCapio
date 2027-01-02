import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  FolderOpen,
  Play,
  RotateCcw,
  Save,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import type {
  BackupPurgePlan,
  BackupRestorePlan,
  BackupRestoreResult,
  SettingsBackup,
} from "@/types";
import {
  CheckboxField,
  Feedback,
  NumberField,
  formatBytes,
  formatStamp,
  useSettingsMutation,
} from "./shared";

const FREQUENCY_LABELS: Record<string, string> = {
  manual: "Manual only",
  daily: "Daily",
  weekly: "Weekly",
  every_n_days: "Every N days",
  every_n_hours: "Every N hours",
};

const RESULT_LABELS: Record<string, string> = {
  ok: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
  skipped: "Skipped",
};

export function BackupSection({ backup }: { backup: SettingsBackup }) {
  const [destination, setDestination] = useState("");
  const [enabled, setEnabled] = useState(backup.enabled);
  const [frequency, setFrequency] = useState(backup.frequency);
  const [runTime, setRunTime] = useState(backup.run_time);
  const [weekdays, setWeekdays] = useState<number[]>(backup.weekdays);
  const [everyNDays, setEveryNDays] = useState(backup.every_n_days);
  const [everyNHours, setEveryNHours] = useState(backup.every_n_hours);
  const [fullEveryN, setFullEveryN] = useState(backup.full_every_n);
  const [fullEveryDays, setFullEveryDays] = useState(backup.full_every_days);
  const [maxSizeMb, setMaxSizeMb] = useState(backup.max_size_mb);
  const [keepChains, setKeepChains] = useState(backup.keep_chains);
  const [maxAgeDays, setMaxAgeDays] = useState(backup.max_age_days);
  const [includeDocuments, setIncludeDocuments] = useState(
    backup.include_documents,
  );
  const [includeLogs, setIncludeLogs] = useState(backup.include_logs);
  const [includeDeleted, setIncludeDeleted] = useState(
    backup.include_deleted_clients,
  );
  const [encryptionEnabled, setEncryptionEnabled] = useState(
    backup.encryption_enabled,
  );
  const [notify, setNotify] = useState(backup.notify);
  const [catchUpMissed, setCatchUpMissed] = useState(backup.catch_up_missed);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [folderFeedback, setFolderFeedback] = useState<string | null>(null);
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);
  const [purgePlan, setPurgePlan] = useState<BackupPurgePlan | null>(null);
  const [restoreDestination, setRestoreDestination] = useState("");
  const [restoreScope, setRestoreScope] = useState("all");
  const [selectedSnapshotId, setSelectedSnapshotId] = useState("");
  const [removeExtraFiles, setRemoveExtraFiles] = useState(false);
  const [restorePlan, setRestorePlan] = useState<BackupRestorePlan | null>(null);
  const [restoreResult, setRestoreResult] =
    useState<BackupRestoreResult | null>(null);
  const queryClient = useQueryClient();

  useEffect(() => {
    setEnabled(backup.enabled);
    setFrequency(backup.frequency);
    setRunTime(backup.run_time);
    setWeekdays(backup.weekdays);
    setEveryNDays(backup.every_n_days);
    setEveryNHours(backup.every_n_hours);
    setFullEveryN(backup.full_every_n);
    setFullEveryDays(backup.full_every_days);
    setMaxSizeMb(backup.max_size_mb);
    setKeepChains(backup.keep_chains);
    setMaxAgeDays(backup.max_age_days);
    setIncludeDocuments(backup.include_documents);
    setIncludeLogs(backup.include_logs);
    setIncludeDeleted(backup.include_deleted_clients);
    setEncryptionEnabled(backup.encryption_enabled);
    setNotify(backup.notify);
    setCatchUpMissed(backup.catch_up_missed);
  }, [backup]);

  const saveMutation = useSettingsMutation(
    (body: Record<string, unknown>) => api.updateSettingsBackup(body),
  );
  const clearMutation = useSettingsMutation(
    (body: Record<string, unknown>) => api.updateSettingsBackup(body),
  );
  const runMutation = useSettingsMutation(
    (forcedFull: boolean) => api.runBackup(forcedFull),
    [],
  );
  const verifyMutation = useMutation({
    mutationFn: () => api.verifyBackup(),
  });
  const purgePreviewMutation = useMutation({
    mutationFn: () => api.previewBackupPurge(),
    onSuccess: (data) => setPurgePlan(data),
  });
  const purgeApplyMutation = useMutation({
    mutationFn: () => api.applyBackupPurge(),
    onSuccess: (data) => {
      setPurgePlan(null);
      setActionFeedback(data.summary);
      void queryClient.invalidateQueries({ queryKey: ["backup-repository"] });
    },
  });
  const repositoryQuery = useQuery({
    queryKey: ["backup-repository", restoreDestination.trim()],
    queryFn: () => api.getBackupRepository(restoreDestination.trim()),
    enabled:
      backup.repository_exists || restoreDestination.trim().length > 0,
    retry: false,
  });
  useEffect(() => {
    const snapshots = repositoryQuery.data?.snapshots ?? [];
    if (snapshots.length === 0) {
      setSelectedSnapshotId("");
      return;
    }
    if (!snapshots.some((item) => item.snapshot_id === selectedSnapshotId)) {
      setSelectedSnapshotId(snapshots[0].snapshot_id);
    }
  }, [repositoryQuery.data, selectedSnapshotId]);
  const planMutation = useMutation({
    mutationFn: () =>
      api.getBackupRestorePlan({
        snapshot_id: selectedSnapshotId,
        scope: restoreScope,
        destination: restoreDestination.trim(),
      }),
    onSuccess: (data) => setRestorePlan(data),
  });
  const restoreMutation = useMutation({
    mutationFn: () =>
      api.restoreBackup({
        snapshot_id: selectedSnapshotId,
        scope: restoreScope,
        destination: restoreDestination.trim(),
        remove_extra_files: removeExtraFiles,
      }),
    onSuccess: (data) => {
      setRestorePlan(null);
      setRestoreResult(data);
      void queryClient.invalidateQueries({ queryKey: ["backup-repository"] });
    },
  });

  function refreshAfterBackup() {
    void queryClient.invalidateQueries({ queryKey: ["backup-repository"] });
  }

  const weekdayLabels = backup.weekday_labels.length
    ? backup.weekday_labels
    : ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Backup</h2>
        <p className="text-sm text-muted-foreground">
          Choose where backups are stored and when scheduled backups run. Run,
          verify, purge and restore backups from this page after reviewing the
          restore plan.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Backup status</CardTitle>
          <CardDescription>
            Scheduled backups run while the desktop app is open. Manual
            backup, verify, purge and restore work here in either mode. An
            encrypted repository cannot back up unattended because the password
            is never stored.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-border/70 bg-background/60 p-3">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">
                Backup folder
              </p>
              <p className="mt-1 flex items-center gap-2 font-medium">
                <FolderOpen className="size-4 text-primary" aria-hidden="true" />
                {backup.destination_configured
                  ? backup.destination_label || "Custom folder configured"
                  : "No backup folder chosen"}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                The full folder path stays on the server.
              </p>
            </div>
            <div className="rounded-lg border border-border/70 bg-background/60 p-3">
              <p className="text-xs uppercase tracking-wide text-muted-foreground">
                Last backup
              </p>
              <p className="mt-1 font-medium">
                {backup.last_result
                  ? RESULT_LABELS[backup.last_result] || backup.last_result
                  : "No backup recorded yet"}
              </p>
              {backup.last_run_at ? (
                <p className="mt-1 text-xs text-muted-foreground">
                  {formatStamp(backup.last_run_at)}
                </p>
              ) : null}
            </div>
          </div>
          {backup.enabled && backup.next_run_at ? (
            <p className="text-xs text-muted-foreground">
              Next scheduled backup: {formatStamp(backup.next_run_at)}
            </p>
          ) : null}
          <div className="rounded-lg border border-border/70 bg-background/60 p-3">
            <p className="text-xs uppercase tracking-wide text-muted-foreground">
              Repository
            </p>
            {backup.repository_exists ? (
              <p className="mt-1 font-medium">
                {formatBytes(backup.used_bytes)} used, {backup.snapshot_count}{" "}
                snapshot(s) in {backup.chain_count} backup set(s)
              </p>
            ) : (
              <p className="mt-1 font-medium">No backup repository yet</p>
            )}
          </div>
          {backup.problems.map((problem) => (
            <Alert key={problem} variant="warning">
              <AlertTitle>Backup repository needs attention</AlertTitle>
              <AlertDescription>{problem}</AlertDescription>
            </Alert>
          ))}
          {backup.warnings.map((warning) => (
            <Alert key={warning} variant="warning">
              <AlertTitle>Backup note</AlertTitle>
              <AlertDescription>{warning}</AlertDescription>
            </Alert>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Archive className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">Backup folder</CardTitle>
          </div>
          <CardDescription>
            Enter a full folder path on the computer running AayDocCapio. The
            path is stored in the vault and never sent back to this browser.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="backup-destination">Change backup folder</Label>
            <Input
              id="backup-destination"
              value={destination}
              onChange={(event) => {
                setDestination(event.target.value);
                setFolderFeedback(null);
              }}
              placeholder="Full folder path on the computer running AayDocCapio"
              spellCheck={false}
              autoComplete="off"
            />
            <p className="text-xs text-muted-foreground">
              The backup repository is created inside this folder. Leave the
              field blank to keep the current folder.
            </p>
          </div>
          <Feedback
            error={clearMutation.isError ? clearMutation.error : undefined}
            success={folderFeedback}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={
                clearMutation.isPending || destination.trim().length === 0
              }
              onClick={() => {
                setFolderFeedback(null);
                clearMutation.mutate(
                  {
                    destination: destination.trim(),
                    enabled,
                  },
                  {
                    onSuccess: () => {
                      setDestination("");
                      setFolderFeedback("Backup folder saved.");
                    },
                  },
                );
              }}
            >
              <FolderOpen aria-hidden="true" />
              Save backup folder
            </Button>
            {backup.destination_configured ? (
              <Button
                type="button"
                variant="outline"
                disabled={clearMutation.isPending}
                onClick={() => {
                  setFolderFeedback(null);
                  clearMutation.mutate(
                    { clear_destination: true, enabled: false },
                    {
                      onSuccess: () => {
                        setDestination("");
                        setEnabled(false);
                        setFeedback("Scheduled backups turned off.");
                        setFolderFeedback(
                          "Backup folder cleared and scheduled backups turned off.",
                        );
                      },
                    },
                  );
                }}
              >
                <Trash2 aria-hidden="true" />
                Clear backup folder
              </Button>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Schedule and limits</CardTitle>
          <CardDescription>
            Choose how often backups run and how many old backup sets to keep.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <CheckboxField
            id="backup-enabled"
            label="Enable scheduled backups"
            description="A backup folder is required before scheduled backups can be enabled."
            checked={enabled}
            onChange={(checked) => {
              setEnabled(checked);
              setFeedback(null);
            }}
          />
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div className="space-y-2">
              <Label htmlFor="backup-frequency">Frequency</Label>
              <Select
                value={frequency}
                onValueChange={(value) => {
                  setFrequency(value);
                  setFeedback(null);
                }}
              >
                <SelectTrigger id="backup-frequency" aria-label="Backup frequency">
                  <SelectValue placeholder="Choose frequency" />
                </SelectTrigger>
                <SelectContent>
                  {backup.frequencies.map((item) => (
                    <SelectItem key={item} value={item}>
                      {FREQUENCY_LABELS[item] || item}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="backup-run-time">Run at</Label>
              <input
                id="backup-run-time"
                type="time"
                value={runTime}
                onChange={(event) => {
                  setRunTime(event.target.value);
                  setFeedback(null);
                }}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
            <NumberField
              id="backup-every-n-days"
              label="Every N days"
              value={everyNDays}
              min={1}
              max={365}
              onChange={(value) => {
                setEveryNDays(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="backup-every-n-hours"
              label="Every N hours"
              value={everyNHours}
              min={1}
              max={168}
              onChange={(value) => {
                setEveryNHours(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="backup-full-every-n"
              label="Full backup every N backups"
              value={fullEveryN}
              min={1}
              max={365}
              onChange={(value) => {
                setFullEveryN(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="backup-full-every-days"
              label="Full backup every N days"
              value={fullEveryDays}
              min={1}
              max={3650}
              onChange={(value) => {
                setFullEveryDays(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="backup-max-size"
              label="Maximum repository size (MB)"
              value={maxSizeMb}
              min={100}
              step={100}
              onChange={(value) => {
                setMaxSizeMb(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="backup-keep-chains"
              label="Keep last N backup sets"
              value={keepChains}
              min={1}
              max={1000}
              onChange={(value) => {
                setKeepChains(value);
                setFeedback(null);
              }}
            />
            <NumberField
              id="backup-max-age"
              label="Delete sets older than N days"
              value={maxAgeDays}
              min={1}
              max={36500}
              onChange={(value) => {
                setMaxAgeDays(value);
                setFeedback(null);
              }}
            />
          </div>
          <div className="space-y-2">
            <p className="text-sm font-medium">Active days (weekly backups)</p>
            <div className="flex flex-wrap gap-2">
              {weekdayLabels.map((label, index) => {
                const checked = weekdays.includes(index);
                return (
                  <label
                    key={`${label}-${index}`}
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
                        setWeekdays((previous) => {
                          const next = event.target.checked
                            ? [...new Set([...previous, index])]
                            : previous.filter((value) => value !== index);
                          return next.sort((a, b) => a - b);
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
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">What to include</CardTitle>
          <CardDescription>
            Choose what goes into each backup and how backup runs behave.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <CheckboxField
              id="backup-include-documents"
              label="Include downloaded documents"
              checked={includeDocuments}
              onChange={(checked) => {
                setIncludeDocuments(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="backup-include-logs"
              label="Include diagnostic logs"
              description="App log, startup log and debug captures."
              checked={includeLogs}
              onChange={(checked) => {
                setIncludeLogs(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="backup-include-deleted"
              label="Include folders of clients no longer in the vault"
              checked={includeDeleted}
              onChange={(checked) => {
                setIncludeDeleted(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="backup-encryption"
              label="Password-protect backups (password is never saved)"
              checked={encryptionEnabled}
              onChange={(checked) => {
                setEncryptionEnabled(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="backup-notify"
              label="Show a message when a backup succeeds or fails"
              checked={notify}
              onChange={(checked) => {
                setNotify(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="backup-catch-up"
              label="Run a missed backup on next launch"
              checked={catchUpMissed}
              onChange={(checked) => {
                setCatchUpMissed(checked);
                setFeedback(null);
              }}
            />
          </div>
          {backup.extra_includes_count > 0 || backup.extra_excludes_count > 0 ? (
            <p className="text-xs text-muted-foreground">
              Extra include/exclude rules are saved:{" "}
              {backup.extra_includes_count} include,{" "}
              {backup.extra_excludes_count} exclude.
            </p>
          ) : null}
          <Feedback
            error={saveMutation.isError ? saveMutation.error : undefined}
            success={feedback}
          />
          <Button
            type="button"
            disabled={saveMutation.isPending}
            onClick={() => {
              const body: Record<string, unknown> = {
                enabled,
                frequency,
                run_time: runTime,
                weekdays,
                every_n_days: everyNDays,
                every_n_hours: everyNHours,
                full_every_n: fullEveryN,
                full_every_days: fullEveryDays,
                max_size_mb: maxSizeMb,
                keep_chains: keepChains,
                max_age_days: maxAgeDays,
                include_documents: includeDocuments,
                include_logs: includeLogs,
                include_deleted_clients: includeDeleted,
                encryption_enabled: encryptionEnabled,
                notify,
                catch_up_missed: catchUpMissed,
              };
              if (destination.trim()) body.destination = destination.trim();
              setFeedback(null);
              saveMutation.mutate(body, {
                onSuccess: () => {
                  setDestination("");
                  setFeedback("Backup settings saved.");
                },
              });
            }}
          >
            <Save aria-hidden="true" />
            {saveMutation.isPending ? "Saving..." : "Save backup settings"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Play className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">Run and maintain backups</CardTitle>
          </div>
          <CardDescription>
            Run a backup now, verify the newest archive, or review and remove
            old backup sets. Backup and restore wait for active download jobs
            to finish.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {backup.encryption_enabled ? (
            <Alert variant="warning">
              <AlertTitle>Encrypted repository</AlertTitle>
              <AlertDescription>
                Running an encrypted backup needs the password in the desktop
                app and is blocked here. You can still verify or purge existing
                backups.
              </AlertDescription>
            </Alert>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={
                !backup.destination_configured ||
                backup.encryption_enabled ||
                runMutation.isPending
              }
              onClick={() => {
                setActionFeedback(null);
                runMutation.mutate(false, {
                  onSuccess: (data) => {
                    setActionFeedback(
                      data.backup_result?.message || "Backup finished.",
                    );
                    refreshAfterBackup();
                  },
                });
              }}
            >
              <Play aria-hidden="true" />
              {runMutation.isPending ? "Backing up..." : "Run backup now"}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={
                !backup.destination_configured ||
                backup.encryption_enabled ||
                runMutation.isPending
              }
              onClick={() => {
                setActionFeedback(null);
                runMutation.mutate(true, {
                  onSuccess: (data) => {
                    setActionFeedback(
                      data.backup_result?.message || "Full backup finished.",
                    );
                    refreshAfterBackup();
                  },
                });
              }}
            >
              <Archive aria-hidden="true" />
              {runMutation.isPending ? "Backing up..." : "Run full backup"}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={
                !backup.destination_configured || verifyMutation.isPending
              }
              onClick={() => {
                setActionFeedback(null);
                verifyMutation.mutate(undefined, {
                  onSuccess: (data) =>
                    setActionFeedback(
                      `${data.ok ? "Verification passed" : "Verification failed"}: ${data.summary}`,
                    ),
                });
              }}
            >
              <ShieldCheck aria-hidden="true" />
              {verifyMutation.isPending ? "Verifying..." : "Verify latest backup"}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={
                !backup.destination_configured ||
                purgePreviewMutation.isPending
              }
              onClick={() => {
                setActionFeedback(null);
                purgePreviewMutation.mutate();
              }}
            >
              <Trash2 aria-hidden="true" />
              {purgePreviewMutation.isPending
                ? "Checking..."
                : "Preview old backups to purge"}
            </Button>
          </div>
          {actionFeedback ? <Feedback success={actionFeedback} /> : null}
          {runMutation.isError ? (
            <Feedback
              error={runMutation.error}
              errorTitle="Could not run the backup"
            />
          ) : null}
          {verifyMutation.isError ? (
            <Feedback
              error={verifyMutation.error}
              errorTitle="Could not verify the backup"
            />
          ) : null}
          {purgePreviewMutation.isError ? (
            <Feedback
              error={purgePreviewMutation.error}
              errorTitle="Could not check old backups"
            />
          ) : null}
          {purgeApplyMutation.isError ? (
            <Feedback
              error={purgeApplyMutation.error}
              errorTitle="Could not purge old backups"
            />
          ) : null}
          {purgePlan ? (
            <div className="space-y-3 rounded-lg border border-border/70 bg-background/60 p-3 text-sm">
              <p className="font-medium">Purge preview</p>
              <p className="text-muted-foreground">{purgePlan.summary}</p>
              {purgePlan.delete_snapshot_ids.length > 0 ? (
                <p className="text-xs text-muted-foreground">
                  Backup sets to remove: {purgePlan.delete_chain_ids.length}.
                  Snapshots to remove: {purgePlan.delete_snapshot_ids.length}.
                  Space freed: {formatBytes(purgePlan.freed_bytes)}.
                </p>
              ) : null}
              {purgePlan.warnings.map((warning) => (
                <Alert key={warning} variant="warning">
                  <AlertDescription>{warning}</AlertDescription>
                </Alert>
              ))}
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  disabled={
                    purgePlan.is_empty || purgeApplyMutation.isPending
                  }
                  onClick={() => purgeApplyMutation.mutate()}
                >
                  <Trash2 aria-hidden="true" />
                  {purgeApplyMutation.isPending
                    ? "Removing..."
                    : "Remove old backups"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setPurgePlan(null)}
                >
                  Close preview
                </Button>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <RotateCcw className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">Restore from a backup</CardTitle>
          </div>
          <CardDescription>
            Restore settings, downloaded documents or everything from a backup
            folder. A safety backup of the current data is taken first, and the
            server should be restarted afterwards.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="restore-destination">Backup folder</Label>
              <Input
                id="restore-destination"
                value={restoreDestination}
                onChange={(event) => {
                  setRestoreDestination(event.target.value);
                  setRestorePlan(null);
                }}
                placeholder={
                  backup.destination_configured
                    ? "Uses the configured backup folder when blank"
                    : "Full folder path on the server"
                }
                spellCheck={false}
                autoComplete="off"
              />
              <p className="text-xs text-muted-foreground">
                Enter another folder on the server to restore from it, or leave
                blank for the configured backup folder.
              </p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="restore-scope">What to restore</Label>
              <Select
                value={restoreScope}
                onValueChange={(value) => {
                  setRestoreScope(value);
                  setRestorePlan(null);
                }}
              >
                <SelectTrigger id="restore-scope" aria-label="What to restore">
                  <SelectValue placeholder="Choose what to restore" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">Settings and documents</SelectItem>
                  <SelectItem value="settings">Settings only</SelectItem>
                  <SelectItem value="documents">Downloaded documents only</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
          {repositoryQuery.isPending ? (
            <p className="text-sm text-muted-foreground">Loading backups...</p>
          ) : repositoryQuery.isError ? (
            <Feedback
              error={repositoryQuery.error}
              errorTitle="Could not read the backup folder"
            />
          ) : repositoryQuery.data?.snapshots.length ? (
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="restore-snapshot">Snapshot</Label>
                <Select
                  value={selectedSnapshotId}
                  onValueChange={(value) => {
                    setSelectedSnapshotId(value);
                    setRestorePlan(null);
                  }}
                >
                  <SelectTrigger id="restore-snapshot" aria-label="Snapshot">
                    <SelectValue placeholder="Choose a snapshot" />
                  </SelectTrigger>
                  <SelectContent>
                    {repositoryQuery.data.snapshots.map((snapshot) => (
                      <SelectItem
                        key={snapshot.snapshot_id}
                        value={snapshot.snapshot_id}
                      >
                        {snapshot.backup_type === "full"
                          ? "Full"
                          : "Incremental"}{" "}
                        - {formatStamp(snapshot.created_at)} -{" "}
                        {formatBytes(snapshot.size_bytes)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-2">
                <p className="text-sm font-medium">Repository summary</p>
                <p className="text-xs text-muted-foreground">
                  {formatBytes(repositoryQuery.data.used_bytes)} used,{" "}
                  {repositoryQuery.data.snapshot_count} snapshot(s),{" "}
                  {formatBytes(repositoryQuery.data.free_bytes)} free on the
                  backup drive.
                </p>
              </div>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">
              No backups were found in this folder yet.
            </p>
          )}
          {repositoryQuery.data?.problems.map((problem) => (
            <Alert key={problem} variant="warning">
              <AlertDescription>{problem}</AlertDescription>
            </Alert>
          ))}
          <CheckboxField
            id="restore-remove-extra"
            label="Remove files not in the selected snapshot"
            description="Makes the restored folder match the snapshot exactly. Leave off to keep newer files."
            checked={removeExtraFiles}
            onChange={(checked) => {
              setRemoveExtraFiles(checked);
              setRestorePlan(null);
            }}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={!selectedSnapshotId || planMutation.isPending}
              onClick={() => {
                setRestorePlan(null);
                setRestoreResult(null);
                planMutation.mutate();
              }}
            >
              {planMutation.isPending ? "Checking..." : "Preview restore plan"}
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={
                !restorePlan ||
                restorePlan.file_count + restorePlan.deletion_count === 0 ||
                restoreMutation.isPending
              }
              onClick={() => restoreMutation.mutate()}
            >
              <RotateCcw aria-hidden="true" />
              {restoreMutation.isPending
                ? "Restoring..."
                : "Restore selected backup"}
            </Button>
          </div>
          {planMutation.isError ? (
            <Feedback
              error={planMutation.error}
              errorTitle="Could not build the restore plan"
            />
          ) : null}
          {restorePlan ? (
            <div className="space-y-2 rounded-lg border border-border/70 bg-background/60 p-3 text-sm">
              <p className="font-medium">{restorePlan.summary}</p>
              <p className="text-xs text-muted-foreground">
                {formatBytes(restorePlan.total_bytes)} to restore,{" "}
                {restorePlan.conflict_count} file(s) will be replaced
                {restorePlan.deletion_count > 0
                  ? `, ${restorePlan.deletion_count} file(s) may be removed`
                  : ""}
                . A safety backup of the current data is taken first.
              </p>
              {restorePlan.warnings.map((warning) => (
                <Alert key={warning} variant="warning">
                  <AlertDescription>{warning}</AlertDescription>
                </Alert>
              ))}
            </div>
          ) : null}
          {restoreMutation.isError ? (
            <Feedback
              error={restoreMutation.error}
              errorTitle="Restore failed"
            />
          ) : null}
          {restoreResult ? (
            <Alert variant={restoreResult.ok ? "success" : "warning"}>
              <AlertTitle>
                {restoreResult.ok ? "Restore complete" : "Restore not applied"}
              </AlertTitle>
              <AlertDescription>
                {restoreResult.message} Restart the server to use restored
                settings.{" "}
                {restoreResult.restored_files > 0
                  ? `${restoreResult.restored_files} file(s) restored.`
                  : ""}
              </AlertDescription>
            </Alert>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
