import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  CalendarDays,
  ChevronRight,
  FilePenLine,
  LogOut,
  Menu,
  PanelLeft,
  PanelLeftClose,
  RefreshCw,
  Search,
  SunMoon,
  Users,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { CredentialAlerts } from "@/components/layout/CredentialAlerts";
import {
  CommandPalette,
  type CommandPaletteItem,
} from "@/components/layout/CommandPalette";
import { NavIcon } from "@/components/layout/NavIcon";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { useClients, usePreferences, useBranding, useNav } from "@/lib/hooks";
import { api } from "@/lib/api";
import { useTheme } from "@/lib/theme";
import { cn, initials } from "@/lib/utils";
import { useUiStore } from "@/store/ui-store";
import type { NavItem, Profile } from "@/types";
import { ActivityLogPage } from "@/pages/ActivityLogPage";
import { ClientsPage } from "@/pages/ClientsPage";
import { ComputationPage } from "@/pages/ComputationPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { DocumentsPage } from "@/pages/DocumentsPage";
import { DraftingPage } from "@/pages/DraftingPage";
import { DownloadsPage } from "@/pages/DownloadsPage";
import { GstPage } from "@/pages/GstPage";
import { GstProceedingsPage } from "@/pages/GstProceedingsPage";
import { HelpPage } from "@/pages/HelpPage";
import { IncomeTaxPage } from "@/pages/IncomeTaxPage";
import { IncomeTaxProceedingsPage } from "@/pages/IncomeTaxProceedingsPage";
import { LitigationPage } from "@/pages/LitigationPage";
import { MailDocsPage } from "@/pages/MailDocsPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { PlaceholderPage } from "@/pages/PlaceholderPage";
import { PluginPage } from "@/pages/PluginPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { TdsPage } from "@/pages/TdsPage";
import { WrongCredentialsPage } from "@/pages/WrongCredentialsPage";

const FALLBACK_NAV: NavItem[] = [
  { id: "dashboard", label: "Dashboard", path: "/", icon: "layout-dashboard", available: true },
  { id: "clients", label: "Clients", path: "/clients", icon: "users", available: true },
  { id: "income-tax", label: "Income Tax", path: "/income-tax", icon: "landmark", available: true },
  { id: "gst", label: "GST", path: "/gst", icon: "receipt", available: true },
  { id: "tds", label: "TDS", path: "/tds", icon: "percent", available: true },
  { id: "litigation", label: "Litigation", path: "/litigation", icon: "scale", available: true },
  { id: "mail", label: "Mail Docs", path: "/mail", icon: "mail", available: true },
  { id: "activity", label: "Activity Log", path: "/activity", icon: "activity", available: true },
  { id: "help", label: "Help", path: "/help", icon: "help", available: true },
  { id: "settings", label: "Settings", path: "/settings", icon: "settings", available: true },
];

const KNOWN_PATHS = new Set([
  "/",
  "/settings",
  "/clients",
  "/clients/wrong-credentials",
  "/downloads",
  "/documents",
  "/income-tax",
  "/income-tax/proceedings",
  "/income-tax/computation",
  "/gst",
  "/gst/proceedings",
  "/tds",
  "/litigation",
  "/litigation/drafting",
  "/mail",
  "/activity",
  "/help",
]);

const NAV_GROUPS: Array<{ id: string; label: string; ids: string[] }> = [
  { id: "overview", label: "Overview", ids: ["dashboard"] },
  {
    id: "clients",
    label: "Clients & mail",
    ids: ["clients", "mail"],
  },
  { id: "tax", label: "Tax & compliance", ids: ["income-tax", "gst", "tds"] },
  { id: "litigation", label: "Litigation", ids: ["litigation"] },
  { id: "system", label: "Workspace", ids: ["activity", "help", "settings"] },
];

const NAV_CHILDREN: Record<string, Array<{ label: string; path: string }>> = {
  "/income-tax": [
    { label: "Return status", path: "/income-tax" },
    { label: "e-Proceedings", path: "/income-tax/proceedings" },
    { label: "Computation", path: "/income-tax/computation" },
  ],
  "/gst": [
    { label: "Returns & ledgers", path: "/gst" },
    { label: "Notices & orders", path: "/gst/proceedings" },
  ],
  "/litigation": [
    { label: "Workbench", path: "/litigation" },
    { label: "Drafting", path: "/litigation/drafting" },
  ],
};

const ROUTE_LABELS: Record<string, string> = {
  "/clients/wrong-credentials": "Wrong credentials",
  "/income-tax/proceedings": "Income Tax e-Proceedings",
  "/income-tax/computation": "Computation of Income",
  "/gst/proceedings": "GST Notices & Orders",
  "/litigation/drafting": "Litigation Drafting",
};

interface AppShellProps {
  profile: Profile;
  authMode: string;
  isTokenMode: boolean;
}

function groupNavItems(items: NavItem[]) {
  const byId = new Map(items.map((item) => [item.id, item]));
  const assigned = new Set<string>();
  const groups: Array<{ id: string; label: string; items: NavItem[] }> = [];
  for (const group of NAV_GROUPS) {
    const groupItems = group.ids
      .map((id) => byId.get(id))
      .filter((item): item is NavItem => Boolean(item));
    groupItems.forEach((item) => assigned.add(item.id));
    if (groupItems.length > 0) {
      groups.push({ id: group.id, label: group.label, items: groupItems });
    }
  }
  const rest = items.filter((item) => !assigned.has(item.id));
  if (rest.length > 0) {
    groups.push({ id: "extensions", label: "Extensions", items: rest });
  }
  return groups;
}

function currentPageLabel(pathname: string, items: NavItem[]): string {
  if (ROUTE_LABELS[pathname]) return ROUTE_LABELS[pathname];
  const exact = items.find((item) => item.path === pathname);
  if (exact) return exact.label;
  const match = [...items]
    .filter((item) => item.path !== "/" && pathname.startsWith(`${item.path}/`))
    .sort((a, b) => b.path.length - a.path.length)[0];
  return match?.label ?? "Workspace";
}

function NavList({
  items,
  collapsed,
  onNavigate,
}: {
  items: NavItem[];
  collapsed: boolean;
  onNavigate?: () => void;
}) {
  const location = useLocation();
  const groups = useMemo(() => groupNavItems(items), [items]);

  return (
    <nav aria-label="Main" className="flex flex-col gap-4">
      {groups.map((group) => (
        <div key={group.id}>
          {!collapsed ? (
            <p className="mb-1.5 px-3 text-[11px] font-medium tracking-[0.04em] text-muted-foreground">
              {group.label}
            </p>
          ) : (
            <div className="mx-auto mb-2 h-px w-8 bg-border" aria-hidden="true" />
          )}
          <div className="flex flex-col gap-0.5">
            {group.items.map((item) => {
              const children = NAV_CHILDREN[item.path];
              const showChildren =
                !collapsed &&
                Boolean(children) &&
                (location.pathname === item.path ||
                  location.pathname.startsWith(`${item.path}/`));
              return (
                <div key={item.id}>
                  <NavLink
                    to={item.path}
                    end={item.path === "/"}
                    title={collapsed ? item.label : undefined}
                    aria-label={collapsed ? item.label : undefined}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cn(
                        "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        collapsed && "justify-center px-2",
                        isActive
                          ? "bg-secondary text-foreground"
                          : "text-muted-foreground hover:bg-muted/70 hover:text-foreground",
                        !item.available && "opacity-70",
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive ? (
                          <span
                            aria-hidden="true"
                            className="absolute left-0 top-1/2 h-5 w-1 -translate-y-1/2 rounded-r bg-accent"
                          />
                        ) : null}
                        <NavIcon name={item.icon} className="size-5 shrink-0" />
                        {!collapsed ? (
                          <span className="min-w-0 flex-1 truncate">{item.label}</span>
                        ) : null}
                        {!collapsed && !item.available ? (
                          <Badge variant="outline" className="shrink-0">
                            Soon
                          </Badge>
                        ) : null}
                      </>
                    )}
                  </NavLink>
                  {showChildren && children ? (
                    <div className="mb-1 ml-8 mt-0.5 flex flex-col gap-0.5 pl-1">
                      {children.map((child) => (
                        <NavLink
                          key={child.path}
                          to={child.path}
                          end
                          onClick={onNavigate}
                          className={({ isActive }) =>
                            cn(
                              "rounded-md px-2.5 py-1.5 text-xs transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                              isActive
                                ? "bg-primary/10 font-medium text-primary"
                                : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                            )
                          }
                        >
                          {child.label}
                        </NavLink>
                      ))}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );
}

export function AppShell({ profile, authMode, isTokenMode }: AppShellProps) {
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const sidebarCollapsed = useUiStore((state) => state.sidebarCollapsed);
  const toggleSidebar = useUiStore((state) => state.toggleSidebar);
  const mobileNavOpen = useUiStore((state) => state.mobileNavOpen);
  const setMobileNavOpen = useUiStore((state) => state.setMobileNavOpen);

  const navQuery = useNav();
  const brandingQuery = useBranding();
  const preferencesQuery = usePreferences();
  const clientsQuery = useClients();
  const { resolvedTheme, setThemePersisted } = useTheme();
  const [commandOpen, setCommandOpen] = useState(false);
  const items = navQuery.data?.items?.length ? navQuery.data.items : FALLBACK_NAV;
  const pageLabel = currentPageLabel(location.pathname, items);

  // Open the saved default page once, on first entry at the root route.
  const defaultPageApplied = useRef(false);
  useEffect(() => {
    if (defaultPageApplied.current) return;
    const defaultPage = preferencesQuery.data?.default_page;
    if (defaultPage && defaultPage !== "/" && location.pathname === "/") {
      defaultPageApplied.current = true;
      navigate(defaultPage, { replace: true });
    }
  }, [preferencesQuery.data, location.pathname, navigate]);

  const logoutMutation = useMutation({
    mutationFn: () => api.logout(),
    onSettled: async () => {
      queryClient.clear();
      await queryClient.invalidateQueries({ queryKey: ["auth-session"] });
      setMobileNavOpen(false);
    },
  });

  const extraRoutes = items.filter((item) => !KNOWN_PATHS.has(item.path));

  useEffect(() => {
    function handleShortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommandOpen((open) => !open);
      }
    }
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, []);

  const commandItems = useMemo<CommandPaletteItem[]>(() => {
    const quickPages: CommandPaletteItem[] = [
      {
        id: "quick-drafting",
        label: "Litigation drafting",
        hint: "Templates, editor, preview and snapshots",
        group: "Jump to",
        icon: <FilePenLine className="size-4" />,
        keywords: "draft document template petition reply",
        onSelect: () => navigate("/litigation/drafting"),
      },
      {
        id: "quick-calendar",
        label: "Litigation calendar",
        hint: "Reply deadlines, hearings and limitations",
        group: "Jump to",
        icon: <CalendarDays className="size-4" />,
        keywords: "deadline hearing due date",
        onSelect: () => navigate("/litigation?tab=calendar"),
      },
      {
        id: "quick-tax-downloads",
        label: "Tax downloads",
        hint: "Income Tax, GST and TDS download jobs",
        group: "Jump to",
        icon: <NavIcon name="download" className="size-4" />,
        keywords: "download documents 26as ais gst tds",
        onSelect: () => navigate("/income-tax?tab=downloads"),
      },
      {
        id: "quick-tax-documents",
        label: "Saved documents",
        hint: "Browse files saved on the server",
        group: "Jump to",
        icon: <NavIcon name="files" className="size-4" />,
        keywords: "files documents browse download",
        onSelect: () => navigate("/income-tax?tab=documents"),
      },
      {
        id: "quick-wrong-credentials",
        label: "Wrong credentials",
        hint: "Rejected portal sign-ins",
        group: "Jump to",
        icon: <NavIcon name="users" className="size-4" />,
        keywords: "wrong credentials password rejected portal login",
        onSelect: () => navigate("/clients/wrong-credentials"),
      },
      {
        id: "quick-eproc",
        label: "Income Tax e-Proceedings",
        hint: "Open notices, documents and appeals",
        group: "Jump to",
        icon: <NavIcon name="landmark" className="size-4" />,
        keywords: "proceedings notice order income tax",
        onSelect: () => navigate("/income-tax/proceedings"),
      },
      {
        id: "quick-computation",
        label: "Computation of Income",
        hint: "Build a computation from saved documents",
        group: "Jump to",
        icon: <NavIcon name="calculator" className="size-4" />,
        keywords: "income computation excel itr 26as ais",
        onSelect: () => navigate("/income-tax/computation"),
      },
      {
        id: "quick-gst-proceedings",
        label: "GST Notices & Orders",
        hint: "Track GST notices, orders and replies",
        group: "Jump to",
        icon: <NavIcon name="receipt" className="size-4" />,
        keywords: "gst notice order proceeding",
        onSelect: () => navigate("/gst/proceedings"),
      },
    ];

    const clientCommands: CommandPaletteItem[] = (clientsQuery.data?.clients ?? [])
      .slice(0, 100)
      .map((client) => ({
        id: `client-${client.id}`,
        label: client.name,
        hint: `${client.pan || "No PAN"}${client.group ? ` - ${client.group}` : ""}`,
        group: "Clients",
        icon: <Users className="size-4" />,
        keywords: `${client.pan} ${client.email} ${client.group} client`,
        onlyWhenSearch: true,
        onSelect: () =>
          navigate(`/clients?q=${encodeURIComponent(client.name)}`),
      }));

    const navCommands: CommandPaletteItem[] = items.map((item) => ({
      id: `nav-${item.id}`,
      label: item.label,
      hint: item.available ? "Open page" : "Not available in the web app yet",
      group: "Pages",
      icon: <NavIcon name={item.icon} className="size-4" />,
      keywords: `${item.path} ${item.id}`,
      onSelect: () => navigate(item.path),
    }));

    const actions: CommandPaletteItem[] = [
      {
        id: "action-theme",
        label: resolvedTheme === "dark" ? "Switch to light theme" : "Switch to dark theme",
        hint: "Change the colour theme now",
        group: "Actions",
        icon: <SunMoon className="size-4" />,
        keywords: "dark light mode appearance theme",
        onSelect: () => {
          void setThemePersisted(resolvedTheme === "dark" ? "light" : "dark").catch(
            () => undefined,
          );
        },
      },
      {
        id: "action-refresh",
        label: "Refresh data from this server",
        hint: "Reload the data shown on every page",
        group: "Actions",
        icon: <RefreshCw className="size-4" />,
        keywords: "reload sync server",
        onSelect: () => {
          void queryClient.invalidateQueries();
        },
      },
    ];

    if (isTokenMode) {
      actions.push({
        id: "action-signout",
        label: "Sign out of this browser",
        hint: "End this browser session",
        group: "Actions",
        icon: <LogOut className="size-4" />,
        keywords: "logout log out leave",
        onSelect: () => logoutMutation.mutate(),
      });
    }

    return [...quickPages, ...clientCommands, ...navCommands, ...actions];
  }, [
    clientsQuery.data?.clients,
    items,
    isTokenMode,
    logoutMutation,
    navigate,
    queryClient,
    resolvedTheme,
    setThemePersisted,
  ]);

  return (
    <div className="min-h-screen bg-background">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-primary-foreground focus:shadow-lg"
      >
        Skip to main content
      </a>
      {/* Desktop sidebar */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 hidden flex-col border-r bg-card transition-[width] duration-200 md:flex",
          sidebarCollapsed ? "w-16" : "w-64",
        )}
      >
        <div className={cn("border-b px-4 py-4", sidebarCollapsed && "px-2")}>
          {sidebarCollapsed ? (
            <img
              src="/brand/AayDoc-Capio-Logo.svg"
              alt={brandingQuery.data?.app_name || "AayDocCapio"}
              className="mx-auto h-8 w-8 object-contain"
              title={brandingQuery.data?.app_name || "AayDocCapio"}
            />
          ) : (
            <BrandLogo branding={brandingQuery.data} logoClassName="h-10" />
          )}
        </div>
        <div className="flex-1 overflow-y-auto p-2">
          {navQuery.isPending ? (
            <div className="space-y-2 p-2" aria-label="Loading navigation">
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-9 w-full" />
            </div>
          ) : (
            <NavList items={items} collapsed={sidebarCollapsed} />
          )}
        </div>
        <div className={cn("border-t p-2", sidebarCollapsed && "flex justify-center")}>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={toggleSidebar}
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!sidebarCollapsed}
            className="w-full"
          >
            {sidebarCollapsed ? (
              <PanelLeft aria-hidden="true" />
            ) : (
              <>
                <PanelLeftClose aria-hidden="true" />
                Collapse
              </>
            )}
          </Button>
        </div>
      </aside>

      {/* Mobile navigation drawer */}
      <Dialog open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
        <DialogContent className="left-0 top-0 h-full w-72 max-w-[85vw] translate-x-0 translate-y-0 rounded-none border-r p-0 animate-none sm:max-w-[85vw]">
          <div className="flex h-full flex-col">
            <div className="border-b px-4 py-4">
              <DialogTitle>
                <BrandLogo branding={brandingQuery.data} logoClassName="h-9" />
              </DialogTitle>
              <DialogDescription className="sr-only">
                Main navigation menu
              </DialogDescription>
            </div>
            <div className="flex-1 overflow-y-auto p-2">
              <NavList
                items={items}
                collapsed={false}
                onNavigate={() => setMobileNavOpen(false)}
              />
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <div className={cn("flex min-h-screen flex-col", sidebarCollapsed ? "md:pl-16" : "md:pl-64")}>
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b bg-card/90 px-4 backdrop-blur-md sm:px-6">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="md:hidden"
            aria-label="Open navigation menu"
            onClick={() => setMobileNavOpen(true)}
          >
            <Menu aria-hidden="true" />
          </Button>
          <div className="flex items-center gap-2 md:hidden">
            <span className="text-sm font-semibold">
              {brandingQuery.data?.app_name?.trim() || "AayDocCapio"}
            </span>
          </div>
          <div className="hidden min-w-0 items-center gap-2 md:flex">
            <span className="text-xs font-medium text-muted-foreground">Workspace</span>
            <ChevronRight className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span className="truncate text-sm font-medium">{pageLabel}</span>
          </div>
          <div className="ml-auto flex items-center gap-2 sm:gap-3">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setCommandOpen(true)}
              aria-label="Search pages and actions"
              className="gap-2 px-3 text-muted-foreground"
            >
              <Search aria-hidden="true" />
              <span className="hidden sm:inline">Search</span>
              <kbd className="hidden rounded border bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground lg:inline">
                Ctrl K
              </kbd>
            </Button>
            <ThemeToggle />
            <div className="hidden items-center gap-2 sm:flex">
              <span
                aria-hidden="true"
                className="flex size-9 items-center justify-center rounded-full bg-accent text-xs font-semibold text-accent-foreground"
              >
                {initials(profile.name)}
              </span>
              <span className="hidden max-w-40 truncate text-sm font-medium lg:block">
                {profile.name}
              </span>
            </div>
            {isTokenMode ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => logoutMutation.mutate()}
                disabled={logoutMutation.isPending}
              >
                <LogOut aria-hidden="true" />
                <span className="hidden sm:inline">Sign out</span>
              </Button>
            ) : null}
          </div>
        </header>

        <CredentialAlerts />

        <main
          id="main-content"
          tabIndex={-1}
          className="flex-1 px-4 py-6 focus-visible:outline-none sm:px-6 lg:px-8"
        >
          <div key={location.pathname} className="animate-page-in">
            <Routes>
              <Route path="/" element={<DashboardPage profileName={profile.name} />} />
              <Route path="/clients" element={<ClientsPage />} />
              <Route
                path="/clients/wrong-credentials"
                element={<WrongCredentialsPage />}
              />
              <Route path="/downloads" element={<DownloadsPage />} />
              <Route path="/documents" element={<DocumentsPage />} />
              <Route path="/income-tax" element={<IncomeTaxPage />} />
              <Route
                path="/income-tax/proceedings"
                element={<IncomeTaxProceedingsPage />}
              />
              <Route
                path="/income-tax/computation"
                element={<ComputationPage />}
              />
              <Route path="/gst" element={<GstPage />} />
              <Route path="/gst/proceedings" element={<GstProceedingsPage />} />
              <Route path="/tds" element={<TdsPage />} />
              <Route path="/litigation" element={<LitigationPage />} />
              <Route path="/litigation/drafting" element={<DraftingPage />} />
              <Route path="/mail" element={<MailDocsPage />} />
              <Route path="/activity" element={<ActivityLogPage />} />
              <Route path="/help" element={<HelpPage />} />
              <Route
                path="/settings"
                element={<SettingsPage profile={profile} authMode={authMode} />}
              />
              {extraRoutes.map((item) => (
                <Route
                  key={item.id}
                  path={item.path}
                  element={
                    item.dataEndpoint ? (
                      <PluginPage item={item} />
                    ) : (
                      <PlaceholderPage title={item.label} available={item.available} />
                    )
                  }
                />
              ))}
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </div>
        </main>
      </div>
      <CommandPalette
        open={commandOpen}
        onOpenChange={setCommandOpen}
        items={commandItems}
      />
    </div>
  );
}
