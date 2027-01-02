import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  Calendar,
  CalendarDays,
  Globe2,
  Info,
  Mail,
  Plug,
  RefreshCw,
  Save,
  SlidersHorizontal,
  User,
  type LucideIcon,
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
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import {
  queryKeys,
  useHealth,
  useOverview,
  usePreferences,
  useSettings,
} from "@/lib/hooks";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import type { Profile, ThemePreference } from "@/types";
import { AboutSection } from "./settings/AboutSection";
import { BackupSection } from "./settings/BackupSection";
import { CalendarSection } from "./settings/CalendarSection";
import { EmailSection } from "./settings/EmailSection";
import { EprocSection } from "./settings/EprocSection";
import { GeneralSection } from "./settings/GeneralSection";
import { McpSection } from "./settings/McpSection";
import { WebPluginsSection } from "./settings/WebPluginsSection";
import { YearsGroupsSection } from "./settings/YearsGroupsSection";

interface SettingsPageProps {
  profile: Profile;
  authMode: string;
}

type SectionId =
  | "profile"
  | "general"
  | "years"
  | "web"
  | "mcp"
  | "email"
  | "autofetch"
  | "calendar"
  | "backup"
  | "about";

const SECTIONS: Array<{
  id: SectionId;
  label: string;
  icon: LucideIcon;
}> = [
  { id: "profile", label: "Profile & appearance", icon: User },
  { id: "general", label: "General", icon: SlidersHorizontal },
  { id: "years", label: "Years & groups", icon: Calendar },
  { id: "web", label: "Web & plugins", icon: Globe2 },
  { id: "mcp", label: "MCP server", icon: Plug },
  { id: "email", label: "Email", icon: Mail },
  { id: "autofetch", label: "Auto-fetch", icon: RefreshCw },
  { id: "calendar", label: "Calendar", icon: CalendarDays },
  { id: "backup", label: "Backup", icon: Archive },
  { id: "about", label: "About", icon: Info },
];

function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function isSectionId(value: string | null): value is SectionId {
  return SECTIONS.some((section) => section.id === value);
}

function ProfileSection({ profile }: { profile: Profile }) {
  const queryClient = useQueryClient();
  const { theme, setThemePersisted } = useTheme();
  const preferencesQuery = usePreferences();

  const [displayName, setDisplayName] = useState(profile.name);
  const [nameFeedback, setNameFeedback] = useState<string | null>(null);
  const [defaultPage, setDefaultPage] = useState<string>("/");
  const [preferencesFeedback, setPreferencesFeedback] = useState<string | null>(
    null,
  );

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

  const savedName = profileMutation.isSuccess ? displayName.trim() : profile.name;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">
          Profile and appearance
        </h2>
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
              {profileMutation.isPending ? "Saving..." : "Save display name"}
            </Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            Appearance and start page
          </CardTitle>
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
          <p className="text-xs text-muted-foreground">
            Need to change SMTP, calendar, backup or auto-fetch settings? Pick a
            section from the list.{" "}
            <Link
              to="/help"
              className="font-medium text-primary underline underline-offset-4 hover:no-underline"
            >
              Open Help
            </Link>
            .
          </p>
        </CardContent>
      </Card>
    </div>
  );
}

export function SettingsPage({ profile, authMode }: SettingsPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const settingsQuery = useSettings();
  const overviewQuery = useOverview();
  const healthQuery = useHealth();

  const requested = searchParams.get("section");
  const activeSection: SectionId = isSectionId(requested)
    ? requested
    : "profile";

  const appVersion =
    overviewQuery.data?.app_version ?? healthQuery.data?.version ?? null;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="text-sm text-muted-foreground">
          Manage this server, your workspace and the desktop app settings.
          Changes are saved to the shared vault.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
        <nav
          aria-label="Settings sections"
          className="flex gap-1 overflow-x-auto pb-1 lg:sticky lg:top-6 lg:flex-col lg:self-start lg:overflow-visible lg:pb-0"
        >
          {SECTIONS.map((section) => {
            const Icon = section.icon;
            const active = activeSection === section.id;
            return (
              <button
                key={section.id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => setSearchParams({ section: section.id })}
                className={cn(
                  "flex shrink-0 items-center gap-2 rounded-md px-3 py-2 text-left text-sm transition-colors lg:w-full",
                  active
                    ? "bg-primary/10 font-medium text-primary"
                    : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                )}
              >
                <Icon className="size-4 shrink-0" aria-hidden="true" />
                <span className="whitespace-nowrap">{section.label}</span>
              </button>
            );
          })}
        </nav>

        <section
          aria-label={
            SECTIONS.find((section) => section.id === activeSection)?.label ??
            "Settings"
          }
          className="min-w-0 animate-page-in"
        >
          {activeSection === "profile" ? (
            <ProfileSection profile={profile} />
          ) : settingsQuery.isPending ? (
            <div className="space-y-4">
              <Skeleton className="h-7 w-48" />
              <Card>
                <CardHeader className="space-y-2">
                  <Skeleton className="h-5 w-40" />
                  <Skeleton className="h-4 w-72" />
                </CardHeader>
                <CardContent className="space-y-3">
                  <Skeleton className="h-10 w-full" />
                  <Skeleton className="h-10 w-full" />
                  <Skeleton className="h-10 w-32" />
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="space-y-2">
                  <Skeleton className="h-5 w-48" />
                  <Skeleton className="h-4 w-64" />
                </CardHeader>
                <CardContent>
                  <Skeleton className="h-24 w-full" />
                </CardContent>
              </Card>
            </div>
          ) : settingsQuery.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load settings</AlertTitle>
              <AlertDescription className="space-y-3">
                <p>
                  {errorText(settingsQuery.error, "Please try again.")}
                </p>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void settingsQuery.refetch()}
                >
                  Try again
                </Button>
              </AlertDescription>
            </Alert>
          ) : activeSection === "about" ? (
            <AboutSection appVersion={appVersion} authMode={authMode} />
          ) : settingsQuery.data ? (
            (() => {
              const data = settingsQuery.data;
              switch (activeSection) {
                case "general":
                  return <GeneralSection general={data.general} />;
                case "years":
                  return (
                    <YearsGroupsSection
                      years={data.assessment_years}
                      groups={data.groups}
                    />
                  );
                case "web":
                  return <WebPluginsSection web={data.web} />;
                case "mcp":
                  return <McpSection mcp={data.mcp} />;
                case "email":
                  return <EmailSection email={data.email} />;
                case "autofetch":
                  return (
                    <EprocSection
                      eproc={data.eproc_autofetch}
                      groups={data.groups}
                    />
                  );
                case "calendar":
                  return <CalendarSection calendar={data.calendar} />;
                case "backup":
                  return <BackupSection backup={data.backup} />;
                default:
                  return <ProfileSection profile={profile} />;
              }
            })()
          ) : null}
        </section>
      </div>
    </div>
  );
}
