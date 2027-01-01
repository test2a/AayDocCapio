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

export interface ReturnStatusRow {
  pan: string;
  client_id: string;
  name: string;
  year: string;
  status: string;
  status_date: string;
  filing_date: string;
  ack_no: string;
  section: string;
  revised_section: string;
  refund_status: string;
}

export interface ReturnStatusResponse {
  years: string[];
  rows: ReturnStatusRow[];
}

export interface ChallanRecord {
  id: string;
  filename: string;
  client_id: string;
  client_label: string;
  client_name: string;
  year: string;
  status: string;
  doc_type: string;
  payment_type: string;
  size_label: string;
  modified: string;
  download_url: string;
}

export interface ChallanListResponse {
  challans: ChallanRecord[];
}

export interface GstFile {
  name: string;
  rel_path: string;
  format: string;
  size_label?: string;
}

export interface GstReturnRecord {
  report_code: string;
  report_title: string;
  gstin: string;
  fy_key: string;
  period_key: string;
  period_label: string;
  status: string;
  arn: string;
  filed_on: string;
  fetched_at: string;
  files: GstFile[];
}

export interface GstLedgerRecord {
  ledger_code: string;
  ledger_title: string;
  gstin: string;
  start: string;
  end: string;
  status: string;
  fetched_at: string;
  files: GstFile[];
}

export interface GstReportSpec {
  code: string;
  title: string;
  description: string;
  needs: string[];
  grain: string;
}

export interface GstOverviewResponse {
  client_id: string;
  fy: string;
  fy_choices: string[];
  gstins: string[];
  returns: GstReturnRecord[];
  ledgers: GstLedgerRecord[];
  reports: GstReportSpec[];
}

export interface GstPreviewTable {
  name: string;
  headers: string[];
  rows: Record<string, unknown>[];
}

export interface GstPreviewResponse {
  tables: GstPreviewTable[];
}

export interface LitigationMatter {
  id: string;
  client_pan: string;
  client_name: string;
  title: string;
  description: string;
  created: string;
}

export interface LitigationFee {
  id: string;
  matter_id: string;
  kind: string;
  label: string;
  amount: number;
  status: string;
  date: string;
  note: string;
}

export interface LitigationHistoryEntry {
  ts: string;
  action: string;
  label: string;
}

export interface LitigationOverviewResponse {
  matters: LitigationMatter[];
  fees: LitigationFee[];
  hearings: Record<string, string[]>;
  history: Record<string, LitigationHistoryEntry[]>;
  itat_cases: Array<Record<string, unknown>>;
  gstat_cases: Array<Record<string, unknown>>;
  cestat_cases: Array<Record<string, unknown>>;
  case_matter_map: Record<string, string>;
  case_overrides: Record<string, boolean>;
  doc_overrides: Record<string, Record<string, unknown>>;
}

export interface MailTemplateOption {
  name: string;
  subject: string;
}

export interface MailOptionsResponse {
  years: string[];
  templates: MailTemplateOption[];
  active_template: string;
  smtp_configured: boolean;
  firm_name: string;
}

export interface MailAttachment {
  name: string;
  size_label: string;
}

export interface MailClient {
  client_id: string;
  pan: string;
  name: string;
  email: string;
  cc: string;
  has_email: boolean;
  attachments: MailAttachment[];
}

export interface MailScanResponse {
  year_label: string;
  clients: MailClient[];
}

export interface MailSendResultRow {
  client_id: string;
  name: string;
  status: "sent" | "failed";
  message: string;
}

export interface MailSendResponse {
  results: MailSendResultRow[];
  sent: number;
  failed: number;
}

export interface ActivityResponse {
  email_log: string[];
  jobs: JobSummary[];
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
