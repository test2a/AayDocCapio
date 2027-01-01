import { useEffect, useState } from "react";
import { CalendarDays, Save } from "lucide-react";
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
import type { SettingsCalendar } from "@/types";
import {
  CheckboxField,
  Feedback,
  formatStamp,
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
              placeholder="Choose or create a calendar in the desktop app"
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
        <Feedback
          error={mutation.isError ? mutation.error : undefined}
          success={feedback}
        />
        <Button
          type="button"
          disabled={mutation.isPending}
          onClick={() => {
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
            setFeedback(null);
            mutation.mutate(body, {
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
        <Feedback
          error={mutation.isError ? mutation.error : undefined}
          success={feedback}
        />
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
      </CardContent>
    </Card>
  );
}

function GoogleCard({ google }: Pick<SettingsCalendar, "google">) {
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
  );

  const hasAnySecret =
    google.has_client_secret ||
    google.has_refresh_token ||
    google.has_access_token;

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base">Google Calendar</CardTitle>
            <CardDescription>
              Sync litigation deadlines to a Google Calendar. Sign-in and
              OAuth tokens are completed in the desktop app and are never shown
              here.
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
        {hasAnySecret ? (
          <CheckboxField
            id="google-clear-secrets"
            label="Remove saved Google client secret and tokens"
            description="You will need to reconnect Google Calendar from the desktop app."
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
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Calendar sync</h2>
        <p className="text-sm text-muted-foreground">
          Send litigation deadlines and hearings to CalDAV, Google Calendar or
          ntfy reminders.
        </p>
      </div>

      <div className="flex items-start gap-3 rounded-lg border border-border/70 bg-card p-4">
        <CalendarDays className="mt-0.5 size-4 text-primary" aria-hidden="true" />
        <div>
          <p className="text-sm font-medium">Current calendar status</p>
          <p className="mt-1 text-sm text-muted-foreground">{calendar.status}</p>
        </div>
      </div>

      <CaldavCard caldav={calendar.caldav} providers={calendar.providers} />
      <NtfyCard
        ntfy={calendar.ntfy}
        ntfy_priorities={calendar.ntfy_priorities}
      />
      <GoogleCard google={calendar.google} />
    </div>
  );
}
