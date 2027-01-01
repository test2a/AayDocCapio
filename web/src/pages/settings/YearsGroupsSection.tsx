import { useEffect, useMemo, useState } from "react";
import { Check, Pencil, Plus, Save, Trash2, X } from "lucide-react";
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
import { api } from "@/lib/api";
import { queryKeys } from "@/lib/hooks";
import type { SettingsGroup, SettingsYearEntry } from "@/types";
import { CheckboxField, Feedback, useSettingsMutation } from "./shared";

function autoFy(yearType: "AY" | "TY", yearValue: string): string {
  const match = /^(\d{4})-(\d{2}|\d{4})$/.exec(yearValue.trim());
  if (!match) return "";
  const start = Number.parseInt(match[1], 10);
  const suffix = match[2];
  const end =
    suffix.length === 2 ? Number(`${String(start).slice(0, 2)}${suffix}`) : Number(suffix);
  if (!Number.isFinite(end)) return "";
  const fyStart = yearType === "AY" ? start - 1 : start;
  const fyEnd = yearType === "AY" ? end - 1 : end;
  return `${fyStart}-${String(fyEnd).slice(-2)}`;
}

export function YearsGroupsSection({
  years,
  groups,
}: {
  years: SettingsYearEntry[];
  groups: SettingsGroup[];
}) {
  const [yearEntries, setYearEntries] = useState<SettingsYearEntry[]>(years);
  const [yearFeedback, setYearFeedback] = useState<string | null>(null);
  const [yearType, setYearType] = useState<"AY" | "TY">("AY");
  const [yearValue, setYearValue] = useState("");
  const [fyValue, setFyValue] = useState("");
  const [yearError, setYearError] = useState<string | null>(null);

  const [newGroup, setNewGroup] = useState("");
  const [groupFeedback, setGroupFeedback] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

  useEffect(() => {
    setYearEntries(years);
  }, [years]);

  const yearsMutation = useSettingsMutation(
    (entries: SettingsYearEntry[]) => api.updateSettingsYears(entries),
    [queryKeys.clientsMeta, queryKeys.jobsOptions, queryKeys.mailOptions, queryKeys.overview],
  );
  const addGroupMutation = useSettingsMutation(
    (name: string) => api.addSettingsGroup(name),
    [queryKeys.clients, queryKeys.clientsMeta],
  );
  const renameGroupMutation = useSettingsMutation(
    ({ oldName, newName }: { oldName: string; newName: string }) =>
      api.renameSettingsGroup(oldName, newName),
    [queryKeys.clients, queryKeys.clientsMeta],
  );
  const deleteGroupMutation = useSettingsMutation(
    (name: string) => api.deleteSettingsGroup(name),
    [queryKeys.clients, queryKeys.clientsMeta],
  );

  const enabledYears = useMemo(
    () => yearEntries.filter((entry) => entry.enabled).length,
    [yearEntries],
  );

  function addYear() {
    setYearError(null);
    const year = yearValue.trim();
    const fy = fyValue.trim();
    if (!year || !fy) {
      setYearError("Enter both the year and the financial year.");
      return;
    }
    const label = `${yearType} ${year} (FY ${fy})`;
    if (yearEntries.some((entry) => entry.label === label)) {
      setYearError(`"${label}" is already in the list.`);
      return;
    }
    setYearEntries((previous) => [
      ...previous,
      {
        label,
        enabled: true,
        year: yearType === "TY" ? { TY: year, FY: fy } : { AY: year, FY: fy },
      },
    ]);
    setYearValue("");
    setFyValue("");
    setYearFeedback(null);
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Years and groups</h2>
        <p className="text-sm text-muted-foreground">
          Manage the assessment or tax years available in the app and the client
          groups used to organise clients and auto-fetch batches.
        </p>
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <CardTitle className="text-base">
                Assessment and tax years
              </CardTitle>
              <CardDescription>
                Turn years on or off and add new ones. Disabled years stay in
                the list but are hidden from pickers.
              </CardDescription>
            </div>
            <Badge variant="outline">
              {enabledYears} of {yearEntries.length} enabled
            </Badge>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
            {yearEntries.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                No years are configured yet.
              </p>
            ) : (
              yearEntries.map((entry, index) => (
                <CheckboxField
                  key={entry.label}
                  id={`year-entry-${index}`}
                  label={entry.label}
                  description={
                    entry.year.AY
                      ? `Assessment Year ${entry.year.AY}${entry.year.FY ? ` · FY ${entry.year.FY}` : ""}`
                      : `Tax Year ${entry.year.TY || ""}${entry.year.FY ? ` · FY ${entry.year.FY}` : ""}`
                  }
                  className="p-2.5"
                  checked={entry.enabled}
                  onChange={(checked) => {
                    setYearEntries((previous) =>
                      previous.map((item) =>
                        item.label === entry.label
                          ? { ...item, enabled: checked }
                          : item,
                      ),
                    );
                    setYearFeedback(null);
                  }}
                />
              ))
            )}
          </div>

          <div className="rounded-lg border border-border/70 bg-muted/30 p-3">
            <p className="text-sm font-medium">Add a year</p>
            <div className="mt-3 grid gap-3 sm:grid-cols-[140px_1fr_1fr_auto] sm:items-end">
              <div className="space-y-2">
                <Label htmlFor="year-type">Type</Label>
                <select
                  id="year-type"
                  value={yearType}
                  onChange={(event) => {
                    const next = event.target.value as "AY" | "TY";
                    setYearType(next);
                    if (yearValue.trim()) {
                      const computed = autoFy(next, yearValue);
                      if (computed) setFyValue(computed);
                    }
                  }}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <option value="AY">AY (Assessment Year)</option>
                  <option value="TY">TY (Tax Year)</option>
                </select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="year-value">Year</Label>
                <Input
                  id="year-value"
                  value={yearValue}
                  placeholder="e.g. 2027-28"
                  onChange={(event) => {
                    const next = event.target.value;
                    setYearValue(next);
                    const computed = autoFy(yearType, next);
                    if (computed) setFyValue(computed);
                    setYearError(null);
                  }}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="year-fy">Financial year</Label>
                <Input
                  id="year-fy"
                  value={fyValue}
                  placeholder="e.g. 2026-27"
                  onChange={(event) => {
                    setFyValue(event.target.value);
                    setYearError(null);
                  }}
                />
              </div>
              <Button type="button" variant="outline" onClick={addYear}>
                <Plus aria-hidden="true" />
                Add year
              </Button>
            </div>
            {yearError ? (
              <p className="mt-2 text-xs text-destructive" role="alert">
                {yearError}
              </p>
            ) : null}
          </div>

          <Feedback
            error={yearsMutation.isError ? yearsMutation.error : undefined}
            success={yearFeedback}
          />
          <Button
            type="button"
            disabled={yearsMutation.isPending || yearEntries.length === 0}
            onClick={() => {
              setYearFeedback(null);
              yearsMutation.mutate(yearEntries, {
                onSuccess: () => setYearFeedback("Assessment years saved."),
              });
            }}
          >
            <Save aria-hidden="true" />
            {yearsMutation.isPending ? "Saving..." : "Save years"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Client groups</CardTitle>
          <CardDescription>
            Groups are shared labels on clients. Renaming updates every client
            in the group; deleting only removes the group label and never
            deletes clients.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-2">
            <Input
              aria-label="New group name"
              value={newGroup}
              onChange={(event) => {
                setNewGroup(event.target.value);
                setGroupFeedback(null);
              }}
              placeholder="New group name, e.g. Sample Family"
              className="max-w-sm"
            />
            <Button
              type="button"
              variant="outline"
              disabled={addGroupMutation.isPending || !newGroup.trim()}
              onClick={() => {
                const name = newGroup.trim();
                setGroupFeedback(null);
                addGroupMutation.mutate(name, {
                  onSuccess: () => {
                    setNewGroup("");
                    setGroupFeedback(`Group "${name}" added.`);
                  },
                });
              }}
            >
              <Plus aria-hidden="true" />
              Add group
            </Button>
          </div>

          {groups.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No groups yet. Add one above, then assign clients to it from the
              Clients page.
            </p>
          ) : (
            <ul className="space-y-2">
              {groups.map((group) => {
                const isRenaming = renaming === group.name;
                const isDeleting = confirmDelete === group.name;
                return (
                  <li
                    key={group.name}
                    className="flex flex-wrap items-center gap-2 rounded-lg border border-border/70 bg-background/60 p-3"
                  >
                    {isRenaming ? (
                      <>
                        <Input
                          aria-label={`Rename ${group.name}`}
                          value={renameValue}
                          onChange={(event) => setRenameValue(event.target.value)}
                          className="h-9 max-w-xs"
                        />
                        <Button
                          type="button"
                          size="sm"
                          disabled={
                            renameGroupMutation.isPending || !renameValue.trim()
                          }
                          onClick={() => {
                            const newName = renameValue.trim();
                            renameGroupMutation.mutate(
                              { oldName: group.name, newName },
                              {
                                onSuccess: () => {
                                  setRenaming(null);
                                  setRenameValue("");
                                  setGroupFeedback(
                                    `Group renamed to "${newName}".`,
                                  );
                                },
                              },
                            );
                          }}
                        >
                          <Check aria-hidden="true" />
                          Save
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          onClick={() => {
                            setRenaming(null);
                            setRenameValue("");
                          }}
                        >
                          <X aria-hidden="true" />
                          Cancel
                        </Button>
                      </>
                    ) : (
                      <>
                        <span className="min-w-0 flex-1 text-sm font-medium">
                          {group.name}
                        </span>
                        <Badge variant="outline">
                          {group.client_count}{" "}
                          {group.client_count === 1 ? "client" : "clients"}
                        </Badge>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          onClick={() => {
                            setRenaming(group.name);
                            setRenameValue(group.name);
                            setConfirmDelete(null);
                            setGroupFeedback(null);
                          }}
                        >
                          <Pencil aria-hidden="true" />
                          Rename
                        </Button>
                        {isDeleting ? (
                          <>
                            <span className="text-xs text-muted-foreground">
                              Remove label from clients?
                            </span>
                            <Button
                              type="button"
                              size="sm"
                              variant="destructive"
                              disabled={deleteGroupMutation.isPending}
                              onClick={() => {
                                deleteGroupMutation.mutate(group.name, {
                                  onSuccess: () => {
                                    setConfirmDelete(null);
                                    setGroupFeedback(
                                      `Group "${group.name}" deleted.`,
                                    );
                                  },
                                });
                              }}
                            >
                              Confirm delete
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              onClick={() => setConfirmDelete(null)}
                            >
                              Cancel
                            </Button>
                          </>
                        ) : (
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            onClick={() => {
                              setConfirmDelete(group.name);
                              setRenaming(null);
                              setGroupFeedback(null);
                            }}
                          >
                            <Trash2 aria-hidden="true" />
                            Delete
                          </Button>
                        )}
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          <Feedback
            error={
              addGroupMutation.isError
                ? addGroupMutation.error
                : renameGroupMutation.isError
                  ? renameGroupMutation.error
                  : deleteGroupMutation.isError
                    ? deleteGroupMutation.error
                    : undefined
            }
            success={groupFeedback}
          />
        </CardContent>
      </Card>
    </div>
  );
}
