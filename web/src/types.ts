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
  dataEndpoint?: string;
  plugin?: string;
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
  dataEndpoint?: string;
  plugin?: string;
}

export interface PluginInfo {
  id: string;
  name: string;
  description: string;
}

export interface RegistryResponse {
  version: 1;
  widgets: WidgetDefinition[];
  plugins?: PluginInfo[];
}

export interface DocTypeOption {
  id: string;
  label: string;
}

export interface Client {
  id: string;
  name: string;
  pan: string;
  id_type: string;
  email: string;
  cc: string;
  group: string;
  gst_username: string;
  tds_username: string;
  enable_income_tax: boolean;
  enable_gst: boolean;
  enable_tds: boolean;
  credential_invalid: boolean;
  has_it_credential: boolean;
  has_birth_date: boolean;
  has_gst_credential: boolean;
  has_tds_credential: boolean;
}

export interface ClientInput {
  name: string;
  pan: string;
  dob?: string;
  password?: string;
  email?: string;
  cc?: string;
  group?: string;
  gst_username?: string;
  gst_password?: string;
  tds_username?: string;
  tds_password?: string;
  enable_income_tax?: boolean;
  enable_gst?: boolean;
  enable_tds?: boolean;
}

export interface ClientsMeta {
  groups: string[];
  doc_types: DocTypeOption[];
  years: string[];
}

export interface DeleteClientResponse {
  ok: boolean;
  deleted: number;
  message: string;
}

export interface ImportClientsResult {
  added: number;
  updated: number;
  errors: string[];
}

export type JobStatus = "queued" | "running" | "completed" | "stopped" | "failed";

export interface JobRow {
  id: string;
  client_id: string;
  name: string;
  pan_masked: string;
  year_label: string;
  status: string;
  terminal: boolean;
}

export interface JobLogLine {
  seq: number;
  ts: string;
  line: string;
}

export interface Job {
  id: string;
  kind: string;
  status: JobStatus;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  queue_position: number | null;
  client_count: number;
  year_labels: string[];
  doc_types: DocTypeOption[];
  progress: { done: number; total: number; percent: number };
  message: string;
  error: string;
  rows: JobRow[];
  logs: JobLogLine[];
  output_dir: string;
  can_stop: boolean;
}

/** List/overview form of a job: everything except the log tail (logs may be present). */
export type JobSummary = Omit<Job, "logs"> & { logs?: JobLogLine[] };

export interface JobsOptions {
  years: string[];
  doc_types: DocTypeOption[];
  output_dir: string;
  gate_busy: boolean;
  gate_message: string;
}

export interface CreateJobBody {
  client_ids: string[];
  years: string[];
  doc_types: string[];
}

export const TERMINAL_JOB_STATUSES: JobStatus[] = ["completed", "stopped", "failed"];

export function isTerminalJobStatus(status: string): boolean {
  return (TERMINAL_JOB_STATUSES as string[]).includes(status);
}

export interface OverviewResponse {
  client_count: number;
  active_jobs: number;
  queued_jobs: number;
  recent_jobs: JobSummary[];
  app_version: string;
  auth_mode: string;
  lan_urls: string[];
  local_urls: string[];
}

export interface FileFolder {
  id: string;
  label: string;
  folder_name: string;
  client_folder: string;
  file_count: number;
  total_size: number;
  total_size_label: string;
}

export interface FilesFoldersResponse {
  client_id: string;
  root_configured: boolean;
  folders: FileFolder[];
}

export interface FileEntry {
  name: string;
  relative_path: string;
  size: number;
  size_label: string;
  modified: string;
  ext: string;
  can_convert: boolean;
}

export interface FilesListResponse {
  folder: string;
  files: FileEntry[];
}

export interface ConvertFileBody {
  client_id: string;
  folder: string;
  path: string;
}

export interface ConvertFileResponse {
  ok: boolean;
  message: string;
  created: string[];
  files: FileEntry[];
}

export interface DashboardLayoutItem {
  id: string;
  w: number;
  h: number;
  order: number;
  hidden: boolean;
}

export interface DashboardLayout {
  widgets: DashboardLayoutItem[];
}

export interface PreferencesResponse {
  profile: Profile | null;
  theme: ThemePreference;
  default_page: string;
  dashboard?: DashboardLayout | null;
}

export interface PluginPageData {
  title?: string;
  markdown?: string;
  items?: string[];
  value?: string | number;
  hint?: string;
}

export interface BrandingResponse {
  app_name: string;
  firm_name: string;
  logo_url: string | null;
}
