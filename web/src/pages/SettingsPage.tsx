import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Info, Save } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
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
import {
  queryKeys,
  useHealth,
  useMailOptions,
  useOverview,
  usePreferences,
  useRegistry,
} from "@/lib/hooks";
import { useTheme } from "@/lib/theme";
import type { Profile, ThemePreference } from "@/types";

interface SettingsPageProps {
  profile: Profile;
  authMode: string;
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

export function SettingsPage({ profile, authMode }: SettingsPageProps) {
  const queryClient = useQueryClient();
  const { theme, setThemePersisted } = useTheme();
  const preferencesQuery = usePreferences();
  const overviewQuery = useOverview();
  const healthQuery = useHealth();
  const mailOptionsQuery = useMailOptions();
  const registryQuery = useRegistry();

  const [displayName, setDisplayName] = useState(profile.name);
  const [nameFeedback, setNameFeedback] = useState<string | null>(null);
  const [defaultPage, setDefaultPage] = useState<string>("/");
  const [preferencesFeedback, setPreferencesFeedback] = useState<string | null>(null);

  useEffect(() => {
    setDisplayName(profile.name);
  }, [profile.name]);

  useEffect(() => {
    if (preferencesQuery.data) {
      setDefaultPage(preferencesQuery.data.default_page || "/");
    }
  }, [preferencesQuery.data]);

  const profileMutation = useMutation({
    mutationFn: (name: string) => api.createProfile(name),
    onSuccess: async () => {
      setNameFeedback("Display name saved.");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.me }),
        queryClient.invalidateQueries({ queryKey: queryKeys.session }),
        queryClient.invalidateQueries({ queryKey: queryKeys.preferences }),
      ]);
    },
  });

  const defaultPageMutation = useMutation({
    mutationFn: (page: string) => api.updatePreferences({ default_page: page }),
    onSuccess: async () => {
      setPreferencesFeedback("Default page saved.");
      await queryClient.invalidateQueries({ queryKey: queryKeys.preferences });
    },
  });

  const appVersion =
    overviewQuery.data?.app_version ?? healthQuery.data?.version ?? null;

  const savedName = profileMutation.isSuccess ? displayName.trim() : profile.name;

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="text-sm text-muted-foreground">
          Preferences for this browser profile, saved on this server.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Profile</CardTitle>
          <CardDescription>
            Your display name is shown in the top bar of this app.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              setNameFeedback(null);
              if (displayName.trim().length > 0) {
                profileMutation.mutate(displayName.trim());
              }
            }}
            className="space-y-3"
          >
            <div className="space-y-2">
              <Label htmlFor="settings-display-name">Display name</Label>
              <Input
                id="settings-display-name"
                value={displayName}
                onChange={(event) => {
                  setDisplayName(event.target.value);
                  setNameFeedback(null);
                }}
                placeholder="e.g. Alex Morgan"
                autoComplete="name"
              />
            </div>
            {profileMutation.isError ? (
              <Alert variant="destructive">
                <AlertTitle>Could not save your display name</AlertTitle>
                <AlertDescription>
                  {errorText(profileMutation.error, "Please try again.")}
                </AlertDescription>
              </Alert>
            ) : null}
            {nameFeedback ? (
              <Alert variant="success">
                <AlertDescription>{nameFeedback}</AlertDescription>
              </Alert>
            ) : null}
            <Button
              type="submit"
              disabled={
                profileMutation.isPending ||
                displayName.trim().length === 0 ||
                displayName.trim() === savedName
              }
            >
              <Save aria-hidden="true" />
              {profileMutation.isPending ? "Saving…" : "Save display name"}
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Appearance and start page</CardTitle>
          <CardDescription>
            Changes are saved on the server and apply straight away.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="theme-select">Theme</Label>
              <Select
                value={theme}
                onValueChange={(value) => {
                  setPreferencesFeedback(null);
                  void setThemePersisted(value as ThemePreference).catch(() => {
                    setPreferencesFeedback(
                      "Your theme could not be saved on the server. Please try again.",
                    );
                  });
                }}
              >
                <SelectTrigger id="theme-select" aria-label="Theme">
                  <SelectValue placeholder="Select theme" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="system">System</SelectItem>
                  <SelectItem value="light">Light</SelectItem>
                  <SelectItem value="dark">Dark</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                System follows your computer or phone setting.
              </p>
            </div>

            <div className="space-y-2">
              <Label htmlFor="default-page-select">Default page</Label>
              {preferencesQuery.isPending ? (
                <Skeleton className="h-9 w-full" />
              ) : (
                <Select
                  value={defaultPage}
                  onValueChange={(value) => {
                    setDefaultPage(value);
                    setPreferencesFeedback(null);
                    defaultPageMutation.mutate(value);
                  }}
                >
                  <SelectTrigger id="default-page-select" aria-label="Default page">
                    <SelectValue placeholder="Select default page" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="/">Dashboard</SelectItem>
                    <SelectItem value="/clients">Clients</SelectItem>
                    <SelectItem value="/downloads">Downloads</SelectItem>
                    <SelectItem value="/documents">Documents</SelectItem>
                    <SelectItem value="/income-tax">Income Tax</SelectItem>
                    <SelectItem value="/income-tax/proceedings">
                      Income Tax e-Proceedings
                    </SelectItem>
                    <SelectItem value="/income-tax/computation">
                      Computation of Income
                    </SelectItem>
                    <SelectItem value="/gst">GST</SelectItem>
                    <SelectItem value="/gst/proceedings">
                      GST Notices &amp; Orders
                    </SelectItem>
                    <SelectItem value="/tds">TDS</SelectItem>
                    <SelectItem value="/litigation">Litigation</SelectItem>
                    <SelectItem value="/litigation/drafting">
                      Litigation Drafting
                    </SelectItem>
                    <SelectItem value="/mail">Mail Docs</SelectItem>
                    <SelectItem value="/activity">Activity Log</SelectItem>
                    <SelectItem value="/help">Help</SelectItem>
                    <SelectItem value="/settings">Settings</SelectItem>
                  </SelectContent>
                </Select>
              )}
              <p className="text-xs text-muted-foreground">
                The page opened when you sign in to this browser.
              </p>
            </div>
          </div>

          {defaultPageMutation.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not save your preferences</AlertTitle>
              <AlertDescription>
                {errorText(defaultPageMutation.error, "Please try again.")}
              </AlertDescription>
            </Alert>
          ) : null}
          {preferencesFeedback ? (
            <Alert variant="success">
              <AlertDescription>{preferencesFeedback}</AlertDescription>
            </Alert>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Server and remote access</CardTitle>
          <CardDescription>
            Read-only details of this server. Port, network address, access
            token and email settings are managed in the desktop app.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div>
            <p className="font-medium">Local addresses</p>
            {overviewQuery.data?.local_urls?.length ? (
              <ul className="list-disc pl-5 font-mono text-xs">
                {overviewQuery.data.local_urls.map((url) => (
                  <li key={url}>{url}</li>
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground">
                {overviewQuery.isPending ? "Loading..." : "Not available."}
              </p>
            )}
          </div>
          <div>
            <p className="font-medium">Local network addresses</p>
            {overviewQuery.data?.lan_urls?.length ? (
              <ul className="list-disc pl-5 font-mono text-xs">
                {overviewQuery.data.lan_urls.map((url) => (
                  <li key={url}>{url}</li>
                ))}
              </ul>
            ) : (
              <p className="text-muted-foreground">
                Limited to this computer.
              </p>
            )}
          </div>
          <div>
            <p className="font-medium">Email sending</p>
            {mailOptionsQuery.isPending ? (
              <p className="text-muted-foreground">Loading...</p>
            ) : mailOptionsQuery.isError ? (
              <p className="text-muted-foreground">
                Could not read email settings.
              </p>
            ) : (
              <p className="text-muted-foreground">
                {mailOptionsQuery.data?.smtp_configured
                  ? "SMTP is configured in the desktop app."
                  : "SMTP is not configured yet. Configure it in the desktop app under Settings then Email Settings."}
                {mailOptionsQuery.data?.active_template
                  ? ` Active template: ${mailOptionsQuery.data.active_template}.`
                  : ""}{" "}
                <Link
                  to="/mail"
                  className="font-medium text-primary underline underline-offset-4 hover:no-underline"
                >
                  Open Mail Docs
                </Link>
              </p>
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Plugins</CardTitle>
          <CardDescription>
            Local plugins are enabled in the desktop app under Settings then Web
            Interface (LAN). Save and apply there to load or unload a plugin.
          </CardDescription>
        </CardHeader>
        <CardContent className="text-sm">
          {registryQuery.isPending ? (
            <p className="text-muted-foreground">Loading plugins...</p>
          ) : registryQuery.isError ? (
            <p className="text-muted-foreground">Could not load plugins.</p>
          ) : registryQuery.data?.plugins?.length ? (
            <ul className="list-disc space-y-1 pl-5">
              {registryQuery.data.plugins.map((plugin) => (
                <li key={plugin.id}>
                  <span className="font-medium">{plugin.name}</span>{" "}
                  <span className="font-mono text-xs text-muted-foreground">
                    ({plugin.id})
                  </span>
                  {plugin.description ? (
                    <span className="block text-xs text-muted-foreground">
                      {plugin.description}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-muted-foreground">
              No plugins are loaded. The sample plugin can be enabled from the
              desktop app.
            </p>
          )}
        </CardContent>
      </Card>

      <Alert>
        <Info aria-hidden="true" />
        <AlertTitle>About this server</AlertTitle>
        <AlertDescription className="space-y-1">
          <p>
            App version:{" "}
            <span className="font-medium">{appVersion ?? "—"}</span>
            {" · "}
            Sign-in mode:{" "}
            <span className="font-medium">
              {authMode === "token" ? "Token required" : "Open (no sign-in)"}
            </span>
          </p>
          <p>
            Server settings such as the port, network address (bind) and
            access token are managed in the desktop app under Settings.
            They cannot be changed from this web page.
          </p>
        </AlertDescription>
      </Alert>
    </div>
  );
}
