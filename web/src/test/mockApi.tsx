import type { ReactElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ThemeProvider } from "@/lib/theme";
import { vi } from "vitest";

export interface MockRoute {
  status?: number;
  body?: unknown;
}

export type MockHandler = (init?: RequestInit) => MockRoute | Promise<MockRoute>;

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
  if (typeof init?.body === "string" && init.body.length > 0) {
    try {
      return JSON.parse(init.body) as unknown;
    } catch {
      return init.body;
    }
  }
  return undefined;
}

/**
 * Installs a deterministic fetch mock. Keys are "METHOD /path" strings;
 * a bare "/path" key matches any method. Unmatched requests return 404.
 */
export function mockFetch(routes: Record<string, MockRoute | MockHandler>) {
  calls.length = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const method = (init?.method ?? "GET").toUpperCase();
    const path = new URL(url, "http://localhost").pathname;
    calls.push({ url: path, method, headers: readHeaders(init), body: parseBody(init) });

    const route = routes[`${method} ${path}`] ?? routes[path];
    if (!route) {
      return jsonResponse({ status: 404, body: { detail: `No mock for ${method} ${path}` } });
    }
    const resolved = typeof route === "function" ? await route(init) : route;
    return jsonResponse(resolved);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export function callsTo(method: string, path: string): FetchCall[] {
  return calls.filter((call) => call.method === method && call.url === path);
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
  const routes: Record<string, MockRoute | MockHandler> = {
    "/api/auth/session": session,
    "/api/me": me,
    "/api/nav": overrides.nav ?? {
      body: {
        items: [
          { id: "dashboard", label: "Dashboard", path: "/", icon: "layout-dashboard", available: true },
          { id: "clients", label: "Clients", path: "/clients", icon: "users", available: false },
          { id: "downloads", label: "Downloads", path: "/downloads", icon: "download", available: false },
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
    "/api/preferences": overrides.preferences ?? {
      body: {
        profile: { id: "p1", name: "Alex Morgan" },
        theme: "system",
        default_page: "/",
      },
    },
    "PUT /api/preferences": { body: {
      profile: { id: "p1", name: "Alex Morgan" },
      theme: "system",
      default_page: "/",
    } },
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
