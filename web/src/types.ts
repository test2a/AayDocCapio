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

export type CredentialPortal = "income_tax" | "gst" | "tds";

export interface WrongCredentialItem {
  client_id: string;
  name: string;
  pan: string;
  gst_username: string;
  tds_username: string;
  client_key: string;
  portal: CredentialPortal | string;
  portal_label: string;
  username: string;
  flagged_at: string;
  last_attempt: string;
  reason: string;
  legacy: boolean;
}

export interface WrongCredentialsResponse {
  items: WrongCredentialItem[];
  count: number;
  client_count: number;
}

export interface WrongCredentialEntry {
  client_id: string;
  client_key: string;
  portal: string;
}

export interface ClearWrongCredentialsResponse {
  ok: boolean;
  cleared: number;
  skipped: Array<{
    client_id: string;
    client_key: string;
    portal: string;
    reason: string;
  }>;
}

export interface CredentialImportReportRow {
  row: number;
  client: string;
  portal: string;
  reason?: string;
  client_id?: string;
  message?: string;
}

export interface CredentialImportResponse {
  updated: CredentialImportReportRow[];
  unmatched: CredentialImportReportRow[];
  invalid: CredentialImportReportRow[];
  counts: {
    updated: number;
    unmatched: number;
    invalid: number;
  };
}

export interface DeleteClientResponse {
  ok: boolean;
  deleted: number;
  message: string;
}

export type ClientHistoryCategory =
  | "not_run"
  | "downloaded"
  | "failed"
  | "partial"
  | "queued"
  | "other"
  | string;

export interface ClientHistoryEntry {
  status: string;
  status_label: string;
  category: ClientHistoryCategory;
  ts?: string;
}

export interface ClientHistoryDocEntry extends ClientHistoryEntry {
  doc_type: string;
  label: string;
}

export interface ClientHistorySummary extends ClientHistoryEntry {
  ts: string;
  breakdown: ClientHistoryDocEntry[];
  credential_invalid: boolean;
}

export interface ClientsHistoryResponse {
  year: string;
  years: string[];
  clients: Record<string, ClientHistorySummary>;
}

export interface ClientHistoryDetail {
  client: { id: string; name: string; pan: string };
  downloads: { year: string; entries: ClientHistoryDocEntry[] }[];
  runs: { year: string; entries: { ts: string; status: string }[] }[];
  total_runs: number;
}

export interface BulkGroupClientsResponse {
  updated: number;
  group: string;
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
  filed?: boolean | null;
  revised?: boolean | null;
  rectified?: boolean | null;
  e_verified?: boolean | null;
  processed?: boolean | null;
  everify_pending?: boolean | null;
}

export interface ReturnStatusYearOption {
  value: string;
  label: string;
}

export interface ReturnStatusResponse {
  years: string[];
  year_options?: ReturnStatusYearOption[];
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

export interface GstFetchReportOption {
  code: string;
  display: string;
  group: string;
  requires_filing: boolean;
}

export interface GstFetchPeriodOption {
  key: string;
  label: string;
}

export interface GstFetchOptionsResponse {
  client_id: string;
  gst_ready: boolean;
  fy: string;
  fy_choices: string[];
  returns: GstFetchReportOption[];
  ledgers: GstFetchReportOption[];
  periods: GstFetchPeriodOption[];
  full_year: { key: string; label: string };
}

export interface GstFetchBody {
  client_id: string;
  fy: string;
  report_codes: string[];
  period_keys?: string[];
  full_year?: boolean;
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

export interface LitigationCase {
  uid: string;
  module: string;
  module_label: string;
  native_id: string;
  client_pan: string;
  client_name: string;
  title: string;
  assessment_year: string;
  status: string;
  urgency: string;
  case_type: string;
  matter_id: string;
  closed: boolean;
  replied: boolean;
  ignored: boolean;
  issued: string;
  due: string;
  issued_date: string;
  due_date: string;
  limitation: string;
  limitation_date: string;
  has_limitation: boolean;
  is_open: boolean;
}

export interface LitigationEvent {
  eid: string;
  case_uid: string;
  module: string;
  module_label: string;
  kind: string;
  kind_label: string;
  title: string;
  date: string;
  state: string;
  urgency: string;
  native_doc_id: string;
  visible: boolean;
}

export interface LitigationKpis {
  total: number;
  open: number;
  overdue: number;
  due7: number;
  hearing: number;
  closed: number;
  matters: number;
  linked_cases: number;
  ignored: number;
  under_appeal: number;
  fee_outstanding: number;
  module_counts: Record<string, number>;
}

export interface LitigationBreakdown {
  module_counts: Record<string, number>;
  under_appeal: number;
  matters: number;
  ignored: number;
  linked_cases: number;
}

export interface FeeTotals {
  fee: number;
  billing: number;
  reimbursement: number;
  agreed: number;
  billed: number;
  received: number;
  outstanding: number;
  reimbursed: number;
}

export interface LitigationOverviewResponse {
  matters: LitigationMatter[];
  fees: LitigationFee[];
  fee_totals: Record<string, FeeTotals>;
  all_fee_totals: FeeTotals;
  hearings: Record<string, string[]>;
  history: Record<string, LitigationHistoryEntry[]>;
  itat_cases: Array<Record<string, unknown>>;
  gstat_cases: Array<Record<string, unknown>>;
  cestat_cases: Array<Record<string, unknown>>;
  case_matter_map: Record<string, string>;
  case_overrides: Record<string, boolean>;
  doc_overrides: Record<string, Record<string, unknown>>;
  cases: LitigationCase[];
  events: LitigationEvent[];
  kpis: LitigationKpis;
  breakdown: LitigationBreakdown;
  module_labels: Record<string, string>;
  event_kind_labels: Record<string, string>;
}

export type LitigationTribunalModule = "itat" | "gstat" | "cestat";
export type LitigationTribunalOption = [string, string];

export interface LitigationTribunalOptions {
  itat: {
    bench: LitigationTribunalOption[];
    appeal_type: LitigationTribunalOption[];
  };
  gstat: {
    bench: LitigationTribunalOption[];
    case_type: LitigationTribunalOption[];
    search_type: LitigationTribunalOption[];
    fetched: string;
  };
  cestat: {
    bench: LitigationTribunalOption[];
    search_by: LitigationTribunalOption[];
    case_type: LitigationTribunalOption[];
  };
}

export interface LitigationTribunalCase {
  id: string;
  bench?: string;
  bench_label?: string;
  appeal_type?: string;
  appeal_type_label?: string;
  appeal_number?: string;
  appeal_number_raw?: string;
  case_type?: string;
  case_type_label?: string;
  search_type?: string;
  search_type_label?: string;
  search_value?: string;
  search_by?: string;
  search_by_label?: string;
  number?: string;
  year?: string;
  client_name?: string;
  notes?: string;
  client_pan_masked?: string;
  name?: string;
  respondent?: string;
  court?: string;
  filing_no?: string;
  case_no?: string;
  diary_no?: string;
  parties_raw?: string;
  case_status?: string;
  next_hearing?: string;
  last_fetched?: string;
  details_url?: string;
  [key: string]: unknown;
}

export interface LitigationTribunalFetchResponse {
  ok: boolean;
  module: LitigationTribunalModule;
  case_id: string;
  reason: string;
  message: string;
  fields?: string[];
  changed?: boolean;
  case?: LitigationTribunalCase | null;
}

export interface DraftingTemplate {
  code: string;
  title: string;
  forum: string;
  description: string;
  fields: string[];
  body: string;
}

export interface DraftingStandard {
  id: string;
  title: string;
  kind: string;
  text: string;
}

export interface DraftingDraftSummary {
  id: string;
  title: string;
  case_uid: string;
  matter_id: string;
  template_code: string;
  created: string;
  updated: string;
  word_count: number;
  preview: string;
}

export interface DraftingSnapshotSummary {
  id: string;
  label: string;
  created: string;
}

export interface DraftingDraft {
  id: string;
  title: string;
  case_uid: string;
  matter_id: string;
  template_code: string;
  content: string;
  created: string;
  updated: string;
  word_count: number;
  snapshots: DraftingSnapshotSummary[];
}

export interface DraftingOverviewResponse {
  templates: DraftingTemplate[];
  standards: DraftingStandard[];
  drafts: DraftingDraftSummary[];
}

export interface MailTemplateOption {
  name: string;
  subject: string;
}

export interface MailOptionsResponse {
  years: string[];
  templates: MailTemplateOption[];
  active_template: string;
  active_template_subject?: string;
  active_template_body?: string;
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

export interface MailClientOverride {
  client_id: string;
  email?: string;
  cc?: string;
}

export interface ActivityResponse {
  email_log: string[];
  app_log: string[];
  jobs: JobSummary[];
}

export interface EprocDoc {
  id: string;
  kind: string;
  title: string;
  section: string;
  issued: string;
  served: string;
  reply_deadline: string;
  urg: string;
  triggered_by: string;
  remands: string;
  parent: string;
  note: string;
  files: string[];
  inferred: Record<string, unknown>;
  status: string;
  responded: boolean;
  viewed_by_ao: string;
  responded_on: string;
  responses: Array<Record<string, unknown>>;
  din: string;
}

export interface EprocAppealStep {
  label: string;
  date: string;
  done: boolean;
}

export interface EprocAppeal {
  id: string;
  forum: string;
  against: string;
  filed: string;
  status: string;
  grounds: string;
  steps: EprocAppealStep[];
}

export interface EprocHearing {
  notice_ref: string;
  vc_datetime: string;
  status: string;
  reason: string;
  request_date: string;
  itd_response_date: string;
  recording_url: string;
  join_link: string;
  vc_password: string;
  files: string[];
}

export interface EprocAssessee {
  name: string;
  pan: string;
  email: string;
  phone: string;
  ward: string;
  umbrella: string;
}

export interface EprocLimitation {
  key: string;
  title: string;
  provision: string;
  due_date: string;
  status: string;
  elapsed_pct: number;
  source_doc: string;
}

export interface EprocCase {
  id: string;
  pan: string;
  name: string;
  ays: string[];
  case_open: boolean;
  remanded: boolean;
  assessee: EprocAssessee;
  docs: EprocDoc[];
  appeals: EprocAppeal[];
  proc_name: string;
  year_label: string;
  downloaded_at: string;
  inferred_links: boolean;
  hearings: EprocHearing[];
  vc_requestable: boolean;
  owner: string;
  represented: boolean;
  limitations: EprocLimitation[];
  doc_counts: Record<string, number>;
  related_ids: string[];
}

export interface EprocKpis {
  cases: number;
  open_cases: number;
  fresh_notices: number;
  due7: number;
  due15: number;
  under_appeal: number;
  closed_by_order: number;
  remanded: number;
  overdue_limitations: number;
  awaiting_reply?: number;
}

export interface EprocRadarRow {
  today: number;
  d7: number;
  d15: number;
  d30: number;
}

export interface EprocProceedingsResponse {
  cases: EprocCase[];
  kpis: EprocKpis;
  radar: Record<string, EprocRadarRow>;
  sections: string[];
}

export interface GstProcDoc {
  id: string;
  kind: string;
  title: string;
  label: string;
  files: string[];
}

export interface GstTimelineEntry {
  key: string;
  case_id: string;
  kind: string;
  title: string;
  date_text: string;
  status: string;
  files: string[];
  parent: string;
  source: string;
  note: string;
}

export interface GstLimitation {
  key: string;
  title: string;
  provision: string;
  due_date: string;
  status: string;
  elapsed_pct: number;
  source_doc: string;
  basis: string;
}

export interface GstCaseBrief {
  id: string;
  title: string;
  reference: string;
  status: string;
  is_order: boolean;
  issued: string;
  case_open: boolean;
}

export interface GstProceedingCase {
  id: string;
  client_key: string;
  client_name: string;
  gstin: string;
  trade_name: string;
  notice_type: string;
  title: string;
  reference: string;
  description: string;
  section: string;
  issued: string;
  issued_raw: string;
  due: string;
  due_raw: string;
  raw_status: string;
  status: string;
  responded: boolean;
  is_order: boolean;
  amount: string;
  amount_value: number;
  doc_id: string;
  app_def_id: string;
  case_id: string;
  order_id: string;
  reply_id: string;
  detail_url: string;
  arn: string;
  appln_cd: string;
  case_source: string;
  downloaded_at: string;
  legacy_ref_id: boolean;
  case_open: boolean;
  remanded: boolean;
  portal_closed: boolean;
  chain_key: string;
  detail_kind: string;
  hearing_date: string;
  reply_due_date: string;
  payment_due_date: string;
  order_date: string;
  period_from: string;
  period_to: string;
  case_tpe_cd: string;
  case_type_name: string;
  has_appeal_order: boolean;
  has_appeal: boolean;
  linked_case_ref: string;
  linked_order: GstCaseBrief | null;
  chains: GstCaseBrief[];
  docs: GstProcDoc[];
  history: GstTimelineEntry[];
  limitations: GstLimitation[];
}

export interface GstProceedingsKpis {
  total: number;
  open: number;
  orders: number;
  files: number;
  demand: number;
  notices: number;
  limitations: number;
  cases: number;
  open_cases: number;
  fresh_notices: number;
  due7: number;
  due15: number;
  overdue: number;
  under_appeal: number;
  closed_by_order: number;
  remanded: number;
  replied: number;
  overdue_limitations: number;
}

export interface GstProceedingsResponse {
  cases: GstProceedingCase[];
  kpis: GstProceedingsKpis;
  notice_types: string[];
}

export interface GstProceedingsActionResponse {
  action: string;
  changed: number;
  message: string;
}

export type ProceedingsSyncModule = "it" | "gst";
export type ProceedingsSyncOutcome =
  | "success"
  | "failed"
  | "partial"
  | "empty";

export interface ProceedingsSyncUpdate {
  id: string;
  label: string;
  change: "new" | "updated" | string;
  changes: string[];
}

export interface ProceedingsSyncClientRow {
  client_id: string;
  name: string;
  pan_masked: string;
  outcome: ProceedingsSyncOutcome;
  message: string;
}

export interface ProceedingsSyncErrorRow {
  client_id: string;
  name: string;
  message: string;
}

export interface ProceedingsSyncSuccessRow {
  client_id: string;
  name: string;
  message: string;
}

export interface ProceedingsSyncCounts {
  clients: number;
  success: number;
  partial: number;
  empty: number;
  failed: number;
  updates: number;
  new_cases: number;
  updated_cases: number;
}

export interface ProceedingsSyncRun {
  id: string;
  job_id: string;
  module: ProceedingsSyncModule;
  started_at: string;
  finished_at: string;
  status: "completed" | "stopped" | "failed" | string;
  year_label: string;
  counts: ProceedingsSyncCounts;
  clients: ProceedingsSyncClientRow[];
  updates: ProceedingsSyncUpdate[];
  errors: ProceedingsSyncErrorRow[];
  successes: ProceedingsSyncSuccessRow[];
}

export interface ProceedingsSyncHistoryResponse {
  runs: ProceedingsSyncRun[];
  active_job_id: string;
}

export interface ProceedingsSyncStartBody {
  client_ids?: string[];
  year_label?: string;
}

export interface ProceedingsSyncStartResponse {
  job: Job;
}

export interface ComputationYearOption {
  label: string;
  year_type: "AY" | "TY";
  value: string;
}

export interface ComputationOptionsResponse {
  years: ComputationYearOption[];
}

export interface ComputationCoverage {
  itr_found: boolean;
  itr_filings: string[];
  statement_found: boolean;
  statement_kind: string;
  ais_found: boolean;
  tis_found: boolean;
  gaps: string[];
  description: string;
}

export interface ComputationRow {
  section: string;
  label: string;
  amount: number;
  source: string;
}

export interface ComputationReconciliationRow {
  kind: string;
  key: string;
  label: string;
  itr_amount: number | null;
  source_amount: number | null;
  difference: number;
  state: string;
}

export interface ComputationResponse {
  available: boolean;
  client_id: string;
  client_name: string;
  year_type: string;
  value: string;
  label: string;
  coverage: ComputationCoverage;
  message: string;
  rows_a: ComputationRow[];
  rows_b: ComputationRow[];
  reconciliation: ComputationReconciliationRow[];
  ais_item_count: number;
  gaps: string[];
  download_url: string;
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

export interface SettingsGeneral {
  headless: boolean;
  auto_minimise: boolean;
  show_splash: boolean;
  output_folder_configured: boolean;
}

export interface SettingsYearEntry {
  label: string;
  enabled: boolean;
  year: {
    AY?: string;
    TY?: string;
    FY?: string;
  };
}

export interface SettingsGroup {
  name: string;
  client_count: number;
}

export interface SettingsWeb {
  enabled: boolean;
  port: number;
  bind_mode: string;
  access_mode: string;
  plugins: string[];
  sample_plugin_enabled: boolean;
  token_configured: boolean;
  current: {
    url: string;
    bind_mode: string;
    lan: boolean;
    port: number;
    auth_mode: string;
  };
  restart_required: boolean;
}

export interface SettingsEmailTemplate {
  name: string;
  subject: string;
  body: string;
  docs: Record<string, boolean>;
}

export interface SettingsEmail {
  smtp_host: string;
  smtp_port: number;
  smtp_user: string;
  smtp_from: string;
  smtp_encryption: string;
  firm_name: string;
  bcc_addresses: string;
  has_password: boolean;
  templates: SettingsEmailTemplate[];
  active_template: string;
  document_options: DocTypeOption[];
}

export interface SettingsEproc {
  enabled: boolean;
  run_time: string;
  active_days: number[];
  scope: "all" | "group" | "pan";
  scope_groups: string[];
  scope_pans: string[];
  distribution: "every_day" | "distribute";
  distribute_days: number;
  split_boundary: "client_count" | "group";
  alternate_cases: boolean;
  clients_per_day: number;
  client_cooldown_sec: number;
  doc_cooldown_sec: number;
  jitter_sec: number;
  run_budget_min: number;
  backoff_min: number;
  on_backoff_action: "resume_same_evening" | "next_day";
  timeout_retries: number;
  stop_keeps_remainder: boolean;
  fetch_income_tax: boolean;
  fetch_gst: boolean;
  fetch_itat: boolean;
  fetch_gstat: boolean;
  fetch_cestat: boolean;
  last_run_finished: string;
  last_run_summary: Record<string, number>;
  next_run_at: string;
  rotation_cursor: number;
  split_phase: number;
  queue_remaining: string[];
  backoff_until: string;
}

export interface SettingsCalendarProvider {
  key: string;
  name: string;
  server: string;
}

export interface SettingsCalendar {
  status: string;
  caldav: {
    enabled: boolean;
    provider: string;
    server_url: string;
    username: string;
    has_password: boolean;
    url: string;
    name: string;
    hide_details: boolean;
    include_pan: boolean;
    auto_sync: boolean;
    last_sync: string;
    last_status: string;
  };
  ntfy: {
    enabled: boolean;
    url: string;
    topic: string;
    secret_mode: string;
    has_secret: boolean;
    priority: string;
    notify_days: number[];
    notify_morning: boolean;
    last_status: string;
  };
  google: {
    enabled: boolean;
    client_id: string;
    has_client_secret: boolean;
    has_refresh_token: boolean;
    has_access_token: boolean;
    email: string;
    calendar_id: string;
    calendar_name: string;
    hide_details: boolean;
    include_pan: boolean;
    auto_sync: boolean;
    last_sync: string;
    last_status: string;
  };
  providers: SettingsCalendarProvider[];
  ntfy_priorities: string[];
}

export interface SettingsBackup {
  destination_configured: boolean;
  destination_label: string;
  repository_exists: boolean;
  used_bytes: number;
  snapshot_count: number;
  chain_count: number;
  problems: string[];
  enabled: boolean;
  frequency: string;
  run_time: string;
  weekdays: number[];
  every_n_days: number;
  every_n_hours: number;
  full_every_n: number;
  full_every_days: number;
  max_size_mb: number;
  keep_chains: number;
  max_age_days: number;
  include_documents: boolean;
  include_logs: boolean;
  include_deleted_clients: boolean;
  extra_includes_count: number;
  extra_excludes_count: number;
  encryption_enabled: boolean;
  notify: boolean;
  catch_up_missed: boolean;
  last_run_at: string;
  last_result: string;
  next_run_at: string;
  warnings: string[];
  frequencies: string[];
  weekday_labels: string[];
}

export interface EmailImportSummary {
  smtp_imported: boolean;
  templates_added: number;
  templates_updated: number;
}

export interface SettingsMcp {
  enabled: boolean;
  port: number;
  write_enabled: boolean;
  full_data_enabled: boolean;
  allow_credentials: boolean;
  running: boolean;
  host: string;
  url: string;
  connected_clients: number;
  effective_write_enabled: boolean;
  effective_full_data_enabled: boolean;
  effective_credentials_enabled: boolean;
  token_configured: boolean;
  managed: boolean;
  error: string;
  client_config: {
    http: Record<string, unknown>;
    stdio: Record<string, unknown>;
  };
  snippet: string;
  restart_required: boolean;
}

export interface SettingsResponse {
  general: SettingsGeneral;
  assessment_years: SettingsYearEntry[];
  groups: SettingsGroup[];
  web: SettingsWeb;
  mcp: SettingsMcp;
  email: SettingsEmail;
  eproc_autofetch: SettingsEproc;
  calendar: SettingsCalendar;
  backup: SettingsBackup;
  email_import?: EmailImportSummary;
  backup_result?: BackupRunResult;
  calendar_sync?: CalendarSyncResult;
  google_connect?: GoogleConnectResult;
}

export interface BackupRunResult {
  ok: boolean;
  cancelled: boolean;
  skipped: boolean;
  snapshot_id: string;
  filename: string;
  backup_type: string;
  size_bytes: number;
  file_count: number;
  changed_files: number;
  deleted_files: number;
  total_files: number;
  document_count: number;
  client_count: number;
  duration_s: number;
  message: string;
  warnings: string[];
  purge: {
    summary: string;
    freed_bytes: number;
    deleted_snapshots: number;
    deleted_chains: number;
    warnings: string[];
  };
}

export interface BackupSnapshot {
  snapshot_id: string;
  backup_type: string;
  created_at: string;
  size_bytes: number;
  file_count: number;
  client_count: number;
  document_count: number;
  chain_id: string;
  sequence: number;
  encryption: string;
}

export interface BackupRepositoryResponse {
  exists: boolean;
  used_bytes: number;
  snapshot_count: number;
  chain_count: number;
  problems: string[];
  free_bytes: number;
  snapshots: BackupSnapshot[];
}

export interface BackupPurgePlan {
  is_empty: boolean;
  summary: string;
  delete_chain_ids: string[];
  delete_snapshot_ids: string[];
  freed_bytes: number;
  remaining_bytes: number;
  warnings: string[];
}

export interface BackupRestorePlan {
  snapshot_id: string;
  backup_type: string;
  created_at: string;
  scope: string;
  file_count: number;
  document_count: number;
  total_bytes: number;
  conflict_count: number;
  deletion_count: number;
  needed_bytes: number;
  warnings: string[];
  summary: string;
}

export interface BackupRestoreResult {
  ok: boolean;
  cancelled: boolean;
  snapshot_id: string;
  restored_files: number;
  restored_bytes: number;
  removed_files: number;
  documents_restored: number;
  settings_restored: number;
  warnings: string[];
  message: string;
  restart_required: boolean;
}

export interface CaldavCalendarOption {
  name: string;
  url: string;
}

export interface CalendarSyncResult {
  caldav: {
    status: string;
    timestamp: string;
    created: number;
    updated: number;
    removed: number;
    error_count: number;
    first_error: string;
  } | null;
  caldav_error: string;
  google: {
    status: string;
    timestamp: string;
    created: number;
    updated: number;
    removed: number;
    error_count: number;
    first_error: string;
    calendar_id: string;
  } | null;
  google_error: string;
  ntfy: { sent: boolean; status: string; count: number } | null;
  ntfy_error: string;
  messages: string[];
}

export interface GoogleConnectResult {
  state: string;
  message: string;
  email: string;
  calendar_id?: string;
  calendar_name?: string;
}


export interface UpdateCheckResponse {
  current_version: string;
  latest_version: string;
  update_available: boolean;
  release_url: string;
  status: string;
  message: string;
}
