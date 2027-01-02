import type {
  ActivityResponse,
  BackupPurgePlan,
  BackupRepositoryResponse,
  BackupRestorePlan,
  BackupRestoreResult,
  BrandingResponse,
  BulkGroupClientsResponse,
  CaldavCalendarOption,
  ChallanListResponse,
  ClearWrongCredentialsResponse,
  Client,
  ClientHistoryDetail,
  ClientInput,
  ClientsHistoryResponse,
  ClientsMeta,
  ComputationOptionsResponse,
  CredentialImportResponse,
  ComputationResponse,
  ConvertFileBody,
  ConvertFileResponse,
  CreateJobBody,
  DashboardLayout,
  DeleteClientResponse,
  DraftingDraft,
  DraftingOverviewResponse,
  EprocProceedingsResponse,
  FilesFoldersResponse,
  FilesListResponse,
  GstFetchBody,
  GstFetchOptionsResponse,
  GstOverviewResponse,
  GstPreviewResponse,
  GstProceedingsActionResponse,
  GstProceedingsResponse,
  HealthResponse,
  LitigationFee,
  LitigationHistoryEntry,
  LitigationMatter,
  LitigationOverviewResponse,
  LitigationTribunalCase,
  LitigationTribunalFetchResponse,
  LitigationTribunalModule,
  LitigationTribunalOptions,
  MailClientOverride,
  MailOptionsResponse,
  MailScanResponse,
  MailSendResponse,
  ImportClientsResult,
  Job,
  JobSummary,
  JobsOptions,
  MeResponse,
  NavResponse,
  OverviewResponse,
  PreferencesResponse,
  ProceedingsSyncHistoryResponse,
  ProceedingsSyncStartBody,
  ProceedingsSyncStartResponse,
  Profile,
  RegistryResponse,
  ReturnStatusResponse,
  SessionResponse,
  SettingsResponse,
  SettingsYearEntry,
  ThemePreference,
  UpdateCheckResponse,
  WrongCredentialEntry,
  WrongCredentialsResponse,
} from "@/types";

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

type UnauthorizedHandler = () => void;

let unauthorizedHandler: UnauthorizedHandler | null = null;

/** Register the app-level reaction to a 401 (route back to the login screen). */
export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  /** Multipart upload body. Content-Type is left to the browser when set. */
  formData?: FormData;
  /** Skip the global 401 handler (used for endpoints probed while signed out). */
  skipUnauthorizedHandler?: boolean;
}

function plainMessage(status: number, detail?: string): string {
  if (detail && detail.trim().length > 0) return detail;
  if (status === 401) return "Your session has ended. Please sign in again.";
  if (status === 403) return "You do not have permission to do that.";
  if (status === 404) return "That page or item was not found on the server.";
  if (status === 429) return "Too many attempts. Wait a moment, then try again.";
  if (status >= 500) return "The server ran into a problem. Please try again in a moment.";
  if (status === 0) return "Could not reach the server. Check that AayDocCapio is running, then try again.";
  return "Something went wrong. Please try again.";
}

async function parseBody(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

function detailOf(data: unknown): string | undefined {
  if (data !== null && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail?: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      // FastAPI validation errors arrive as a list; flatten to plain text.
      const parts = detail
        .map((item) => {
          if (item !== null && typeof item === "object" && "msg" in item) {
            const msg = (item as { msg?: unknown }).msg;
            if (typeof msg === "string") return msg;
          }
          return null;
        })
        .filter((part): part is string => part !== null);
      if (parts.length > 0) return parts.join(". ");
    }
  }
  return undefined;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  // Mutating requests must carry this header (CSRF guard on the server).
  if (method !== "GET" && method !== "HEAD") {
    headers["X-Requested-With"] = "AayDocCapioWeb";
  }
  if (options.body !== undefined && !options.formData) {
    headers["Content-Type"] = "application/json";
  }

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: options.formData
        ? options.formData
        : options.body !== undefined
          ? JSON.stringify(options.body)
          : undefined,
    });
  } catch {
    throw new ApiError(plainMessage(0), 0);
  }

  const data = await parseBody(response);

  if (!response.ok) {
    const isAuthEndpoint =
      path.startsWith("/api/auth/login") || path.startsWith("/api/auth/session");
    if (response.status === 401 && !options.skipUnauthorizedHandler && !isAuthEndpoint) {
      unauthorizedHandler?.();
    }
    throw new ApiError(plainMessage(response.status, detailOf(data)), response.status);
  }

  return data as T;
}

export const api = {
  getHealth(): Promise<HealthResponse> {
    return request<HealthResponse>("/api/health", { skipUnauthorizedHandler: true });
  },
  getSession(): Promise<SessionResponse> {
    return request<SessionResponse>("/api/auth/session");
  },
  login(token: string): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>("/api/auth/login", {
      method: "POST",
      body: { token },
    });
  },
  logout(): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
  },
  getMe(): Promise<MeResponse> {
    return request<MeResponse>("/api/me");
  },
  createProfile(name: string): Promise<{ profile: Profile }> {
    return request<{ profile: Profile }>("/api/profile", {
      method: "POST",
      body: { name },
    });
  },
  getNav(): Promise<NavResponse> {
    return request<NavResponse>("/api/nav");
  },
  getRegistry(): Promise<RegistryResponse> {
    return request<RegistryResponse>("/api/registry");
  },
  getOverview(): Promise<OverviewResponse> {
    return request<OverviewResponse>("/api/overview");
  },
  getPreferences(): Promise<PreferencesResponse> {
    return request<PreferencesResponse>("/api/preferences");
  },
  updatePreferences(body: {
    theme?: ThemePreference;
    default_page?: string;
    dashboard?: DashboardLayout | null;
  }): Promise<PreferencesResponse> {
    return request<PreferencesResponse>("/api/preferences", {
      method: "PUT",
      body,
    });
  },
  getBranding(): Promise<BrandingResponse> {
    return request<BrandingResponse>("/api/branding", {
      skipUnauthorizedHandler: true,
    });
  },
  getClients(): Promise<{ clients: Client[] }> {
    return request<{ clients: Client[] }>("/api/clients");
  },
  createClient(body: ClientInput): Promise<{ client: Client }> {
    return request<{ client: Client }>("/api/clients", { method: "POST", body });
  },
  updateClient(id: string, body: ClientInput): Promise<{ client: Client }> {
    return request<{ client: Client }>(`/api/clients/${encodeURIComponent(id)}`, {
      method: "PUT",
      body,
    });
  },
  deleteClient(id: string): Promise<DeleteClientResponse> {
    return request<DeleteClientResponse>(`/api/clients/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
  },
  getClientsMeta(): Promise<ClientsMeta> {
    return request<ClientsMeta>("/api/clients/meta");
  },
  getClientsHistory(year = ""): Promise<ClientsHistoryResponse> {
    const query = year ? `?${new URLSearchParams({ year }).toString()}` : "";
    return request<ClientsHistoryResponse>(`/api/clients/history${query}`);
  },
  getClientHistory(id: string): Promise<ClientHistoryDetail> {
    return request<ClientHistoryDetail>(
      `/api/clients/${encodeURIComponent(id)}/history`,
    );
  },
  bulkGroupClients(
    clientIds: string[],
    group: string,
  ): Promise<BulkGroupClientsResponse> {
    return request<BulkGroupClientsResponse>("/api/clients/bulk-group", {
      method: "POST",
      body: { client_ids: clientIds, group },
    });
  },
  bulkDeleteClients(clientIds: string[]): Promise<DeleteClientResponse> {
    return request<DeleteClientResponse>("/api/clients/bulk-delete", {
      method: "POST",
      body: { client_ids: clientIds },
    });
  },
  importClients(file: File): Promise<ImportClientsResult> {
    const formData = new FormData();
    formData.append("file", file);
    return request<ImportClientsResult>("/api/clients/import", {
      method: "POST",
      formData,
    });
  },
  getWrongCredentials(): Promise<WrongCredentialsResponse> {
    return request<WrongCredentialsResponse>("/api/credentials/wrong");
  },
  clearWrongCredentials(
    entries: WrongCredentialEntry[],
  ): Promise<ClearWrongCredentialsResponse> {
    return request<ClearWrongCredentialsResponse>("/api/credentials/wrong/clear", {
      method: "POST",
      body: { entries },
    });
  },
  importWrongCredentials(file: File): Promise<CredentialImportResponse> {
    const formData = new FormData();
    formData.append("file", file);
    return request<CredentialImportResponse>("/api/credentials/wrong/import", {
      method: "POST",
      formData,
    });
  },
  getJobsOptions(): Promise<JobsOptions> {
    return request<JobsOptions>("/api/jobs/options");
  },
  createJob(body: CreateJobBody): Promise<{ job: Job }> {
    return request<{ job: Job }>("/api/jobs", { method: "POST", body });
  },
  getJobs(limit = 20): Promise<{ jobs: JobSummary[] }> {
    return request<{ jobs: JobSummary[] }>(
      `/api/jobs?limit=${encodeURIComponent(String(limit))}`,
    );
  },
  getJob(id: string): Promise<{ job: Job }> {
    return request<{ job: Job }>(`/api/jobs/${encodeURIComponent(id)}`);
  },
  stopJob(id: string): Promise<{ job: Job }> {
    return request<{ job: Job }>(`/api/jobs/${encodeURIComponent(id)}/stop`, {
      method: "POST",
      body: {},
    });
  },
  getFileFolders(clientId: string): Promise<FilesFoldersResponse> {
    const query = new URLSearchParams({ client_id: clientId });
    return request<FilesFoldersResponse>(`/api/files/folders?${query.toString()}`);
  },
  listFiles(clientId: string, folder: string): Promise<FilesListResponse> {
    const query = new URLSearchParams({ client_id: clientId, folder });
    return request<FilesListResponse>(`/api/files/list?${query.toString()}`);
  },
  convertFile(body: ConvertFileBody): Promise<ConvertFileResponse> {
    return request<ConvertFileResponse>("/api/files/convert", {
      method: "POST",
      body,
    });
  },
  getReturnStatus(year?: string): Promise<ReturnStatusResponse> {
    const query = year ? `?${new URLSearchParams({ year }).toString()}` : "";
    return request<ReturnStatusResponse>(`/api/income-tax/return-status${query}`);
  },
  checkReturnStatus(body: {
    client_ids: string[];
    year: string;
  }): Promise<{ job: Job }> {
    return request<{ job: Job }>("/api/income-tax/return-status/check", {
      method: "POST",
      body,
    });
  },
  getIncomeTaxChallans(params: {
    year?: string;
    clientId?: string;
  } = {}): Promise<ChallanListResponse> {
    const query = new URLSearchParams();
    if (params.year) query.set("year", params.year);
    if (params.clientId) query.set("client_id", params.clientId);
    const suffix = query.toString() ? `?${query.toString()}` : "";
    return request<ChallanListResponse>(`/api/income-tax/challans${suffix}`);
  },
  getTdsChallans(params: {
    year?: string;
    clientId?: string;
  } = {}): Promise<ChallanListResponse> {
    const query = new URLSearchParams();
    if (params.year) query.set("year", params.year);
    if (params.clientId) query.set("client_id", params.clientId);
    const suffix = query.toString() ? `?${query.toString()}` : "";
    return request<ChallanListResponse>(`/api/tds/challans${suffix}`);
  },
  getGstOverview(clientId: string, fy?: string): Promise<GstOverviewResponse> {
    const query = new URLSearchParams({ client_id: clientId });
    if (fy) query.set("fy", fy);
    return request<GstOverviewResponse>(`/api/gst/overview?${query.toString()}`);
  },
  getGstFetchOptions(
    clientId: string,
    fy?: string,
  ): Promise<GstFetchOptionsResponse> {
    const query = new URLSearchParams({ client_id: clientId });
    if (fy) query.set("fy", fy);
    return request<GstFetchOptionsResponse>(
      `/api/gst/fetch-options?${query.toString()}`,
    );
  },
  fetchGst(body: GstFetchBody): Promise<{ job: Job }> {
    return request<{ job: Job }>("/api/gst/fetch", {
      method: "POST",
      body,
    });
  },
  getGstPreview(params: {
    clientId: string;
    reportCode: string;
    period: string;
    gstin: string;
    fy?: string;
  }): Promise<GstPreviewResponse> {
    const query = new URLSearchParams({
      client_id: params.clientId,
      report_code: params.reportCode,
      period: params.period,
      gstin: params.gstin,
    });
    if (params.fy) query.set("fy", params.fy);
    return request<GstPreviewResponse>(`/api/gst/returns/preview?${query.toString()}`);
  },
  getLitigation(): Promise<LitigationOverviewResponse> {
    return request<LitigationOverviewResponse>("/api/litigation");
  },
  createLitigationMatter(body: {
    client_pan: string;
    client_name: string;
    title: string;
    description?: string;
  }): Promise<{ matter: LitigationMatter }> {
    return request<{ matter: LitigationMatter }>("/api/litigation/matters", {
      method: "POST",
      body,
    });
  },
  addLitigationHearing(body: {
    case_uid: string;
    date_label: string;
  }): Promise<{ hearings: string[] }> {
    return request<{ hearings: string[] }>("/api/litigation/hearings", {
      method: "POST",
      body,
    });
  },
  addLitigationNote(body: {
    case_uid: string;
    note: string;
  }): Promise<{ history: LitigationHistoryEntry[] }> {
    return request<{ history: LitigationHistoryEntry[] }>("/api/litigation/notes", {
      method: "POST",
      body,
    });
  },
  updateLitigationMatter(
    id: string,
    body: {
      client_pan?: string;
      client_name?: string;
      title?: string;
      description?: string;
    },
  ): Promise<{ matter: LitigationMatter }> {
    return request<{ matter: LitigationMatter }>(
      `/api/litigation/matters/${encodeURIComponent(id)}`,
      { method: "PUT", body },
    );
  },
  deleteLitigationMatter(id: string): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>(
      `/api/litigation/matters/${encodeURIComponent(id)}`,
      { method: "DELETE" },
    );
  },
  createLitigationFee(body: {
    matter_id: string;
    kind: string;
    label: string;
    amount: number;
    status: string;
    date?: string;
    note?: string;
  }): Promise<{ fee: LitigationFee }> {
    return request<{ fee: LitigationFee }>("/api/litigation/fees", {
      method: "POST",
      body,
    });
  },
  updateLitigationFee(
    id: string,
    body: {
      kind?: string;
      label?: string;
      amount?: number;
      status?: string;
      date?: string;
      note?: string;
    },
  ): Promise<{ fee: LitigationFee }> {
    return request<{ fee: LitigationFee }>(
      `/api/litigation/fees/${encodeURIComponent(id)}`,
      { method: "PUT", body },
    );
  },
  deleteLitigationFee(id: string): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>(
      `/api/litigation/fees/${encodeURIComponent(id)}`,
      { method: "DELETE" },
    );
  },
  setLitigationCaseState(body: {
    case_uid: string;
    closed?: boolean;
    ignored?: boolean;
  }): Promise<{ ok: boolean; case_uid: string; closed: boolean; ignored: boolean }> {
    return request<{ ok: boolean; case_uid: string; closed: boolean; ignored: boolean }>(
      "/api/litigation/cases/state",
      { method: "POST", body },
    );
  },
  markLitigationCaseReplied(caseUid: string): Promise<{
    ok: boolean;
    case_uid: string;
    changed: number;
  }> {
    return request<{ ok: boolean; case_uid: string; changed: number }>(
      "/api/litigation/cases/replied",
      { method: "POST", body: { case_uid: caseUid } },
    );
  },
  ignoreLitigationEvent(body: {
    event_uid: string;
    ignored: boolean;
  }): Promise<{ ok: boolean; event_uid: string; ignored: boolean }> {
    return request<{ ok: boolean; event_uid: string; ignored: boolean }>(
      "/api/litigation/events/ignore",
      { method: "POST", body },
    );
  },
  linkLitigationCase(body: {
    case_uid: string;
    matter_id: string;
  }): Promise<{ ok: boolean; case_uid: string; matter_id: string }> {
    return request<{ ok: boolean; case_uid: string; matter_id: string }>(
      "/api/litigation/cases/link",
      { method: "POST", body },
    );
  },
  removeLitigationHearing(body: {
    case_uid: string;
    date_label: string;
  }): Promise<{ hearings: string[] }> {
    return request<{ hearings: string[] }>("/api/litigation/hearings", {
      method: "DELETE",
      body,
    });
  },
  getLitigationTribunalOptions(): Promise<LitigationTribunalOptions> {
    return request<LitigationTribunalOptions>("/api/litigation/tribunals/options");
  },
  createLitigationTribunalCase(
    module: LitigationTribunalModule,
    body: Record<string, string>,
  ): Promise<{ case: LitigationTribunalCase }> {
    return request<{ case: LitigationTribunalCase }>(
      `/api/litigation/tribunals/${module}`,
      { method: "POST", body },
    );
  },
  updateLitigationTribunalCase(
    module: LitigationTribunalModule,
    id: string,
    body: Record<string, string>,
  ): Promise<{ case: LitigationTribunalCase }> {
    return request<{ case: LitigationTribunalCase }>(
      `/api/litigation/tribunals/${module}/${encodeURIComponent(id)}`,
      { method: "PUT", body },
    );
  },
  deleteLitigationTribunalCase(
    module: LitigationTribunalModule,
    id: string,
  ): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>(
      `/api/litigation/tribunals/${module}/${encodeURIComponent(id)}`,
      { method: "DELETE" },
    );
  },
  fetchLitigationTribunalCase(
    module: LitigationTribunalModule,
    id: string,
  ): Promise<LitigationTribunalFetchResponse> {
    return request<LitigationTribunalFetchResponse>(
      `/api/litigation/tribunals/${module}/${encodeURIComponent(id)}/fetch`,
      { method: "POST", body: {} },
    );
  },
  getDraftingOverview(): Promise<DraftingOverviewResponse> {
    return request<DraftingOverviewResponse>("/api/drafting/overview");
  },
  getDraftingDraft(id: string): Promise<{ draft: DraftingDraft }> {
    return request<{ draft: DraftingDraft }>(
      `/api/drafting/drafts/${encodeURIComponent(id)}`,
    );
  },
  createDraftingDraft(body: {
    title?: string;
    case_uid?: string;
    matter_id?: string;
    template_code?: string;
    content?: string;
  }): Promise<{ draft: DraftingDraft }> {
    return request<{ draft: DraftingDraft }>("/api/drafting/drafts", {
      method: "POST",
      body,
    });
  },
  updateDraftingDraft(
    id: string,
    body: {
      title?: string;
      content?: string;
      case_uid?: string;
      matter_id?: string;
      template_code?: string;
    },
  ): Promise<{ draft: DraftingDraft }> {
    return request<{ draft: DraftingDraft }>(
      `/api/drafting/drafts/${encodeURIComponent(id)}`,
      { method: "PUT", body },
    );
  },
  deleteDraftingDraft(id: string): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>(
      `/api/drafting/drafts/${encodeURIComponent(id)}`,
      { method: "DELETE" },
    );
  },
  duplicateDraftingDraft(id: string): Promise<{ draft: DraftingDraft }> {
    return request<{ draft: DraftingDraft }>(
      `/api/drafting/drafts/${encodeURIComponent(id)}/duplicate`,
      { method: "POST", body: {} },
    );
  },
  createDraftingSnapshot(
    id: string,
    label = "",
  ): Promise<{ draft: DraftingDraft }> {
    return request<{ draft: DraftingDraft }>(
      `/api/drafting/drafts/${encodeURIComponent(id)}/snapshots`,
      { method: "POST", body: { label } },
    );
  },
  restoreDraftingSnapshot(
    id: string,
    snapshotId: string,
  ): Promise<{ draft: DraftingDraft }> {
    return request<{ draft: DraftingDraft }>(
      `/api/drafting/drafts/${encodeURIComponent(id)}/restore`,
      { method: "POST", body: { snapshot_id: snapshotId } },
    );
  },
  getMailOptions(): Promise<MailOptionsResponse> {
    return request<MailOptionsResponse>("/api/mail/options");
  },
  scanMail(yearLabel: string): Promise<MailScanResponse> {
    return request<MailScanResponse>("/api/mail/scan", {
      method: "POST",
      body: { year_label: yearLabel },
    });
  },
  sendMail(body: {
    year_label: string;
    client_ids: string[];
    overrides?: MailClientOverride[];
  }): Promise<MailSendResponse> {
    return request<MailSendResponse>("/api/mail/send", {
      method: "POST",
      body,
    });
  },
  getActivity(limit = 200): Promise<ActivityResponse> {
    return request<ActivityResponse>(`/api/activity?limit=${limit}`);
  },
  getIncomeTaxProceedings(): Promise<EprocProceedingsResponse> {
    return request<EprocProceedingsResponse>("/api/income-tax/proceedings");
  },
  setIncomeTaxCaseClosed(body: {
    case_id: string;
    closed: boolean;
  }): Promise<{ ok: boolean; case_id: string; closed: boolean }> {
    return request<{ ok: boolean; case_id: string; closed: boolean }>(
      "/api/income-tax/proceedings/case",
      { method: "POST", body },
    );
  },
  getGstProceedings(): Promise<GstProceedingsResponse> {
    return request<GstProceedingsResponse>("/api/gst/proceedings");
  },
  gstProceedingsAction(body: {
    action: "close" | "reopen" | "replied";
    case_ids: string[];
  }): Promise<GstProceedingsActionResponse> {
    return request<GstProceedingsActionResponse>("/api/gst/proceedings/action", {
      method: "POST",
      body,
    });
  },
  startIncomeTaxProceedingsSync(
    body: ProceedingsSyncStartBody = {},
  ): Promise<ProceedingsSyncStartResponse> {
    return request<ProceedingsSyncStartResponse>(
      "/api/income-tax/proceedings/sync",
      { method: "POST", body },
    );
  },
  getIncomeTaxProceedingsSync(): Promise<ProceedingsSyncHistoryResponse> {
    return request<ProceedingsSyncHistoryResponse>(
      "/api/income-tax/proceedings/sync/history",
    );
  },
  startGstProceedingsSync(
    body: ProceedingsSyncStartBody = {},
  ): Promise<ProceedingsSyncStartResponse> {
    return request<ProceedingsSyncStartResponse>(
      "/api/gst/proceedings/sync",
      { method: "POST", body },
    );
  },
  getGstProceedingsSync(): Promise<ProceedingsSyncHistoryResponse> {
    return request<ProceedingsSyncHistoryResponse>(
      "/api/gst/proceedings/sync/history",
    );
  },
  getGstPreviewYear(params: {
    clientId: string;
    reportCode: string;
    fy: string;
    gstin?: string;
  }): Promise<GstPreviewResponse> {
    const query = new URLSearchParams({
      client_id: params.clientId,
      report_code: params.reportCode,
      fy: params.fy,
    });
    if (params.gstin) query.set("gstin", params.gstin);
    return request<GstPreviewResponse>(
      `/api/gst/returns/preview-year?${query.toString()}`,
    );
  },
  getComputationOptions(): Promise<ComputationOptionsResponse> {
    return request<ComputationOptionsResponse>(
      "/api/income-tax/computation/options",
    );
  },
  getComputation(params: {
    clientId: string;
    yearType: string;
    value: string;
  }): Promise<ComputationResponse> {
    const query = new URLSearchParams({
      client_id: params.clientId,
      year_type: params.yearType,
      value: params.value,
    });
    return request<ComputationResponse>(
      `/api/income-tax/computation?${query.toString()}`,
    );
  },
  getSettings(): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings");
  },
  checkUpdates(): Promise<UpdateCheckResponse> {
    return request<UpdateCheckResponse>("/api/system/updates");
  },
  updateSettingsGeneral(body: {
    headless?: boolean;
    auto_minimise?: boolean;
    show_splash?: boolean;
    output_folder?: string;
    reset_output_folder?: boolean;
  }): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/general", {
      method: "PUT",
      body,
    });
  },
  updateSettingsYears(entries: SettingsYearEntry[]): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/assessment-years", {
      method: "PUT",
      body: { entries },
    });
  },
  addSettingsGroup(name: string): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/groups", {
      method: "POST",
      body: { name },
    });
  },
  renameSettingsGroup(oldName: string, newName: string): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/groups/rename", {
      method: "POST",
      body: { old_name: oldName, new_name: newName },
    });
  },
  deleteSettingsGroup(name: string): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/groups/delete", {
      method: "POST",
      body: { name },
    });
  },
  updateSettingsWeb(body: {
    enabled?: boolean;
    port?: number;
    bind_mode?: string;
    access_mode?: string;
    plugins?: string[];
  }): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/web", {
      method: "PUT",
      body,
    });
  },
  updateSettingsMcp(body: {
    enabled?: boolean;
    port?: number;
    write_enabled?: boolean;
    full_data_enabled?: boolean;
    allow_credentials?: boolean;
  }): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/mcp", {
      method: "PUT",
      body,
    });
  },
  rotateMcpToken(): Promise<{ ok: boolean; message: string }> {
    return request<{ ok: boolean; message: string }>(
      "/api/settings/mcp/rotate-token",
      { method: "POST" },
    );
  },
  updateSettingsEmail(body: {
    smtp_host?: string;
    smtp_port?: number;
    smtp_user?: string;
    smtp_from?: string;
    smtp_encryption?: string;
    smtp_password?: string;
    clear_password?: boolean;
    firm_name?: string;
    bcc_addresses?: string;
    templates?: Array<{
      name: string;
      subject: string;
      body: string;
      docs: Record<string, boolean>;
    }>;
    active_template?: string;
  }): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/email", {
      method: "PUT",
      body,
    });
  },
  updateSettingsEproc(body: Record<string, unknown>): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/eproc-autofetch", {
      method: "PUT",
      body,
    });
  },
  clearEprocWarnings(): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/eproc-autofetch/clear-warnings", {
      method: "POST",
      body: {},
    });
  },
  updateSettingsCalendar(body: {
    caldav?: Record<string, unknown>;
    ntfy?: Record<string, unknown>;
    google?: Record<string, unknown>;
  }): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/calendar", {
      method: "PUT",
      body,
    });
  },
  updateSettingsBackup(body: Record<string, unknown>): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/backup", {
      method: "PUT",
      body,
    });
  },
  testEmailSettings(body: Record<string, unknown>): Promise<{ ok: boolean; message: string }> {
    return request<{ ok: boolean; message: string }>("/api/settings/email/test", {
      method: "POST",
      body,
    });
  },
  importSettingsEmail(
    data: Record<string, unknown>,
    options: {
      import_smtp?: boolean;
      import_templates?: boolean;
      templates?: string[];
    } = {},
  ): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/email/import", {
      method: "POST",
      body: {
        data,
        import_smtp: options.import_smtp ?? true,
        import_templates: options.import_templates ?? true,
        templates: options.templates,
      },
    });
  },
  testCaldavSettings(
    caldav: Record<string, unknown>,
  ): Promise<{ calendars: CaldavCalendarOption[] }> {
    return request<{ calendars: CaldavCalendarOption[] }>(
      "/api/settings/calendar/caldav/test",
      { method: "POST", body: { caldav } },
    );
  },
  createCaldavCalendar(
    caldav: Record<string, unknown>,
  ): Promise<{ calendar: CaldavCalendarOption }> {
    return request<{ calendar: CaldavCalendarOption }>(
      "/api/settings/calendar/caldav/create",
      { method: "POST", body: { caldav } },
    );
  },
  testNtfySettings(
    ntfy: Record<string, unknown>,
  ): Promise<{ ok: boolean; status: string }> {
    return request<{ ok: boolean; status: string }>(
      "/api/settings/calendar/ntfy/test",
      { method: "POST", body: { ntfy } },
    );
  },
  syncCalendars(
    options: { caldav?: boolean; google?: boolean; ntfy?: boolean } = {},
  ): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/calendar/sync", {
      method: "POST",
      body: {
        caldav: options.caldav ?? true,
        google: options.google ?? true,
        ntfy: options.ntfy ?? true,
      },
    });
  },
  startGoogleConnect(
    body: { client_id?: string; client_secret?: string } = {},
  ): Promise<{ auth_url: string; redirect_uri: string; expires_in: number }> {
    return request<{ auth_url: string; redirect_uri: string; expires_in: number }>(
      "/api/settings/calendar/google/connect/start",
      { method: "POST", body },
    );
  },
  pollGoogleConnect(): Promise<{ state: string; message: string; email?: string }> {
    return request<{ state: string; message: string; email?: string }>(
      "/api/settings/calendar/google/connect/status",
    );
  },
  completeGoogleConnect(redirectUrl: string): Promise<SettingsResponse> {
    return request<SettingsResponse>(
      "/api/settings/calendar/google/connect/complete",
      { method: "POST", body: { redirect_url: redirectUrl } },
    );
  },
  cancelGoogleConnect(): Promise<{ ok: boolean; message: string }> {
    return request<{ ok: boolean; message: string }>(
      "/api/settings/calendar/google/connect/cancel",
      { method: "POST", body: {} },
    );
  },
  disconnectGoogle(): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/calendar/google/disconnect", {
      method: "POST",
      body: {},
    });
  },
  ensureGoogleCalendar(forceNew = false): Promise<SettingsResponse> {
    return request<SettingsResponse>(
      "/api/settings/calendar/google/ensure-calendar",
      { method: "POST", body: { force_new: forceNew } },
    );
  },
  restartWebServer(): Promise<{ ok: boolean; message: string }> {
    return request<{ ok: boolean; message: string }>("/api/settings/web/restart", {
      method: "POST",
      body: {},
    });
  },
  runBackup(forcedFull = false): Promise<SettingsResponse> {
    return request<SettingsResponse>("/api/settings/backup/run", {
      method: "POST",
      body: { forced_full: forcedFull },
    });
  },
  getBackupRepository(
    destination = "",
  ): Promise<BackupRepositoryResponse> {
    const query = destination
      ? `?${new URLSearchParams({ destination }).toString()}`
      : "";
    return request<BackupRepositoryResponse>(
      `/api/settings/backup/repository${query}`,
    );
  },
  verifyBackup(): Promise<{ ok: boolean; summary: string }> {
    return request<{ ok: boolean; summary: string }>(
      "/api/settings/backup/verify",
      { method: "POST", body: {} },
    );
  },
  previewBackupPurge(): Promise<BackupPurgePlan> {
    return request<BackupPurgePlan>("/api/settings/backup/purge-preview");
  },
  applyBackupPurge(): Promise<{
    deleted_snapshots: number;
    freed_bytes: number;
    summary: string;
  }> {
    return request<{
      deleted_snapshots: number;
      freed_bytes: number;
      summary: string;
    }>("/api/settings/backup/purge", { method: "POST", body: {} });
  },
  getBackupRestorePlan(body: {
    snapshot_id?: string;
    scope?: string;
    destination?: string;
  }): Promise<BackupRestorePlan> {
    return request<BackupRestorePlan>("/api/settings/backup/restore-plan", {
      method: "POST",
      body,
    });
  },
  restoreBackup(body: {
    snapshot_id?: string;
    scope?: string;
    destination?: string;
    remove_extra_files?: boolean;
  }): Promise<BackupRestoreResult> {
    return request<BackupRestoreResult>("/api/settings/backup/restore", {
      method: "POST",
      body,
    });
  },
};

export function gstFileDownloadUrl(clientId: string, relPath: string): string {
  const query = new URLSearchParams({ client_id: clientId, rel_path: relPath });
  return `/api/gst/file?${query.toString()}`;
}

export function gstReportDownloadUrl(
  clientId: string,
  fy: string,
  reportCode: string,
): string {
  const query = new URLSearchParams({
    client_id: clientId,
    fy,
    report_code: reportCode,
  });
  return `/api/gst/reconciliation/download?${query.toString()}`;
}

export function litigationCalendarUrl(includeClient = false): string {
  return includeClient
    ? "/api/litigation/calendar.ics?include_client=1"
    : "/api/litigation/calendar.ics";
}

export function fileDownloadUrl(clientId: string, folder: string, path: string): string {
  const query = new URLSearchParams({ client_id: clientId, folder, path });
  return `/api/files/download?${query.toString()}`;
}

export function incomeTaxProceedingsFileUrl(caseId: string, path: string): string {
  const query = new URLSearchParams({ case_id: caseId, path });
  return `/api/income-tax/proceedings/file?${query.toString()}`;
}

export function gstProceedingsFileUrl(caseId: string, path: string): string {
  const query = new URLSearchParams({ case_id: caseId, path });
  return `/api/gst/proceedings/file?${query.toString()}`;
}

export function computationDownloadUrl(
  clientId: string,
  yearType: string,
  value: string,
): string {
  const query = new URLSearchParams({
    client_id: clientId,
    year_type: yearType,
    value,
  });
  return `/api/income-tax/computation/download?${query.toString()}`;
}

export function fileZipUrl(clientId: string, folder: string): string {
  const query = new URLSearchParams({ client_id: clientId, folder });
  return `/api/files/zip?${query.toString()}`;
}

export function wrongCredentialsExportUrl(format: "csv" | "xlsx"): string {
  const query = new URLSearchParams({ format });
  return `/api/credentials/wrong/export?${query.toString()}`;
}
