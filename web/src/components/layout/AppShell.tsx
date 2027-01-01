import { useEffect, useRef } from "react";
import { NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  LogOut,
  Menu,
  PanelLeft,
  PanelLeftClose,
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
import { NavIcon } from "@/components/layout/NavIcon";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { usePreferences, useBranding, useNav } from "@/lib/hooks";
import { api } from "@/lib/api";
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

const FALLBACK_NAV: NavItem[] = [
  { id: "dashboard", label: "Dashboard", path: "/", icon: "layout-dashboard", available: true },
  { id: "clients", label: "Clients", path: "/clients", icon: "users", available: true },
  { id: "downloads", label: "Downloads", path: "/downloads", icon: "download", available: true },
  { id: "documents", label: "Documents", path: "/documents", icon: "files", available: true },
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

interface AppShellProps {
  profile: Profile;
  authMode: string;
  isTokenMode: boolean;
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
  return (
    <nav aria-label="Main" className="flex flex-col gap-1">
      {items.map((item) => (
        <NavLink
          key={item.id}
          to={item.path}
          end={item.path === "/"}
          title={collapsed ? item.label : undefined}
          aria-label={collapsed ? item.label : undefined}
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              "relative flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              collapsed && "justify-center px-2",
              isActive
                ? "bg-secondary text-foreground"
                : "text-muted-foreground hover:bg-muted hover:text-foreground",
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
              {!collapsed ? <span className="min-w-0 flex-1 truncate">{item.label}</span> : null}
              {!collapsed && !item.available ? (
                <Badge variant="outline" className="shrink-0">
                  Soon
                </Badge>
              ) : null}
            </>
          )}
        </NavLink>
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
  const items = navQuery.data?.items?.length ? navQuery.data.items : FALLBACK_NAV;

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

  return (
    <div className="min-h-screen bg-background">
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
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-card/95 px-4 backdrop-blur sm:px-6">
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
          <div className="ml-auto flex items-center gap-3">
            <ThemeToggle />
            <div className="flex items-center gap-2">
              <span
                aria-hidden="true"
                className="flex size-8 items-center justify-center rounded-full bg-accent text-xs font-semibold text-accent-foreground"
              >
                {initials(profile.name)}
              </span>
              <span className="hidden max-w-40 truncate text-sm font-medium sm:block">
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

        <main className="flex-1 px-4 py-6 sm:px-6">
          <Routes>
            <Route path="/" element={<DashboardPage profileName={profile.name} />} />
            <Route path="/clients" element={<ClientsPage />} />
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
        </main>
      </div>
    </div>
  );
}
