export type AuthMode = "open" | "token";
export type ThemePreference = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  frontend_built: boolean;
  auth_mode: AuthMode;
  lan: boolean;
}

export interface Profile {
  id: string;
  name: string;
}

export interface SessionResponse {
  authenticated: boolean;
  auth_required: boolean;
  auth_mode: AuthMode;
  profile: Profile | null;
}

export interface MeResponse {
  authenticated: boolean;
  auth_mode: string;
  profile: Profile | null;
  is_open: boolean;
}

export interface NavItem {
  id: string;
  label: string;
  path: string;
  icon: string;
  available: boolean;
}

export interface NavResponse {
  items: NavItem[];
}

export interface WidgetSize {
  w: number;
  h: number;
}

export interface WidgetDefinition {
  id: string;
  title: string;
  description: string;
  kind: string;
  defaultSize: WidgetSize;
  minSize: WidgetSize;
  order: number;
}

export interface RegistryResponse {
  version: 1;
  widgets: WidgetDefinition[];
}

export interface OverviewResponse {
  client_count: number;
  active_jobs: number;
  queued_jobs: number;
  recent_jobs: unknown[];
  app_version: string;
  auth_mode: string;
  lan_urls: string[];
  local_urls: string[];
}

export interface PreferencesResponse {
  profile: Profile | null;
  theme: ThemePreference;
  default_page: string;
}

export interface BrandingResponse {
  app_name: string;
  firm_name: string;
  logo_url: string | null;
}
