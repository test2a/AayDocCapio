import type { ReactElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ThemeProvider } from "@/lib/theme";
import { vi } from "vitest";
import type {
  Client,
  ClientInput,
  Job,
  JobSummary,
} from "@/types";

export interface MockRoute {
  status?: number;
  body?: unknown;
}

export interface MockHandlerContext {
  url: string;
  method: string;
  path: string;
  params: Record<string, string>;
}

export type MockHandler = (
  init?: RequestInit,
  context?: MockHandlerContext,
) => MockRoute | Promise<MockRoute>;

export interface FetchCall {
  url: string;
  method: string;
  headers: Record<string, string>;
  body: unknown;
}

export const calls: FetchCall[] = [];

function jsonResponse(route: MockRoute): Response {
  return new Response(JSON.stringify(route.body ?? {}), {
    status: route.status ?? 200,
    headers: { "Content-Type": "application/json" },
  });
}

function readHeaders(init?: RequestInit): Record<string, string> {
  const out: Record<string, string> = {};
  const headers = init?.headers;
  if (headers instanceof Headers) {
    headers.forEach((value, key) => {
      out[key] = value;
    });
  } else if (Array.isArray(headers)) {
    for (const [key, value] of headers) out[key] = value;
  } else if (headers) {
    Object.assign(out, headers as Record<string, string>);
  }
  return out;
}

function parseBody(init?: RequestInit): unknown {
  const body = init?.body;
  if (body instanceof FormData) {
    const out: Record<string, unknown> = {};
    body.forEach((value, key) => {
      if (value instanceof File) {
        out[key] = { name: value.name, type: value.type, size: value.size };
      } else {
        out[key] = value;
      }
    });
    return out;
  }
  if (typeof body === "string" && body.length > 0) {
    try {
      return JSON.parse(body) as unknown;
    } catch {
      return body;
    }
  }
  return undefined;
}

function matchPattern(pattern: string, path: string): Record<string, string> | null {
  const patternParts = pattern.split("/").filter(Boolean);
  const pathParts = path.split("/").filter(Boolean);
  const params: Record<string, string> = {};
  for (let i = 0; i < patternParts.length; i += 1) {
    const segment = patternParts[i];
    if (segment === "*") return params;
    if (i >= pathParts.length) return null;
    if (
      (segment.startsWith("{") && segment.endsWith("}")) ||
      segment.startsWith(":")
    ) {
      const name = segment.startsWith(":") ? segment.slice(1) : segment.slice(1, -1);
      params[name] = decodeURIComponent(pathParts[i]);
    } else if (segment !== pathParts[i]) {
      return null;
    }
  }
  if (patternParts.length !== pathParts.length) return null;
  return params;
}

function parseRouteKey(key: string): { method: string | null; path: string } {
  const trimmed = key.trim();
  const space = trimmed.indexOf(" ");
  if (space > 0 && /^[A-Z]+$/.test(trimmed.slice(0, space))) {
    return { method: trimmed.slice(0, space), path: trimmed.slice(space + 1).trim() };
  }
  return { method: null, path: trimmed };
}

function findRoute(
  routes: Record<string, MockRoute | MockHandler>,
  method: string,
  path: string,
): { route: MockRoute | MockHandler; params: Record<string, string> } | null {
  const exactMethod = routes[`${method} ${path}`];
  if (exactMethod) return { route: exactMethod, params: {} };
  const exact = routes[path];
  if (exact) return { route: exact, params: {} };

  let fallback: { route: MockRoute | MockHandler; params: Record<string, string> } | null =
    null;
  for (const [key, route] of Object.entries(routes)) {
    const { method: routeMethod, path: pattern } = parseRouteKey(key);
    if (!pattern.includes("*") && !pattern.includes("{") && !pattern.includes(":")) {
      continue;
    }
    const params = matchPattern(pattern, path);
    if (!params) continue;
    if (routeMethod === method) return { route, params };
    if (routeMethod === null && !fallback) fallback = { route, params };
  }
  return fallback;
}

/**
 * Installs a deterministic fetch mock. Keys are "METHOD /path" strings;
 * a bare "/path" key matches any method. Keys may contain `{name}`
 * segments (for example "PUT /api/clients/{id}"). Unmatched requests
 * return 404.
 */
export function mockFetch(routes: Record<string, MockRoute | MockHandler>) {
  calls.length = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const method = (init?.method ?? "GET").toUpperCase();
    const path = new URL(url, "http://localhost").pathname;
    calls.push({ url: path, method, headers: readHeaders(init), body: parseBody(init) });

    const found = findRoute(routes, method, path);
    if (!found) {
      return jsonResponse({ status: 404, body: { detail: `No mock for ${method} ${path}` } });
    }
    const resolved =
      typeof found.route === "function"
        ? await found.route(init, { url: path, method, path, params: found.params })
        : found.route;
    return jsonResponse(resolved);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function callsTo(method: string, path: string): FetchCall[] {
  return calls.filter((call) => call.method === method && call.url === path);
}

export const sampleClients: Client[] = [
  {
    id: "c1",
    name: "Sample Client",
    pan: "AABCP1234F",
    id_type: "PAN",
    email: "client@example.com",
    cc: "",
    group: "Sample Group",
    gst_username: "",
    tds_username: "",
    enable_income_tax: true,
    enable_gst: false,
    enable_tds: false,
    credential_invalid: false,
    has_it_credential: true,
    has_birth_date: true,
    has_gst_credential: false,
    has_tds_credential: false,
  },
  {
    id: "c2",
    name: "Second Sample Client",
    pan: "AAACT5678G",
    id_type: "PAN",
    email: "second@example.com",
    cc: "manager@example.com",
    group: "Family Group",
    gst_username: "samplegst",
    tds_username: "",
    enable_income_tax: false,
    enable_gst: true,
    enable_tds: true,
    credential_invalid: true,
    has_it_credential: false,
    has_birth_date: false,
    has_gst_credential: true,
    has_tds_credential: true,
  },
  {
    id: "c3",
    name: "Third Sample Client",
    pan: "AABCT9012H",
    id_type: "TAN",
    email: "",
    cc: "",
    group: "Sample Group",
    gst_username: "",
    tds_username: "sampletds",
    enable_income_tax: true,
    enable_gst: true,
    enable_tds: false,
    credential_invalid: false,
    has_it_credential: true,
    has_birth_date: true,
    has_gst_credential: true,
    has_tds_credential: false,
  },
];

export const sampleClientsMeta = {
  groups: ["Sample Group", "Family Group"],
  doc_types: [
    { id: "computation", label: "Computation" },
    { id: "itr-v", label: "ITR-V" },
  ],
  years: ["2025-26", "2024-25"],
};

export const sampleClientsHistory = {
  year: "2025-26",
  years: ["2025-26", "2024-25"],
  clients: {
    c1: {
      status: "Downloaded",
      status_label: "Downloaded",
      category: "downloaded",
      ts: "2026-01-01T09:00:00",
      breakdown: [
        {
          doc_type: "26as",
          label: "26AS/Form 168",
          status: "Downloaded",
          status_label: "Downloaded",
          category: "downloaded",
          ts: "2026-01-01T09:00:00",
        },
      ],
      credential_invalid: false,
    },
    c2: {
      status: "Failed",
      status_label: "Failed",
      category: "failed",
      ts: "2026-01-01T09:05:00",
      breakdown: [
        {
          doc_type: "gst_proceedings",
          label: "GST Proceedings",
          status: "Failed",
          status_label: "Failed",
          category: "failed",
          ts: "2026-01-01T09:05:00",
        },
      ],
      credential_invalid: true,
    },
    c3: {
      status: "",
      status_label: "Not run yet",
      category: "not_run",
      ts: "",
      breakdown: [],
      credential_invalid: false,
    },
  },
};

export const sampleClientHistoryDetail = {
  client: { id: "c1", name: "Sample Client", pan: "AABCP1234F" },
  downloads: [
    {
      year: "2025-26",
      entries: [
        {
          doc_type: "26as",
          label: "26AS/Form 168",
          status: "Downloaded",
          status_label: "Downloaded",
          category: "downloaded",
          ts: "2026-01-01T09:00:00",
        },
      ],
    },
  ],
  runs: [
    {
      year: "2025-26",
      entries: [{ ts: "2026-01-01T09:00:00", status: "Downloaded" }],
    },
  ],
  total_runs: 1,
};

export const sampleFolders = [
  {
    id: "AABCP1234F-Sample Client/AY_2025_26",
    label: "AY 2025-26",
    folder_name: "AY_2025_26",
    client_folder: "AABCP1234F-Sample Client",
    file_count: 2,
    total_size: 2048,
    total_size_label: "2.0 KB",
  },
];

export const sampleFileEntries = [
  {
    name: "26AS.txt",
    relative_path: "26AS.txt",
    size: 1024,
    size_label: "1.0 KB",
    modified: "2026-01-01T09:00:00",
    ext: "txt",
    can_convert: true,
  },
  {
    name: "26AS.xlsx",
    relative_path: "26AS.xlsx",
    size: 1024,
    size_label: "1.0 KB",
    modified: "2026-01-01T09:05:00",
    ext: "xlsx",
    can_convert: false,
  },
];

export const sampleSettings = {
  general: {
    headless: true,
    auto_minimise: false,
    show_splash: true,
    output_folder_configured: false,
  },
  assessment_years: [
    {
      label: "AY 2025-26 (FY 2024-25)",
      enabled: true,
      year: { AY: "2025-26", FY: "2024-25" },
    },
    {
      label: "AY 2024-25 (FY 2023-24)",
      enabled: true,
      year: { AY: "2024-25", FY: "2023-24" },
    },
  ],
  groups: [
    { name: "Sample Group", client_count: 2 },
    { name: "Family Group", client_count: 1 },
  ],
  web: {
    enabled: true,
    port: 8765,
    bind_mode: "localhost",
    access_mode: "open",
    plugins: [],
    sample_plugin_enabled: false,
    token_configured: false,
    current: {
      url: "http://127.0.0.1:8765",
      bind_mode: "localhost",
      lan: false,
      port: 8765,
      auth_mode: "open",
    },
    restart_required: true,
  },
  mcp: {
    enabled: false,
    port: 8766,
    write_enabled: false,
    full_data_enabled: false,
    allow_credentials: false,
    running: false,
    host: "127.0.0.1",
    url: "http://127.0.0.1:8766/mcp",
    connected_clients: 0,
    effective_write_enabled: false,
    effective_full_data_enabled: false,
    effective_credentials_enabled: false,
    token_configured: false,
    managed: true,
    error: "",
    client_config: { http: {}, stdio: {} },
    snippet: JSON.stringify(
      {
        mcpServers: {
          aaydoccapio: {
            url: "http://127.0.0.1:8766/mcp",
            headers: {
              Authorization: "Bearer <your MCP access token>",
            },
          },
        },
      },
      null,
      2,
    ),
    restart_required: false,
  },
  email: {
    smtp_host: "",
    smtp_port: 587,
    smtp_user: "",
    smtp_from: "",
    smtp_encryption: "STARTTLS",
    firm_name: "Sample Firm",
    bcc_addresses: "",
    has_password: false,
    templates: [
      {
        name: "Default",
        subject: "Your Tax Documents - {ay}",
        body: "<p>Dear {client_name},</p><p>Please find your documents.</p>",
        docs: { "26as_pdf": true, "itr_v": true },
      },
    ],
    active_template: "Default",
    document_options: [
      { id: "26as_pdf", label: "26AS PDF" },
      { id: "26as_xlsx", label: "26AS Excel" },
      { id: "168_pdf", label: "Form 168 PDF" },
      { id: "168_xlsx", label: "Form 168 Excel" },
      { id: "ais_pdf", label: "AIS PDF" },
      { id: "ais_xlsx", label: "AIS Excel" },
      { id: "tis_pdf", label: "TIS PDF" },
      { id: "itr_form", label: "ITR form" },
      { id: "itr_receipt", label: "ITR receipt" },
      { id: "itr_v", label: "ITR-V" },
      { id: "intimation", label: "Intimation order" },
    ],
  },
  eproc_autofetch: {
    enabled: false,
    run_time: "21:00",
    active_days: [0, 1, 2, 3, 4, 5, 6],
    scope: "all",
    scope_groups: [],
    scope_pans: [],
    distribution: "every_day",
    distribute_days: 1,
    split_boundary: "client_count",
    alternate_cases: true,
    clients_per_day: 20,
    client_cooldown_sec: 90,
    doc_cooldown_sec: 10,
    jitter_sec: 20,
    run_budget_min: 60,
    backoff_min: 120,
    on_backoff_action: "resume_same_evening",
    timeout_retries: 2,
    stop_keeps_remainder: true,
    fetch_income_tax: true,
    fetch_gst: true,
    fetch_itat: true,
    fetch_gstat: true,
    fetch_cestat: true,
    last_run_finished: "",
    last_run_summary: {},
    next_run_at: "",
    rotation_cursor: 0,
    split_phase: 0,
    queue_remaining: [],
    backoff_until: "",
  },
  calendar: {
    status: "Calendar sync not connected",
    caldav: {
      enabled: false,
      provider: "custom",
      server_url: "",
      username: "",
      has_password: false,
      url: "",
      name: "",
      hide_details: false,
      include_pan: false,
      auto_sync: false,
      last_sync: "",
      last_status: "",
    },
    ntfy: {
      enabled: false,
      url: "https://ntfy.sh",
      topic: "",
      secret_mode: "",
      has_secret: false,
      priority: "default",
      notify_days: [7, 1],
      notify_morning: true,
      last_status: "",
    },
    google: {
      enabled: false,
      client_id: "",
      has_client_secret: false,
      has_refresh_token: false,
      has_access_token: false,
      email: "",
      calendar_id: "",
      calendar_name: "",
      hide_details: false,
      include_pan: false,
      auto_sync: false,
      last_sync: "",
      last_status: "",
    },
    providers: [
      { key: "icloud", name: "iCloud", server: "https://caldav.icloud.com" },
      {
        key: "fastmail",
        name: "Fastmail",
        server: "https://caldav.fastmail.com/dav/",
      },
      { key: "yandex", name: "Yandex", server: "https://caldav.yandex.ru" },
      { key: "nextcloud", name: "Nextcloud", server: "" },
      { key: "custom", name: "Custom CalDAV", server: "" },
    ],
    ntfy_priorities: ["min", "low", "default", "high", "max"],
  },
  backup: {
    destination_configured: false,
    destination_label: "",
    repository_exists: false,
    used_bytes: 0,
    snapshot_count: 0,
    chain_count: 0,
    problems: [],
    enabled: false,
    frequency: "manual",
    run_time: "21:00",
    weekdays: [0, 1, 2, 3, 4, 5, 6],
    every_n_days: 1,
    every_n_hours: 24,
    full_every_n: 10,
    full_every_days: 30,
    max_size_mb: 10240,
    keep_chains: 3,
    max_age_days: 90,
    include_documents: true,
    include_logs: false,
    include_deleted_clients: true,
    extra_includes_count: 0,
    extra_excludes_count: 0,
    encryption_enabled: false,
    notify: true,
    catch_up_missed: true,
    last_run_at: "",
    last_result: "",
    next_run_at: "",
    warnings: [],
    frequencies: ["manual", "daily", "weekly", "every_n_days", "every_n_hours"],
    weekday_labels: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
  },
};

export const sampleJobOptions = {
  years: ["2025-26", "2024-25"],
  doc_types: [
    { id: "26as", label: "26AS/Form 168" },
    { id: "request_ais", label: "AIS Request" },
    { id: "ais_tis", label: "AIS/TIS" },
    { id: "filed_returns", label: "Filed Returns" },
    { id: "filed_forms", label: "Filed IT Forms" },
    { id: "challans", label: "Tax Challans" },
    { id: "tds_challans", label: "TDS/TCS Challans" },
    { id: "e_proceedings", label: "e-Proceedings" },
    { id: "gst_proceedings", label: "GST Proceedings" },
    { id: "computation", label: "Computation" },
    { id: "itr-v", label: "ITR-V" },
  ],
  output_dir: "C:\\Sample\\Downloads",
  gate_busy: false,
  gate_message: "",
};

export const sampleGstFetchOptions = {
  client_id: "c1",
  gst_ready: true,
  fy: "2025-26",
  fy_choices: ["2027-28", "2026-27", "2025-26", "2024-25"],
  returns: [
    {
      code: "GSTR1",
      display: "GSTR-1",
      group: "return",
      requires_filing: true,
    },
    {
      code: "GSTR3B",
      display: "GSTR-3B",
      group: "return",
      requires_filing: true,
    },
  ],
  ledgers: [
    {
      code: "CASH",
      display: "Electronic Cash Ledger",
      group: "ledger",
      requires_filing: false,
    },
    {
      code: "CREDIT",
      display: "Electronic Credit Ledger",
      group: "ledger",
      requires_filing: false,
    },
  ],
  periods: [
    { key: "042025", label: "Apr-2025" },
    { key: "052025", label: "May-2025" },
  ],
  full_year: { key: "full", label: "Full year (all periods)" },
};

export const sampleJobs: Job[] = [
  {
    id: "job-1",
    kind: "download",
    status: "running",
    created_at: "2026-01-01T09:00:00",
    started_at: "2026-01-01T09:00:01",
    finished_at: null,
    queue_position: null,
    client_count: 1,
    year_labels: ["2025-26"],
    doc_types: [{ id: "computation", label: "Computation" }],
    progress: { done: 1, total: 2, percent: 50 },
    message: "Downloading documents.",
    error: "",
    rows: [
      {
        id: "r1",
        client_id: "c1",
        name: "Sample Client",
        pan_masked: "AABCP****F",
        year_label: "2025-26",
        status: "completed",
        terminal: true,
      },
      {
        id: "r2",
        client_id: "c1",
        name: "Sample Client",
        pan_masked: "AABCP****F",
        year_label: "2024-25",
        status: "running",
        terminal: false,
      },
    ],
    logs: [
      { seq: 1, ts: "09:00:01", line: "Started Sample Client." },
      { seq: 2, ts: "09:00:02", line: "Saved computation for 2025-26." },
    ],
    output_dir: "C:\\Sample\\Downloads",
    can_stop: true,
  },
  {
    id: "job-2",
    kind: "download",
    status: "completed",
    created_at: "2025-12-31T10:00:00",
    started_at: "2025-12-31T10:00:01",
    finished_at: "2025-12-31T10:05:00",
    queue_position: null,
    client_count: 1,
    year_labels: ["2024-25"],
    doc_types: [{ id: "itr-v", label: "ITR-V" }],
    progress: { done: 1, total: 1, percent: 100 },
    message: "Finished.",
    error: "",
    rows: [
      {
        id: "r3",
        client_id: "c2",
        name: "Second Sample Client",
        pan_masked: "AAACT****G",
        year_label: "2024-25",
        status: "completed",
        terminal: true,
      },
    ],
    logs: [{ seq: 1, ts: "10:00:01", line: "Started Second Sample Client." }],
    output_dir: "C:\\Sample\\Downloads",
    can_stop: false,
  },
];

export function makeSampleJob(overrides: Partial<Job> = {}): Job {
  return { ...structuredClone(sampleJobs[0]), ...overrides };
}

function toSummary(job: Job): JobSummary {
  const { logs, ...summary } = structuredClone(job);
  void logs;
  return summary;
}

function jobSummaryList(jobs: Job[]): JobSummary[] {
  return jobs.map(toSummary);
}

function parseJsonBody(init?: RequestInit): Record<string, unknown> {
  if (typeof init?.body === "string" && init.body.length > 0) {
    try {
      const parsed = JSON.parse(init.body) as unknown;
      if (parsed !== null && typeof parsed === "object") {
        return parsed as Record<string, unknown>;
      }
    } catch {
      return {};
    }
  }
  return {};
}

export interface AppMockOverrides {
  session?: MockRoute | MockHandler;
  me?: MockRoute | MockHandler;
  nav?: MockRoute;
  overview?: MockRoute;
  registry?: MockRoute;
  preferences?: MockRoute;
  branding?: MockRoute;
  health?: MockRoute;
  login?: MockRoute | MockHandler;
  logout?: MockRoute;
  profilePost?: MockRoute | MockHandler;
  clients?: MockRoute | MockHandler;
  clientsMeta?: MockRoute | MockHandler;
  clientsHistory?: MockRoute | MockHandler;
  clientHistory?: MockRoute | MockHandler;
  clientBulkGroup?: MockRoute | MockHandler;
  clientBulkDelete?: MockRoute | MockHandler;
  clientCreate?: MockRoute | MockHandler;
  clientUpdate?: MockRoute | MockHandler;
  clientDelete?: MockRoute | MockHandler;
  clientImport?: MockRoute | MockHandler;
  wrongCredentials?: MockRoute | MockHandler;
  wrongCredentialsClear?: MockRoute | MockHandler;
  wrongCredentialsImport?: MockRoute | MockHandler;
  jobsOptions?: MockRoute | MockHandler;
  jobs?: MockRoute | MockHandler;
  job?: MockRoute | MockHandler;
  jobCreate?: MockRoute | MockHandler;
  jobStop?: MockRoute | MockHandler;
  gstFetchOptions?: MockRoute | MockHandler;
  gstFetch?: MockRoute | MockHandler;
  itSyncHistory?: MockRoute | MockHandler;
  gstSyncHistory?: MockRoute | MockHandler;
  fileFolders?: MockRoute | MockHandler;
  filesList?: MockRoute | MockHandler;
  fileConvert?: MockRoute | MockHandler;
  litigation?: MockRoute | MockHandler;
  settings?: MockRoute | MockHandler;
}

export function defaultAuthenticatedRoutes(
  overrides: AppMockOverrides = {},
): Record<string, MockRoute | MockHandler> {
  const session: MockRoute | MockHandler = overrides.session ?? {
    body: {
      authenticated: true,
      auth_required: false,
      auth_mode: "open",
      profile: { id: "p1", name: "Alex Morgan" },
    },
  };
  const me: MockRoute | MockHandler = overrides.me ?? {
    body: {
      authenticated: true,
      auth_mode: "open",
      profile: { id: "p1", name: "Alex Morgan" },
      is_open: true,
    },
  };

  // Stateful samples so add/edit/delete/start flows behave like the server.
  const clientsState: Client[] = structuredClone(sampleClients);
  const jobsState: Job[] = structuredClone(sampleJobs);
  const preferencesState = {
    profile: { id: "p1", name: "Alex Morgan" },
    theme: "system",
    default_page: "/",
    dashboard: null as unknown,
  };
  const settingsState = structuredClone(sampleSettings);
  let clientCounter = clientsState.length;
  let jobCounter = 0;
  let gstJobCounter = 0;

  const asHandler = (
    override: MockRoute | MockHandler | undefined,
    fallback: MockHandler,
  ): MockHandler => {
    if (!override) return fallback;
    if (typeof override === "function") return override;
    return () => override;
  };

  const clientsRoute = asHandler(overrides.clients, () =>
    ({ body: { clients: structuredClone(clientsState) } }),
  );

  const createClientRoute = asHandler(overrides.clientCreate, (init) => {
      const body = parseJsonBody(init) as unknown as ClientInput;
      clientCounter += 1;
      const client: Client = {
        id: `c-new-${clientCounter}`,
        name: body.name ?? "Sample Client",
        pan: body.pan ?? "",
        id_type: "PAN",
        email: body.email ?? "",
        cc: body.cc ?? "",
        group: body.group ?? "",
        gst_username: body.gst_username ?? "",
        tds_username: body.tds_username ?? "",
        enable_income_tax: Boolean(body.enable_income_tax),
        enable_gst: Boolean(body.enable_gst),
        enable_tds: Boolean(body.enable_tds),
        credential_invalid: false,
        has_it_credential: Boolean(body.password),
        has_birth_date: Boolean(body.dob),
        has_gst_credential: Boolean(body.gst_password),
        has_tds_credential: Boolean(body.tds_password),
      };
      clientsState.push(client);
      return { status: 201, body: { client: structuredClone(client) } };
    });

  const updateClientRoute = asHandler(overrides.clientUpdate, (init, context) => {
      const body = parseJsonBody(init) as unknown as ClientInput;
      const existing = clientsState.find((c) => c.id === context?.params.id);
      if (!existing) {
        return { status: 404, body: { detail: "That client was not found." } };
      }
      if (body.name !== undefined) existing.name = body.name;
      if (body.pan !== undefined) existing.pan = body.pan;
      if (body.email !== undefined) existing.email = body.email;
      if (body.cc !== undefined) existing.cc = body.cc;
      if (body.group !== undefined) existing.group = body.group;
      if (body.gst_username !== undefined) existing.gst_username = body.gst_username;
      if (body.tds_username !== undefined) existing.tds_username = body.tds_username;
      if (body.enable_income_tax !== undefined) existing.enable_income_tax = body.enable_income_tax;
      if (body.enable_gst !== undefined) existing.enable_gst = body.enable_gst;
      if (body.enable_tds !== undefined) existing.enable_tds = body.enable_tds;
      if (body.password) existing.has_it_credential = true;
      if (body.dob) existing.has_birth_date = true;
      if (body.gst_password) existing.has_gst_credential = true;
      if (body.tds_password) existing.has_tds_credential = true;
      return { body: { client: structuredClone(existing) } };
    });

  const deleteClientRoute = asHandler(overrides.clientDelete, (_init, context) => {
      const index = clientsState.findIndex((c) => c.id === context?.params.id);
      if (index < 0) {
        return { body: { ok: true, deleted: 0, message: "That client was already removed." } };
      }
      const [removed] = clientsState.splice(index, 1);
      return {
        body: { ok: true, deleted: 1, message: `${removed.name} was deleted.` },
      };
    });

  const getJobRoute = asHandler(overrides.job, (_init, context) => {
      const found = jobsState.find((j) => j.id === context?.params.id);
      if (!found) {
        return { status: 404, body: { detail: "That job was not found." } };
      }
      return { body: { job: structuredClone(found) } };
    });

  const createJobRoute = asHandler(overrides.jobCreate, (init) => {
      const body = parseJsonBody(init);
      const clientIds = Array.isArray(body.client_ids)
        ? (body.client_ids as string[])
        : [];
      const years = Array.isArray(body.years) ? (body.years as string[]) : [];
      const docTypeIds = Array.isArray(body.doc_types)
        ? (body.doc_types as string[])
        : [];
      jobCounter += 1;
      const id = jobCounter === 1 ? "job-new" : `job-new-${jobCounter}`;
      const rows = clientIds.flatMap((clientId, clientIndex) =>
        years.map((year, yearIndex) => {
          const client = clientsState.find((c) => c.id === clientId);
          return {
            id: `${id}-r${clientIndex}-${yearIndex}`,
            client_id: clientId,
            name: client?.name ?? "Sample Client",
            pan_masked: client ? `${client.pan.slice(0, 5)}****${client.pan.slice(-1)}` : "",
            year_label: year,
            status: "queued",
            terminal: false,
          };
        }),
      );
      const job: Job = {
        id,
        kind: "download",
        status: "queued",
        created_at: "2026-01-01T09:10:00",
        started_at: null,
        finished_at: null,
        queue_position: 1,
        client_count: clientIds.length,
        year_labels: years,
        doc_types: docTypeIds.map((docId) => {
          const found = sampleJobOptions.doc_types.find((d) => d.id === docId);
          return found ?? { id: docId, label: docId };
        }),
        progress: { done: 0, total: rows.length, percent: 0 },
        message: "Waiting to start.",
        error: "",
        rows,
        logs: [],
        output_dir: sampleJobOptions.output_dir,
        can_stop: true,
      };
      jobsState.unshift(structuredClone(job));
      return { status: 201, body: { job: structuredClone(job) } };
    });

  const stopJobRoute = asHandler(overrides.jobStop, (_init, context) => {
      const found = jobsState.find((j) => j.id === context?.params.id);
      if (!found) {
        return { status: 404, body: { detail: "That job was not found." } };
      }
      found.status = "stopped";
      found.can_stop = false;
      found.message = "Stopped.";
      found.finished_at = "2026-01-01T09:15:00";
      found.queue_position = null;
      return { body: { job: structuredClone(found) } };
    });

  const createGstFetchRoute = asHandler(overrides.gstFetch, (init) => {
      const body = parseJsonBody(init);
      const clientId =
        typeof body.client_id === "string" ? body.client_id : "c1";
      const client = clientsState.find((entry) => entry.id === clientId);
      const fy = typeof body.fy === "string" ? body.fy : "2025-26";
      const codes = Array.isArray(body.report_codes)
        ? (body.report_codes as unknown[]).map((code) => String(code))
        : [];
      const fullYear = Boolean(body.full_year);
      const periodKeys = Array.isArray(body.period_keys)
        ? (body.period_keys as unknown[]).map((key) => String(key))
        : [];
      const allOptions = [
        ...sampleGstFetchOptions.returns,
        ...sampleGstFetchOptions.ledgers,
      ];
      gstJobCounter += 1;
      const id =
        gstJobCounter === 1 ? "job-gst" : `job-gst-${gstJobCounter}`;
      const rows = codes.flatMap((code, codeIndex) => {
        const option = allOptions.find((item) => item.code === code);
        const labels = fullYear
          ? [fy]
          : periodKeys.length > 0
            ? periodKeys
            : ["042025"];
        return labels.map((label, labelIndex) => ({
          id: `${id}-r${codeIndex}-${labelIndex}`,
          client_id: clientId,
          name: client?.name ?? "Sample Client",
          pan_masked: client?.pan
            ? `${client.pan.slice(0, 3)}XXXXXXX`
            : "UNKNOWN",
          year_label: `${option?.display ?? code} - ${label}`,
          status: "Waiting",
          terminal: false,
        }));
      });
      const job: Job = {
        id,
        kind: "gst_fetch",
        status: "queued",
        created_at: "2026-01-01T09:10:00",
        started_at: null,
        finished_at: null,
        queue_position: 1,
        client_count: 1,
        year_labels: [fy],
        doc_types: codes.map((code) => {
          const option = allOptions.find((item) => item.code === code);
          return { id: code, label: option?.display ?? code };
        }),
        progress: { done: 0, total: rows.length, percent: 0 },
        message: "Waiting to fetch GST reports.",
        error: "",
        rows,
        logs: [],
        output_dir: "",
        can_stop: true,
      };
      jobsState.unshift(structuredClone(job));
      return { status: 201, body: { job: structuredClone(job) } };
    });

  const createProceedingsSyncRoute = (
    module: "it" | "gst",
  ): MockHandler => (init) => {
    const body = parseJsonBody(init);
    const rawIds = Array.isArray(body.client_ids)
      ? (body.client_ids as unknown[]).map((value) => String(value))
      : [];
    const yearLabel =
      typeof body.year_label === "string" && body.year_label
        ? body.year_label
        : sampleJobOptions.years[0] ?? "2025-26";
    const targets =
      rawIds.length > 0
        ? clientsState.filter((client) => rawIds.includes(client.id))
        : clientsState.filter((client) =>
            module === "it"
              ? client.enable_income_tax && client.has_it_credential
              : client.enable_gst && client.has_gst_credential,
          );
    jobCounter += 1;
    const id = `job-sync-${jobCounter}`;
    const rows = targets.map((client, index) => ({
      id: `${id}-r${index}`,
      client_id: client.id,
      name: client.name,
      pan_masked: client.pan ? `${client.pan.slice(0, 3)}XXXXXXX` : "UNKNOWN",
      year_label: yearLabel,
      status: "Waiting",
      terminal: false,
    }));
    const job: Job = {
      id,
      kind: "proceedings_sync",
      status: "queued",
      created_at: "2026-01-01T09:10:00",
      started_at: null,
      finished_at: null,
      queue_position: 1,
      client_count: targets.length,
      year_labels: [yearLabel],
      doc_types: [
        module === "it"
          ? { id: "e_proceedings", label: "e-Proceedings" }
          : { id: "gst_proceedings", label: "GST Proceedings" },
      ],
      progress: { done: 0, total: rows.length, percent: 0 },
      message: "Waiting to sync notices.",
      error: "",
      rows,
      logs: [],
      output_dir: "",
      can_stop: true,
    };
    jobsState.unshift(structuredClone(job));
    return { status: 201, body: { job: structuredClone(job) } };
  };

  const routes: Record<string, MockRoute | MockHandler> = {
    "/api/auth/session": session,
    "/api/me": me,
    "/api/nav": overrides.nav ?? {
      body: {
        items: [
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
        ],
      },
    },
    "/api/overview": overrides.overview ?? {
      body: {
        client_count: 7,
        active_jobs: 2,
        queued_jobs: 3,
        recent_jobs: [],
        app_version: "1.2.3",
        auth_mode: "open",
        lan_urls: ["http://192.168.1.20:8765/"],
        local_urls: ["http://127.0.0.1:8765/"],
      },
    },
    "/api/registry": overrides.registry ?? {
      body: {
        version: 1,
        widgets: [
          {
            id: "client-count",
            title: "Clients (sample)",
            description: "Number of clients",
            kind: "stat",
            defaultSize: { w: 3, h: 2 },
            minSize: { w: 2, h: 1 },
            order: 1,
          },
          {
            id: "sample-notice",
            title: "Sample Widget",
            description: "A sample widget",
            kind: "markdown",
            defaultSize: { w: 3, h: 2 },
            minSize: { w: 2, h: 1 },
            order: 2,
          },
        ],
      },
    },
    "/api/preferences":
      overrides.preferences ?? (() => ({ body: structuredClone(preferencesState) })),
    "PUT /api/preferences": (
      init: RequestInit | undefined,
    ) => {
      const body = parseJsonBody(init);
      if (typeof body.theme === "string") preferencesState.theme = body.theme;
      if (typeof body.default_page === "string") {
        preferencesState.default_page = body.default_page;
      }
      if (body.dashboard !== undefined) {
        preferencesState.dashboard = body.dashboard;
      }
      return { body: structuredClone(preferencesState) };
    },
    "/api/branding": overrides.branding ?? {
      body: { app_name: "AayDocCapio", firm_name: "Sample Firm", logo_url: null },
    },
    "/api/health": overrides.health ?? {
      body: {
        status: "ok",
        app: "AayDocCapio",
        version: "1.2.3",
        frontend_built: true,
        auth_mode: "open",
        lan: true,
      },
    },
    "POST /api/auth/logout": overrides.logout ?? { body: { ok: true } },
    "POST /api/auth/login": overrides.login ?? { body: { ok: true } },
    "POST /api/profile": overrides.profilePost ?? {
      body: { profile: { id: "p1", name: "Alex Morgan" } },
    },
    "/api/litigation": overrides.litigation ?? {
      body: {
        matters: [],
        fees: [],
        fee_totals: {},
        all_fee_totals: {
          fee: 0,
          billing: 0,
          reimbursement: 0,
          agreed: 0,
          billed: 0,
          received: 0,
          outstanding: 0,
          reimbursed: 0,
        },
        hearings: {},
        history: {},
        itat_cases: [],
        gstat_cases: [],
        cestat_cases: [],
        case_matter_map: {},
        case_overrides: {},
        doc_overrides: {},
        cases: [],
        events: [],
        kpis: {
          total: 0,
          open: 0,
          overdue: 0,
          due7: 0,
          hearing: 0,
          closed: 0,
          matters: 0,
          linked_cases: 0,
          ignored: 0,
          under_appeal: 0,
          fee_outstanding: 0,
          module_counts: {},
        },
        breakdown: {
          module_counts: {},
          under_appeal: 0,
          matters: 0,
          ignored: 0,
          linked_cases: 0,
        },
        module_labels: {},
        event_kind_labels: {},
      },
    },
    "GET /api/clients": clientsRoute,
    "GET /api/clients/meta": overrides.clientsMeta ?? { body: structuredClone(sampleClientsMeta) },
    "GET /api/clients/history":
      overrides.clientsHistory ?? { body: structuredClone(sampleClientsHistory) },
    "GET /api/clients/{id}/history":
      overrides.clientHistory ?? { body: structuredClone(sampleClientHistoryDetail) },
    "POST /api/clients/bulk-group":
      overrides.clientBulkGroup ?? {
        body: {
          updated: 1,
          group: "Sample Group",
          message: "Added to group for 1 client.",
        },
      },
    "POST /api/clients/bulk-delete":
      overrides.clientBulkDelete ?? {
        body: { ok: true, deleted: 1, message: "1 client was deleted." },
      },
    "POST /api/clients": createClientRoute,
    "PUT /api/clients/{id}": updateClientRoute,
    "DELETE /api/clients/{id}": deleteClientRoute,
    "POST /api/clients/import": overrides.clientImport ?? {
      body: { added: 1, updated: 0, errors: [] },
    },
    "GET /api/credentials/wrong": overrides.wrongCredentials ?? {
      body: { items: [], count: 0, client_count: 0 },
    },
    "POST /api/credentials/wrong/clear": overrides.wrongCredentialsClear ?? {
      body: { ok: true, cleared: 0, skipped: [] },
    },
    "POST /api/credentials/wrong/import": overrides.wrongCredentialsImport ?? {
      body: {
        updated: [],
        unmatched: [],
        invalid: [],
        counts: { updated: 0, unmatched: 0, invalid: 0 },
      },
    },
    "GET /api/income-tax/proceedings/sync/history":
      overrides.itSyncHistory ?? { body: { runs: [], active_job_id: "" } },
    "POST /api/income-tax/proceedings/sync": createProceedingsSyncRoute("it"),
    "GET /api/gst/proceedings/sync/history":
      overrides.gstSyncHistory ?? { body: { runs: [], active_job_id: "" } },
    "POST /api/gst/proceedings/sync": createProceedingsSyncRoute("gst"),
    "GET /api/gst/fetch-options": overrides.gstFetchOptions ?? {
      body: structuredClone(sampleGstFetchOptions),
    },
    "POST /api/gst/fetch": createGstFetchRoute,
    "GET /api/jobs/options": overrides.jobsOptions ?? {
      body: structuredClone(sampleJobOptions),
    },
    "GET /api/jobs": overrides.jobs ?? (() => ({ body: { jobs: jobSummaryList(jobsState) } })),
    "POST /api/jobs": createJobRoute,
    "GET /api/jobs/{id}": getJobRoute,
    "POST /api/jobs/{id}/stop": stopJobRoute,
    "GET /api/files/folders": overrides.fileFolders ?? {
      body: {
        client_id: "c1",
        root_configured: true,
        folders: structuredClone(sampleFolders),
      },
    },
    "GET /api/files/list": overrides.filesList ?? {
      body: {
        folder: sampleFolders[0].id,
        files: structuredClone(sampleFileEntries),
      },
    },
    "POST /api/files/convert": overrides.fileConvert ?? {
      body: {
        ok: true,
        message: "Converted 26AS.txt to 26AS.xlsx, 26AS.html.",
        created: ["26AS.xlsx", "26AS.html"],
        files: structuredClone(sampleFileEntries),
      },
    },
    "GET /api/mail/options": {
      body: {
        years: ["2025-26", "2024-25"],
        templates: [{ name: "Default", subject: "Your Tax Documents - {ay}" }],
        active_template: "Default",
        smtp_configured: false,
        firm_name: "Sample Firm",
      },
    },
    "GET /api/settings": overrides.settings ?? {
      body: structuredClone(settingsState),
    },
    "GET /api/system/updates": {
      body: {
        current_version: "1.2.3",
        latest_version: "1.2.3",
        update_available: false,
        release_url: "",
        status: "up_to_date",
        message: "You are using the latest version.",
      },
    },
    "PUT /api/settings/general": () => ({ body: structuredClone(settingsState) }),
    "PUT /api/settings/assessment-years": () => ({
      body: structuredClone(settingsState),
    }),
    "POST /api/settings/groups": () => ({ body: structuredClone(settingsState) }),
    "POST /api/settings/groups/rename": () => ({
      body: structuredClone(settingsState),
    }),
    "POST /api/settings/groups/delete": () => ({
      body: structuredClone(settingsState),
    }),
    "PUT /api/settings/web": () => ({ body: structuredClone(settingsState) }),
    "PUT /api/settings/mcp": (init: RequestInit | undefined) => {
      const body = parseJsonBody(init);
      const mcp = settingsState.mcp;
      if (typeof body.enabled === "boolean") mcp.enabled = body.enabled;
      if (typeof body.port === "number") mcp.port = body.port;
      if (typeof body.write_enabled === "boolean") {
        mcp.write_enabled = body.write_enabled;
      }
      if (typeof body.full_data_enabled === "boolean") {
        mcp.full_data_enabled = body.full_data_enabled;
      }
      if (typeof body.allow_credentials === "boolean") {
        mcp.allow_credentials = body.allow_credentials;
      }
      mcp.running = mcp.enabled;
      mcp.url = `http://127.0.0.1:${mcp.port}/mcp`;
      mcp.effective_write_enabled = mcp.enabled && mcp.write_enabled;
      mcp.effective_full_data_enabled = mcp.enabled && mcp.full_data_enabled;
      mcp.effective_credentials_enabled =
        mcp.enabled && mcp.allow_credentials;
      mcp.restart_required = false;
      return { body: structuredClone(settingsState) };
    },
    "POST /api/settings/mcp/rotate-token": {
      body: {
        ok: true,
        message:
          "A new MCP access token was generated. Copy it from desktop Settings > MCP Server or run python -m server.mcp --show-token.",
      },
    },
    "PUT /api/settings/email": () => ({ body: structuredClone(settingsState) }),
    "PUT /api/settings/eproc-autofetch": () => ({
      body: structuredClone(settingsState),
    }),
    "POST /api/settings/eproc-autofetch/clear-warnings": () => ({
      body: structuredClone(settingsState),
    }),
    "PUT /api/settings/calendar": () => ({
      body: structuredClone(settingsState),
    }),
    "PUT /api/settings/backup": () => ({ body: structuredClone(settingsState) }),
    "POST /api/settings/email/test": {
      body: { ok: true, message: "Test email sent to firm@example.com. Check the inbox." },
    },
    "POST /api/settings/email/import": () => ({
      body: {
        ...structuredClone(settingsState),
        email_import: {
          smtp_imported: true,
          templates_added: 1,
          templates_updated: 0,
        },
      },
    }),
    "POST /api/settings/calendar/caldav/test": {
      body: {
        calendars: [
          { name: "Litigation", url: "https://caldav.example.com/cal/" },
        ],
      },
    },
    "POST /api/settings/calendar/caldav/create": {
      status: 201,
      body: {
        calendar: {
          name: "AayDocCapio Litigation",
          url: "https://caldav.example.com/new/",
        },
      },
    },
    "POST /api/settings/calendar/ntfy/test": {
      body: { ok: true, status: "Test notification sent." },
    },
    "POST /api/settings/calendar/sync": () => ({
      body: {
        ...structuredClone(settingsState),
        calendar_sync: {
          caldav: {
            status: "1 created, 0 updated, 0 removed",
            timestamp: "02-Jan-2027 10:00",
            created: 1,
            updated: 0,
            removed: 0,
            error_count: 0,
            first_error: "",
          },
          caldav_error: "",
          google: null,
          google_error: "",
          ntfy: null,
          ntfy_error: "",
          messages: ["CalDAV: 1 created, 0 updated, 0 removed (02-Jan-2027 10:00)."],
        },
      },
    }),
    "POST /api/settings/calendar/google/connect/start": {
      body: {
        auth_url: "https://accounts.google.com/o/oauth2/v2/auth?state=sample-state",
        redirect_uri: "http://127.0.0.1:54321/",
        expires_in: 180,
      },
    },
    "GET /api/settings/calendar/google/connect/status": {
      body: { state: "pending", message: "Waiting for Google sign-in in the browser." },
    },
    "POST /api/settings/calendar/google/connect/complete": () => ({
      body: {
        ...structuredClone(settingsState),
        google_connect: {
          state: "connected",
          message: "Google account connected.",
          email: "connected@example.com",
        },
      },
    }),
    "POST /api/settings/calendar/google/connect/cancel": {
      body: { ok: true, message: "Google sign-in cancelled." },
    },
    "POST /api/settings/calendar/google/disconnect": () => ({
      body: {
        ...structuredClone(settingsState),
        google_connect: {
          state: "disconnected",
          message: "Google account disconnected.",
          email: "",
        },
      },
    }),
    "POST /api/settings/calendar/google/ensure-calendar": () => ({
      body: {
        ...structuredClone(settingsState),
        google_connect: {
          state: "calendar_ready",
          message: "Google calendar is ready.",
          email: "",
          calendar_id: "primary",
          calendar_name: "AayDocCapio Litigation",
        },
      },
    }),
    "POST /api/settings/web/restart": {
      body: {
        ok: true,
        message: "The server is restarting. Reload the page after a moment.",
      },
    },
    "POST /api/settings/backup/run": () => ({
      body: {
        ...structuredClone(settingsState),
        backup_result: {
          ok: true,
          cancelled: false,
          skipped: false,
          snapshot_id: "2027-01-02_100000_full_0001",
          filename: "2027-01-02_100000_full_0001.adcbak",
          backup_type: "full",
          size_bytes: 2048,
          file_count: 4,
          changed_files: 4,
          deleted_files: 0,
          total_files: 4,
          document_count: 1,
          client_count: 1,
          duration_s: 1.2,
          message: "Full backup complete: 2027-01-02_100000_full_0001.adcbak (2.0 KB, 4 files) in 1s",
          warnings: [],
          purge: {
            summary: "Nothing to purge.",
            freed_bytes: 0,
            deleted_snapshots: 0,
            deleted_chains: 0,
            warnings: [],
          },
        },
      },
    }),
    "GET /api/settings/backup/repository": {
      body: {
        exists: true,
        used_bytes: 2048,
        snapshot_count: 1,
        chain_count: 1,
        problems: [],
        free_bytes: 1073741824,
        snapshots: [
          {
            snapshot_id: "2027-01-02_100000_full_0001",
            backup_type: "full",
            created_at: "2027-01-02T10:00:00+00:00",
            size_bytes: 2048,
            file_count: 4,
            client_count: 1,
            document_count: 1,
            chain_id: "chain-1",
            sequence: 1,
            encryption: "none",
          },
        ],
      },
    },
    "POST /api/settings/backup/verify": {
      body: { ok: true, summary: "Verified the newest backup." },
    },
    "GET /api/settings/backup/purge-preview": {
      body: {
        is_empty: false,
        summary: "1 backup set(s), 1 file(s), freeing 2.0 KB",
        delete_chain_ids: ["chain-old"],
        delete_snapshot_ids: ["snap-old"],
        freed_bytes: 2048,
        remaining_bytes: 2048,
        warnings: [],
      },
    },
    "POST /api/settings/backup/purge": {
      body: {
        deleted_snapshots: 1,
        freed_bytes: 2048,
        summary: "1 backup set(s), 1 file(s), freeing 2.0 KB",
      },
    },
    "POST /api/settings/backup/restore-plan": {
      body: {
        snapshot_id: "2027-01-02_100000_full_0001",
        backup_type: "full",
        created_at: "2027-01-02T10:00:00+00:00",
        scope: "all",
        file_count: 4,
        document_count: 1,
        total_bytes: 2048,
        conflict_count: 1,
        deletion_count: 0,
        needed_bytes: 16777216,
        warnings: [],
        summary: "Full snapshot 2027-01-02_100000_full_0001: 4 files, 1 documents",
      },
    },
    "POST /api/settings/backup/restore": {
      body: {
        ok: true,
        cancelled: false,
        snapshot_id: "2027-01-02_100000_full_0001",
        restored_files: 4,
        restored_bytes: 2048,
        removed_files: 0,
        documents_restored: 1,
        settings_restored: 3,
        warnings: [],
        message: "Restored 4 files from 2027-01-02_100000_full_0001.",
        restart_required: true,
      },
    },
  };
  return routes;
}

export function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
}

export function wrapWithProviders(ui: ReactElement, initialPath = "/") {
  const queryClient = createTestQueryClient();
  return {
    queryClient,
    element: (
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <MemoryRouter initialEntries={[initialPath]}>{ui}</MemoryRouter>
        </ThemeProvider>
      </QueryClientProvider>
    ),
  };
}
