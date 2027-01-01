import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, request, setUnauthorizedHandler } from "@/lib/api";

function stubFetch(handler: (url: string, init?: RequestInit) => Response) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url =
      typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    return handler(url, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  setUnauthorizedHandler(null);
});

describe("api client", () => {
  it("sends X-Requested-With on mutating requests", async () => {
    const fetchMock = stubFetch(() => jsonResponse({ ok: true }));

    await api.login("testpass");

    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Record<string, string>;
    expect(headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ token: "testpass" });
  });

  it("does not send X-Requested-With on GET requests", async () => {
    const fetchMock = stubFetch(() => jsonResponse({ status: "ok" }));

    await api.getHealth();

    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Record<string, string>;
    expect(headers["X-Requested-With"]).toBeUndefined();
  });

  it("calls the unauthorized handler on 401 from protected endpoints", async () => {
    stubFetch(() => jsonResponse({ detail: "Not signed in" }, 401));
    const handler = vi.fn();
    setUnauthorizedHandler(handler);

    await expect(api.getMe()).rejects.toThrowError(ApiError);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("does not call the unauthorized handler for a failed login", async () => {
    stubFetch(() => jsonResponse({ detail: "Invalid token" }, 401));
    const handler = vi.fn();
    setUnauthorizedHandler(handler);

    await expect(api.login("wrong")).rejects.toThrow("Invalid token");
    expect(handler).not.toHaveBeenCalled();
  });

  it("turns server detail into a plain-language error message", async () => {
    stubFetch(() => jsonResponse({ detail: "Too many attempts. Wait a minute." }, 429));

    const error = await request("/api/auth/login", { method: "POST", body: {} }).catch(
      (err: unknown) => err,
    );
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(429);
    expect((error as ApiError).message).toBe("Too many attempts. Wait a minute.");
  });

  it("uploads import files as FormData without a JSON content type", async () => {
    const fetchMock = stubFetch(() =>
      jsonResponse({ added: 1, updated: 0, errors: [] }),
    );

    const result = await api.importClients(
      new File(["name,pan\n"], "clients.xlsx", {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      }),
    );

    expect(result).toEqual({ added: 1, updated: 0, errors: [] });
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Record<string, string>;
    expect(headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(headers["Content-Type"]).toBeUndefined();
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
  });

  it("falls back to a friendly message when the server cannot be reached", async () => {
    stubFetch(() => {
      throw new TypeError("fetch failed");
    });

    await expect(api.getOverview()).rejects.toThrow(
      "Could not reach the server. Check that AayDocCapio is running, then try again.",
    );
  });
});
