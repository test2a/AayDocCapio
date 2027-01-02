import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  CalendarDays,
  Link2,
  RefreshCw,
  Save,
  Send,
  Unlink,
  Upload,
} from "lucide-react";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import { queryKeys } from "@/lib/hooks";
import type { CaldavCalendarOption, SettingsCalendar } from "@/types";
import {
  CheckboxField,
  Feedback,
  formatStamp,
  readFileText,
  useSettingsMutation,
} from "./shared";

const NTFY_DAY_PRESETS = [0, 1, 3, 7, 14, 30];

function CaldavCard({ caldav, providers }: Pick<SettingsCalendar, "caldav" | "providers">) {
  const [provider, setProvider] = useState(caldav.provider);
  const [serverUrl, setServerUrl] = useState(caldav.server_url);
  const [username, setUsername] = useState(caldav.username);
  const [password, setPassword] = useState("");
  const [clearPassword, setClearPassword] = useState(false);
  const [url, setUrl] = useState(caldav.url);
  const [name, setName] = useState(caldav.name);
  const [hideDetails, setHideDetails] = useState(caldav.hide_details);
  const [includePan, setIncludePan] = useState(caldav.include_pan);
  const [autoSync, setAutoSync] = useState(caldav.auto_sync);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [testFeedback, setTestFeedback] = useState<string | null>(null);
  const [calendars, setCalendars] = useState<CaldavCalendarOption[]>([]);

  useEffect(() => {
    setProvider(caldav.provider);
    setServerUrl(caldav.server_url);
    setUsername(caldav.username);
    setUrl(caldav.url);
    setName(caldav.name);
    setHideDetails(caldav.hide_details);
    setIncludePan(caldav.include_pan);
    setAutoSync(caldav.auto_sync);
  }, [caldav]);

  const mutation = useSettingsMutation(
    (body: Record<string, unknown>) =>
      api.updateSettingsCalendar({ caldav: body }),
  );

  function caldavBody(): Record<string, unknown> {
    const body: Record<string, unknown> = {
      calendar_provider: provider,
      calendar_server_url: serverUrl.trim(),
      calendar_username: username.trim(),
      calendar_url: url.trim(),
      calendar_name: name.trim(),
      calendar_hide_details: hideDetails,
      calendar_include_pan: includePan,
      calendar_auto_sync: autoSync,
    };
    if (clearPassword) body.clear_password = true;
    else if (password) body.calendar_password = password;
    return body;
  }

  const testMutation = useMutation({
    mutationFn: () => api.testCaldavSettings(caldavBody()),
    onSuccess: (data) => {
      setCalendars(data.calendars);
      setTestFeedback(
        `Connected. ${data.calendars.length} calendar(s) found. Choose one below, then Save.`,
      );
    },
    onError: () => setTestFeedback(null),
  });

  const createMutation = useMutation({
    mutationFn: () => api.createCaldavCalendar(caldavBody()),
    onSuccess: ({ calendar }) => {
      setCalendars((previous) =>
        previous.some((item) => item.url === calendar.url)
          ? previous
          : [...previous, calendar],
      );
      setUrl(calendar.url);
      if (calendar.name) setName(calendar.name);
      setTestFeedback(
        `Calendar '${calendar.name}' is ready. Save, then use Sync now.`,
      );
    },
    onError: () => setTestFeedback(null),
  });

  const actionPending = testMutation.isPending || createMutation.isPending;

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base">CalDAV calendar</CardTitle>
            <CardDescription>
              Push litigation deadlines and hearings to your own CalDAV
              calendar. A calendar URL is required before sync is active.
            </CardDescription>
          </div>
          <Badge variant={caldav.url ? "success" : "outline"}>
            {caldav.url ? "Calendar selected" : "Not connected"}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="caldav-provider">Provider</Label>
            <Select
              value={provider}
              onValueChange={(value) => {
                setProvider(value);
                const preset = providers.find((item) => item.key === value);
                if (preset?.server) setServerUrl(preset.server);
                setFeedback(null);
              }}
            >
              <SelectTrigger id="caldav-provider" aria-label="CalDAV provider">
                <SelectValue placeholder="Choose provider" />
              </SelectTrigger>
              <SelectContent>
                {providers.map((item) => (
                  <SelectItem key={item.key} value={item.key}>
                    {item.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="caldav-server">Server address</Label>
            <Input
              id="caldav-server"
              value={serverUrl}
              onChange={(event) => {
                setServerUrl(event.target.value);
                setFeedback(null);
              }}
              placeholder="https://caldav.example.com"
              autoComplete="off"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="caldav-username">Username</Label>
            <Input
              id="caldav-username"
              value={username}
              onChange={(event) => {
                setUsername(event.target.value);
                setFeedback(null);
              }}
              placeholder="firm@example.com"
              autoComplete="off"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="caldav-password">App password</Label>
            <Input
              id="caldav-password"
              type="password"
              value={password}
              onChange={(event) => {
                setPassword(event.target.value);
                setClearPassword(false);
                setFeedback(null);
              }}
              placeholder={
                caldav.has_password
                  ? "Saved password is kept when left blank"
                  : "Enter app password"
              }
              autoComplete="new-password"
              disabled={clearPassword}
            />
            <p className="text-xs text-muted-foreground">
              {caldav.has_password
                ? "A password is saved on the server. Leave this blank to keep it."
                : "No password is saved yet."}
            </p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="caldav-url">Calendar URL</Label>
            <Input
              id="caldav-url"
              value={url}
              onChange={(event) => {
                setUrl(event.target.value);
                setFeedback(null);
              }}
              placeholder="Choose or create a calendar above"
              autoComplete="off"
            />
            <p className="text-xs text-muted-foreground">
              Changing the calendar clears the old sync map and last status.
            </p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="caldav-name">Calendar name</Label>
            <Input
              id="caldav-name"
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setFeedback(null);
              }}
              placeholder="AayDocCapio Litigation"
              autoComplete="off"
            />
          </div>
        </div>
        {caldav.has_password ? (
          <CheckboxField
            id="caldav-clear-password"
            label="Remove the saved CalDAV password"
            description="The stored password is cleared when you save these settings."
            checked={clearPassword}
            onChange={(checked) => {
              setClearPassword(checked);
              if (checked) setPassword("");
              setFeedback(null);
            }}
          />
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <CheckboxField
            id="caldav-hide-details"
            label="Hide case details in calendar events"
            description="Use a generic event title instead of the case details."
            checked={hideDetails}
            onChange={(checked) => {
              setHideDetails(checked);
              setFeedback(null);
            }}
          />
          <CheckboxField
            id="caldav-include-pan"
            label="Include PAN in calendar event details"
            checked={includePan}
            onChange={(checked) => {
              setIncludePan(checked);
              setFeedback(null);
            }}
          />
          <CheckboxField
            id="caldav-auto-sync"
            label="Sync automatically after changes"
            checked={autoSync}
            onChange={(checked) => {
              setAutoSync(checked);
              setFeedback(null);
            }}
          />
        </div>
        {caldav.last_status || caldav.last_sync ? (
          <p className="text-xs text-muted-foreground">
            Last CalDAV sync: {caldav.last_status || "Recorded"}
            {caldav.last_sync ? ` (${formatStamp(caldav.last_sync)})` : ""}
          </p>
        ) : null}
        {calendars.length > 0 ? (
          <div className="space-y-2">
            <p className="text-sm font-medium">Found calendars</p>
            <div className="flex flex-wrap gap-2">
              {calendars.map((calendar) => (
                <Button
                  key={calendar.url}
                  type="button"
                  size="sm"
                  variant={url === calendar.url ? "default" : "outline"}
                  onClick={() => {
                    setUrl(calendar.url);
                    if (calendar.name) setName(calendar.name);
                  }}
                >
                  {calendar.name || calendar.url}
                </Button>
              ))}
            </div>
          </div>
        ) : null}
        {testMutation.isSuccess ? (
          <Feedback success={testFeedback} />
        ) : null}
        {testMutation.isError ? (
          <Feedback
            error={testMutation.error}
            errorTitle="Could not connect to CalDAV"
          />
        ) : null}
        {createMutation.isError ? (
          <Feedback
            error={createMutation.error}
            errorTitle="Could not create the calendar"
          />
        ) : null}
        <Feedback
          error={mutation.isError ? mutation.error : undefined}
          success={feedback}
        />
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={actionPending}
            onClick={() => {
              setTestFeedback(null);
              testMutation.mutate();
            }}
          >
            <Link2 aria-hidden="true" />
            {testMutation.isPending ? "Testing..." : "Test connection"}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={actionPending}
            onClick={() => {
              setTestFeedback(null);
              createMutation.mutate();
            }}
          >
            <CalendarDays aria-hidden="true" />
            {createMutation.isPending ? "Creating..." : "Create app calendar"}
          </Button>
          <Button
            type="button"
            disabled={mutation.isPending}
            onClick={() => {
              setFeedback(null);
              mutation.mutate(caldavBody(), {
                onSuccess: () => {
                  setPassword("");
                  setClearPassword(false);
                  setFeedback("CalDAV settings saved.");
                },
              });
            }}
          >
            <Save aria-hidden="true" />
            {mutation.isPending ? "Saving..." : "Save CalDAV settings"}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function NtfyCard({
  ntfy,
  ntfy_priorities: priorities,
}: Pick<SettingsCalendar, "ntfy" | "ntfy_priorities">) {
  const [enabled, setEnabled] = useState(ntfy.enabled);
  const [url, setUrl] = useState(ntfy.url);
  const [topic, setTopic] = useState(ntfy.topic);
  const [secretMode, setSecretMode] = useState(ntfy.secret_mode);
  const [secret, setSecret] = useState("");
  const [clearSecret, setClearSecret] = useState(false);
  const [priority, setPriority] = useState(ntfy.priority);
  const [notifyDays, setNotifyDays] = useState<number[]>(ntfy.notify_days);
  const [notifyMorning, setNotifyMorning] = useState(ntfy.notify_morning);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    setEnabled(ntfy.enabled);
    setUrl(ntfy.url);
    setTopic(ntfy.topic);
    setSecretMode(ntfy.secret_mode);
    setPriority(ntfy.priority);
    setNotifyDays(ntfy.notify_days);
    setNotifyMorning(ntfy.notify_morning);
  }, [ntfy]);

  const mutation = useSettingsMutation(
    (body: Record<string, unknown>) => api.updateSettingsCalendar({ ntfy: body }),
  );
  const [testMessage, setTestMessage] = useState<string | null>(null);
  const testMutation = useMutation({
    mutationFn: () =>
      api.testNtfySettings({
        ntfy_enabled: enabled,
        ntfy_url: url.trim() || "https://ntfy.sh",
        ntfy_topic: topic.trim(),
        ntfy_secret_mode: secretMode,
        ntfy_priority: priority,
        ...(secret ? { ntfy_secret: secret } : {}),
      }),
    onSuccess: (data) => setTestMessage(data.status),
    onError: () => setTestMessage(null),
  });

  const dayChoices = [...new Set([...NTFY_DAY_PRESETS, ...notifyDays])].sort(
    (a, b) => a - b,
  );

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base">ntfy push reminders</CardTitle>
            <CardDescription>
              Send litigation deadline reminders to an ntfy topic on your phone
              or desktop.
            </CardDescription>
          </div>
          <Badge variant={ntfy.enabled ? "success" : "outline"}>
            {ntfy.enabled ? "Enabled" : "Off"}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <CheckboxField
          id="ntfy-enabled"
          label="Enable ntfy reminders"
          checked={enabled}
          onChange={(checked) => {
            setEnabled(checked);
            setFeedback(null);
          }}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="ntfy-url">Server URL</Label>
            <Input
              id="ntfy-url"
              value={url}
              onChange={(event) => {
                setUrl(event.target.value);
                setFeedback(null);
              }}
              placeholder="https://ntfy.sh"
              autoComplete="off"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="ntfy-topic">Topic</Label>
            <Input
              id="ntfy-topic"
              value={topic}
              onChange={(event) => {
                setTopic(event.target.value);
                setFeedback(null);
              }}
              placeholder="your-private-topic"
              autoComplete="off"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="ntfy-priority">Priority</Label>
            <Select
              value={priority}
              onValueChange={(value) => {
                setPriority(value);
                setFeedback(null);
              }}
            >
              <SelectTrigger id="ntfy-priority" aria-label="ntfy priority">
                <SelectValue placeholder="Choose priority" />
              </SelectTrigger>
              <SelectContent>
                {priorities.map((item) => (
                  <SelectItem key={item} value={item}>
                    {item.charAt(0).toUpperCase() + item.slice(1)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="ntfy-secret-mode">Authentication</Label>
            <Select
              value={secretMode || "none"}
              onValueChange={(value) => {
                setSecretMode(value === "none" ? "" : value);
                setFeedback(null);
              }}
            >
              <SelectTrigger id="ntfy-secret-mode" aria-label="ntfy authentication">
                <SelectValue placeholder="Choose authentication" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="none">No authentication</SelectItem>
                <SelectItem value="token">Access token</SelectItem>
                <SelectItem value="basic">Basic auth (user:password)</SelectItem>
              </SelectContent>
            </Select>
          </div>
          {secretMode ? (
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="ntfy-secret">
                {secretMode === "basic" ? "Basic auth secret" : "Access token"}
              </Label>
              <Input
                id="ntfy-secret"
                type="password"
                value={secret}
                onChange={(event) => {
                  setSecret(event.target.value);
                  setClearSecret(false);
                  setFeedback(null);
                }}
                placeholder={
                  ntfy.has_secret
                    ? "Saved secret is kept when left blank"
                    : secretMode === "basic"
                      ? "user:password"
                      : "tk_..."
                }
                autoComplete="new-password"
                disabled={clearSecret}
              />
              <p className="text-xs text-muted-foreground">
                {ntfy.has_secret
                  ? "A secret is saved on the server. Leave this blank to keep it."
                  : "No secret is saved yet."}
              </p>
            </div>
          ) : null}
        </div>
        {ntfy.has_secret ? (
          <CheckboxField
            id="ntfy-clear-secret"
            label="Remove the saved ntfy secret"
            description="The stored secret is cleared when you save these settings."
            checked={clearSecret}
            onChange={(checked) => {
              setClearSecret(checked);
              if (checked) setSecret("");
              setFeedback(null);
            }}
          />
        ) : null}
        <div className="space-y-2">
          <p className="text-sm font-medium">Remind me</p>
          <div className="flex flex-wrap gap-2">
            {dayChoices.map((day) => {
              const checked = notifyDays.includes(day);
              return (
                <label
                  key={day}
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
                      setNotifyDays((previous) => {
                        const next = event.target.checked
                          ? [...new Set([...previous, day])]
                          : previous.filter((value) => value !== day);
                        return next.sort((a, b) => b - a);
                      });
                      setFeedback(null);
                    }}
                    className="size-4 accent-[hsl(var(--primary))]"
                  />
                  {day === 0 ? "On the day" : `${day} day${day === 1 ? "" : "s"} before`}
                </label>
              );
            })}
          </div>
        </div>
        <CheckboxField
          id="ntfy-morning"
          label="Also send a reminder on the morning of the deadline"
          checked={notifyMorning}
          onChange={(checked) => {
            setNotifyMorning(checked);
            setFeedback(null);
          }}
        />
        {ntfy.last_status ? (
          <p className="text-xs text-muted-foreground">
            Last ntfy status: {ntfy.last_status}
          </p>
        ) : null}
        {testMutation.isSuccess ? <Feedback success={testMessage} /> : null}
        {testMutation.isError ? (
          <Feedback
            error={testMutation.error}
            errorTitle="Test notification failed"
          />
        ) : null}
        <Feedback
          error={mutation.isError ? mutation.error : undefined}
          success={feedback}
        />
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={testMutation.isPending}
            onClick={() => {
              setTestMessage(null);
              testMutation.mutate();
            }}
          >
            <Send aria-hidden="true" />
            {testMutation.isPending
              ? "Sending..."
              : "Send test notification"}
          </Button>
          <Button
            type="button"
            disabled={mutation.isPending}
            onClick={() => {
              const body: Record<string, unknown> = {
                ntfy_enabled: enabled,
                ntfy_url: url.trim() || "https://ntfy.sh",
                ntfy_topic: topic.trim(),
                ntfy_secret_mode: secretMode,
                ntfy_priority: priority,
                ntfy_notify_days: notifyDays,
                ntfy_notify_morning: notifyMorning,
              };
              if (clearSecret || !secretMode) body.clear_secret = true;
              else if (secret) body.ntfy_secret = secret;
              setFeedback(null);
              mutation.mutate(body, {
                onSuccess: () => {
                  setSecret("");
                  setClearSecret(false);
                  setFeedback("ntfy settings saved.");
                },
              });
            }}
          >
            <Save aria-hidden="true" />
            {mutation.isPending ? "Saving..." : "Save ntfy settings"}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function GoogleCard({ google }: { google: SettingsCalendar["google"] }) {
  const queryClient = useQueryClient();
  const [enabled, setEnabled] = useState(google.enabled);
  const [clientId, setClientId] = useState(google.client_id);
  const [clientSecret, setClientSecret] = useState("");
  const [clearSecrets, setClearSecrets] = useState(false);
  const [email, setEmail] = useState(google.email);
  const [calendarId, setCalendarId] = useState(google.calendar_id);
  const [calendarName, setCalendarName] = useState(google.calendar_name);
  const [hideDetails, setHideDetails] = useState(google.hide_details);
  const [includePan, setIncludePan] = useState(google.include_pan);
  const [autoSync, setAutoSync] = useState(google.auto_sync);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [connectUrl, setConnectUrl] = useState("");
  const [connectFeedback, setConnectFeedback] = useState<string | null>(null);
  const [connectError, setConnectError] = useState<string | null>(null);
  const [pastedUrl, setPastedUrl] = useState("");
  const [importError, setImportError] = useState<string | null>(null);

  useEffect(() => {
    setEnabled(google.enabled);
    setClientId(google.client_id);
    setEmail(google.email);
    setCalendarId(google.calendar_id);
    setCalendarName(google.calendar_name);
    setHideDetails(google.hide_details);
    setIncludePan(google.include_pan);
    setAutoSync(google.auto_sync);
  }, [google]);

  const mutation = useSettingsMutation(
    (body: Record<string, unknown>) =>
      api.updateSettingsCalendar({ google: body }),
    [queryKeys.settings],
  );

  const startMutation = useMutation({
    mutationFn: () =>
      api.startGoogleConnect({
        client_id: clientId.trim(),
        client_secret: clientSecret,
      }),
    onSuccess: (data) => {
      setConnectError(null);
      setConnectUrl(data.auth_url);
      setConnectFeedback(
        "Waiting for Google sign-in in your browser. Open the sign-in link below.",
      );
    },
    onError: () => {
      setConnectUrl("");
      setConnectFeedback(null);
    },
  });

  const completeMutation = useMutation({
    mutationFn: (url: string) => api.completeGoogleConnect(url),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.settings, data);
      setConnectUrl("");
      setPastedUrl("");
      setConnectError(null);
      setConnectFeedback(
        data.google_connect?.message || "Google account connected.",
      );
      if (data.calendar.google.email) setEmail(data.calendar.google.email);
    },
    onError: () => setConnectError(null),
  });

  const cancelMutation = useMutation({
    mutationFn: () => api.cancelGoogleConnect(),
    onSuccess: (data) => {
      setConnectUrl("");
      setConnectError(null);
      setConnectFeedback(data.message);
    },
  });

  const disconnectMutation = useMutation({
    mutationFn: () => api.disconnectGoogle(),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.settings, data);
      setConnectError(null);
      setConnectFeedback(
        data.google_connect?.message || "Google account disconnected.",
      );
    },
    onError: () => setConnectError(null),
  });

  const ensureMutation = useMutation({
    mutationFn: (forceNew: boolean) => api.ensureGoogleCalendar(forceNew),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.settings, data);
      setConnectError(null);
      setConnectFeedback(
        data.google_connect?.message || "Google calendar is ready.",
      );
      if (data.calendar.google.calendar_id) {
        setCalendarId(data.calendar.google.calendar_id);
      }
      if (data.calendar.google.calendar_name) {
        setCalendarName(data.calendar.google.calendar_name);
      }
    },
    onError: () => setConnectError(null),
  });

  useEffect(() => {
    if (!connectUrl) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      void api
        .pollGoogleConnect()
        .then((result) => {
          if (cancelled) return;
          if (result.state === "connected") {
            setConnectUrl("");
            setConnectError(null);
            setConnectFeedback(result.message || "Google account connected.");
            if (result.email) setEmail(result.email);
            void queryClient.invalidateQueries({ queryKey: queryKeys.settings });
          } else if (result.state === "failed") {
            setConnectUrl("");
            setConnectError(result.message || "Google sign-in failed.");
          }
        })
        .catch(() => undefined);
    }, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [connectUrl, queryClient]);

  async function importClientJson(file: File | null) {
    setImportError(null);
    if (!file) return;
    try {
      const parsed = JSON.parse(await readFileText(file)) as Record<string, unknown>;
      const body = (parsed.installed ?? parsed.web ?? parsed) as Record<
        string,
        unknown
      >;
      const loadedId = String(body.client_id ?? "").trim();
      const loadedSecret = String(body.client_secret ?? "").trim();
      if (!loadedId) {
        setImportError("That JSON file has no client_id.");
        return;
      }
      setClientId(loadedId);
      if (loadedSecret) setClientSecret(loadedSecret);
      setConnectFeedback("Client loaded. Click Connect Google account.");
    } catch {
      setImportError("That file is not valid JSON.");
    }
  }

  const hasAnySecret =
    google.has_client_secret ||
    google.has_refresh_token ||
    google.has_access_token;

  const actionError =
    startMutation.error ||
    completeMutation.error ||
    cancelMutation.error ||
    disconnectMutation.error ||
    ensureMutation.error;

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base">Google Calendar</CardTitle>
            <CardDescription>
              Sync litigation deadlines to a Google Calendar. Connect your
              Google account here with an OAuth client JSON. Tokens are stored
              on the server and never shown here.
            </CardDescription>
          </div>
          <Badge variant={google.has_refresh_token ? "success" : "outline"}>
            {google.has_refresh_token ? "Connected" : "Not connected"}
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <CheckboxField
          id="google-enabled"
          label="Enable Google Calendar sync"
          checked={enabled}
          onChange={(checked) => {
            setEnabled(checked);
            setFeedback(null);
          }}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="google-client-id">OAuth client ID</Label>
            <Input
              id="google-client-id"
              value={clientId}
              onChange={(event) => {
                setClientId(event.target.value);
                setFeedback(null);
              }}
              placeholder="From your Google OAuth client JSON"
              autoComplete="off"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="google-client-secret">OAuth client secret</Label>
            <Input
              id="google-client-secret"
              type="password"
              value={clientSecret}
              onChange={(event) => {
                setClientSecret(event.target.value);
                setClearSecrets(false);
                setFeedback(null);
              }}
              placeholder={
                google.has_client_secret
                  ? "Saved secret is kept when left blank"
                  : "From your Google OAuth client JSON"
              }
              autoComplete="new-password"
              disabled={clearSecrets}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="google-email">Google account email</Label>
            <Input
              id="google-email"
              value={email}
              onChange={(event) => {
                setEmail(event.target.value);
                setFeedback(null);
              }}
              placeholder="firm@example.com"
              autoComplete="off"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="google-calendar-id">Calendar ID</Label>
            <Input
              id="google-calendar-id"
              value={calendarId}
              onChange={(event) => {
                setCalendarId(event.target.value);
                setFeedback(null);
              }}
              placeholder="primary"
              autoComplete="off"
            />
          </div>
          <div className="space-y-2 sm:col-span-2">
            <Label htmlFor="google-calendar-name">Calendar name</Label>
            <Input
              id="google-calendar-name"
              value={calendarName}
              onChange={(event) => {
                setCalendarName(event.target.value);
                setFeedback(null);
              }}
              placeholder="AayDocCapio Litigation"
              autoComplete="off"
            />
          </div>
        </div>

        <div className="space-y-3 rounded-lg border border-border/70 bg-background/50 p-4">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              asChild
            >
              <label htmlFor="google-client-file" className="cursor-pointer">
                <Upload aria-hidden="true" />
                Import OAuth client JSON
              </label>
            </Button>
            <input
              id="google-client-file"
              type="file"
              accept=".json,application/json"
              className="sr-only"
              onChange={(event) => {
                const file = event.target.files?.[0] ?? null;
                void importClientJson(file);
                event.target.value = "";
              }}
            />
          </div>
          {importError ? (
            <Feedback error={new Error(importError)} errorTitle="Import failed" />
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={!clientId.trim() || startMutation.isPending || Boolean(connectUrl)}
              onClick={() => {
                setConnectFeedback(null);
                setConnectError(null);
                startMutation.mutate();
              }}
            >
              <Link2 aria-hidden="true" />
              {startMutation.isPending
                ? "Starting sign-in..."
                : "Connect Google account"}
            </Button>
            {connectUrl ? (
              <Button
                type="button"
                variant="outline"
                disabled={cancelMutation.isPending}
                onClick={() => cancelMutation.mutate()}
              >
                <Unlink aria-hidden="true" />
                Cancel sign-in
              </Button>
            ) : null}
            {google.has_refresh_token ? (
              <>
                <Button
                  type="button"
                  variant="outline"
                  disabled={ensureMutation.isPending}
                  onClick={() => ensureMutation.mutate(false)}
                >
                  <CalendarDays aria-hidden="true" />
                  {ensureMutation.isPending
                    ? "Preparing..."
                    : "Prepare app calendar"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={disconnectMutation.isPending}
                  onClick={() => disconnectMutation.mutate()}
                >
                  <Unlink aria-hidden="true" />
                  {disconnectMutation.isPending
                    ? "Disconnecting..."
                    : "Disconnect Google account"}
                </Button>
              </>
            ) : null}
          </div>
          {connectUrl ? (
            <div className="space-y-3 rounded-md border bg-card p-3">
              <p className="text-sm">
                Waiting for Google sign-in.{" "}
                <a
                  href={connectUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="font-medium text-primary underline underline-offset-4"
                >
                  Open the Google sign-in page
                </a>
              </p>
              <p className="text-xs text-muted-foreground">
                After approving access, this page detects the callback when the
                server and browser are on the same computer. If the browser
                shows a localhost error page, copy the full address from the
                address bar and paste it here.
              </p>
              <div className="space-y-2">
                <Label htmlFor="google-paste-url">Pasted callback address</Label>
                <Input
                  id="google-paste-url"
                  value={pastedUrl}
                  onChange={(event) => setPastedUrl(event.target.value)}
                  placeholder="http://127.0.0.1:54321/?state=...&code=..."
                  autoComplete="off"
                />
              </div>
              <Button
                type="button"
                size="sm"
                disabled={!pastedUrl.trim() || completeMutation.isPending}
                onClick={() => completeMutation.mutate(pastedUrl.trim())}
              >
                {completeMutation.isPending
                  ? "Finishing sign-in..."
                  : "Finish sign-in with pasted address"}
              </Button>
            </div>
          ) : null}
          {connectFeedback ? <Feedback success={connectFeedback} /> : null}
          {connectError ? (
            <Feedback
              error={new Error(connectError)}
              errorTitle="Google sign-in failed"
            />
          ) : null}
          {actionError ? (
            <Feedback
              error={actionError}
              errorTitle="Google Calendar action failed"
            />
          ) : null}
        </div>

        {hasAnySecret ? (
          <CheckboxField
            id="google-clear-secrets"
            label="Remove saved Google client secret and tokens"
            description="You will need to connect Google Calendar again."
            checked={clearSecrets}
            onChange={(checked) => {
              setClearSecrets(checked);
              if (checked) setClientSecret("");
              setFeedback(null);
            }}
          />
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <CheckboxField
            id="google-hide-details"
            label="Hide case details in calendar events"
            checked={hideDetails}
            onChange={(checked) => {
              setHideDetails(checked);
              setFeedback(null);
            }}
          />
          <CheckboxField
            id="google-include-pan"
            label="Include PAN in calendar event details"
            checked={includePan}
            onChange={(checked) => {
              setIncludePan(checked);
              setFeedback(null);
            }}
          />
          <CheckboxField
            id="google-auto-sync"
            label="Sync automatically after changes"
            checked={autoSync}
            onChange={(checked) => {
              setAutoSync(checked);
              setFeedback(null);
            }}
          />
        </div>
        {google.last_status || google.last_sync ? (
          <p className="text-xs text-muted-foreground">
            Last Google sync: {google.last_status || "Recorded"}
            {google.last_sync ? ` (${formatStamp(google.last_sync)})` : ""}
          </p>
        ) : null}
        <Feedback
          error={mutation.isError ? mutation.error : undefined}
          success={feedback}
        />
        <Button
          type="button"
          disabled={mutation.isPending}
          onClick={() => {
            const body: Record<string, unknown> = {
              google_sync_enabled: enabled,
              google_client_id: clientId.trim(),
              google_email: email.trim(),
              google_calendar_id: calendarId.trim(),
              google_calendar_name: calendarName.trim(),
              google_hide_details: hideDetails,
              google_include_pan: includePan,
              google_auto_sync: autoSync,
            };
            if (clearSecrets) body.clear_secrets = true;
            else if (clientSecret) body.google_client_secret = clientSecret;
            setFeedback(null);
            mutation.mutate(body, {
              onSuccess: () => {
                setClientSecret("");
                setClearSecrets(false);
                setFeedback("Google Calendar settings saved.");
              },
            });
          }}
        >
          <Save aria-hidden="true" />
          {mutation.isPending ? "Saving..." : "Save Google Calendar settings"}
        </Button>
      </CardContent>
    </Card>
  );
}

export function CalendarSection({ calendar }: { calendar: SettingsCalendar }) {
  const [syncFeedback, setSyncFeedback] = useState<string | null>(null);
  const syncMutation = useSettingsMutation(
    (_variables: undefined) => api.syncCalendars(),
    [queryKeys.settings],
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Calendar sync</h2>
          <p className="text-sm text-muted-foreground">
            Send litigation deadlines and hearings to CalDAV, Google Calendar or
            ntfy reminders.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          disabled={syncMutation.isPending}
          onClick={() => {
            setSyncFeedback(null);
            syncMutation.mutate(undefined, {
              onSuccess: (data) => {
                const messages = data.calendar_sync?.messages ?? [];
                setSyncFeedback(
                  messages.length > 0 ? messages.join(" ") : "Sync finished.",
                );
              },
            });
          }}
        >
          <RefreshCw aria-hidden="true" />
          {syncMutation.isPending ? "Syncing..." : "Sync now"}
        </Button>
      </div>

      <div className="flex items-start gap-3 rounded-lg border border-border/70 bg-card p-4">
        <CalendarDays className="mt-0.5 size-4 text-primary" aria-hidden="true" />
        <div>
          <p className="text-sm font-medium">Current calendar status</p>
          <p className="mt-1 text-sm text-muted-foreground">{calendar.status}</p>
        </div>
      </div>
      {syncMutation.isSuccess ? <Feedback success={syncFeedback} /> : null}
      {syncMutation.isError ? (
        <Feedback
          error={syncMutation.error}
          errorTitle="Could not sync calendars"
        />
      ) : null}

      <CaldavCard caldav={calendar.caldav} providers={calendar.providers} />
      <NtfyCard
        ntfy={calendar.ntfy}
        ntfy_priorities={calendar.ntfy_priorities}
      />
      <GoogleCard google={calendar.google} />
    </div>
  );
}
