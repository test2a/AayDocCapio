import type {
  BrandingResponse,
  Client,
  ClientInput,
  ClientsMeta,
  ConvertFileBody,
  ConvertFileResponse,
  CreateJobBody,
  DashboardLayout,
  DeleteClientResponse,
  FilesFoldersResponse,
  FilesListResponse,
  HealthResponse,
  ImportClientsResult,
  Job,
  JobSummary,
  JobsOptions,
  MeResponse,
  NavResponse,
  OverviewResponse,
  PreferencesResponse,
  Profile,
  RegistryResponse,
  SessionResponse,
  ThemePreference,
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
  importClients(file: File): Promise<ImportClientsResult> {
    const formData = new FormData();
    formData.append("file", file);
    return request<ImportClientsResult>("/api/clients/import", {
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
};

export function fileDownloadUrl(clientId: string, folder: string, path: string): string {
  const query = new URLSearchParams({ client_id: clientId, folder, path });
  return `/api/files/download?${query.toString()}`;
}

export function fileZipUrl(clientId: string, folder: string): string {
  const query = new URLSearchParams({ client_id: clientId, folder });
  return `/api/files/zip?${query.toString()}`;
}
