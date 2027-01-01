import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "@/App";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  wrapWithProviders,
} from "@/test/mockApi";
import { useUiStore } from "@/store/ui-store";

beforeEach(() => {
  useUiStore.setState({ sidebarCollapsed: false, mobileNavOpen: false });
  window.localStorage.clear();
});

describe("auth flow", () => {
  it("shows the login page in token mode when signed out", async () => {
    mockFetch(
      defaultAuthenticatedRoutes({
        session: {
          body: { authenticated: false, auth_required: true, auth_mode: "token", profile: null },
        },
      }),
    );
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByLabelText(/access token/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign in/i })).toBeInTheDocument();
  });

  it("shows the server error on a failed login", async () => {
    const user = userEvent.setup();
    mockFetch(
      defaultAuthenticatedRoutes({
        session: {
          body: { authenticated: false, auth_required: true, auth_mode: "token", profile: null },
        },
        login: { status: 401, body: { detail: "That token is not correct." } },
      }),
    );
    const { element } = wrapWithProviders(<App />);
    render(element);

    const tokenInput = await screen.findByLabelText(/access token/i);
    await user.type(tokenInput, "wrongpass");
    await user.click(screen.getByRole("button", { name: /^sign in$/i }));

    expect(await screen.findByText("That token is not correct.")).toBeInTheDocument();
    expect(callsTo("POST", "/api/auth/login")).toHaveLength(1);
    expect(callsTo("POST", "/api/auth/login")[0].headers["X-Requested-With"]).toBe(
      "AayDocCapioWeb",
    );
  });

  it("shows the toggle and completes sign-in on success", async () => {
    const user = userEvent.setup();
    let signedIn = false;
    mockFetch(
      defaultAuthenticatedRoutes({
        session: () =>
          signedIn
            ? {
                body: {
                  authenticated: true,
                  auth_required: true,
                  auth_mode: "token",
                  profile: { id: "p1", name: "Alex Morgan" },
                },
              }
            : {
                body: {
                  authenticated: false,
                  auth_required: true,
                  auth_mode: "token",
                  profile: null,
                },
              },
        me: {
          body: {
            authenticated: true,
            auth_mode: "token",
            profile: { id: "p1", name: "Alex Morgan" },
            is_open: false,
          },
        },
        login: () => {
          signedIn = true;
          return { body: { ok: true } };
        },
      }),
    );
    const { element } = wrapWithProviders(<App />);
    render(element);

    const tokenInput = await screen.findByLabelText(/access token/i);
    await user.type(tokenInput, "testpass");

    await user.click(screen.getByRole("button", { name: /show token/i }));
    expect(tokenInput).toHaveAttribute("type", "text");

    await user.click(screen.getByRole("button", { name: /^sign in$/i }));

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /sign out/i })).toBeInTheDocument();
    });
  });

  it("skips login entirely in open mode", async () => {
    mockFetch(defaultAuthenticatedRoutes());
    const { element } = wrapWithProviders(<App />);
    render(element);

    expect(await screen.findByText(/welcome, alex morgan/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/access token/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /sign out/i })).not.toBeInTheDocument();
  });

  it("asks for a display name when there is no profile yet", async () => {
    const user = userEvent.setup();
    let created = false;
    mockFetch(
      defaultAuthenticatedRoutes({
        session: () =>
          created
            ? {
                body: {
                  authenticated: true,
                  auth_required: false,
                  auth_mode: "open",
                  profile: { id: "p1", name: "Sam Sample" },
                },
              }
            : {
                body: {
                  authenticated: true,
                  auth_required: false,
                  auth_mode: "open",
                  profile: null,
                },
              },
        me: () =>
          created
            ? {
                body: {
                  authenticated: true,
                  auth_mode: "open",
                  profile: { id: "p1", name: "Sam Sample" },
                  is_open: true,
                },
              }
            : {
                body: {
                  authenticated: true,
                  auth_mode: "open",
                  profile: null,
                  is_open: true,
                },
              },
        profilePost: (init) => {
          created = true;
          const body = JSON.parse(String(init?.body)) as { name: string };
          return { body: { profile: { id: "p1", name: body.name } } };
        },
      }),
    );
    const { element } = wrapWithProviders(<App />);
    render(element);

    const nameInput = await screen.findByLabelText(/display name/i);
    await user.type(nameInput, "Sam Sample");
    await user.click(screen.getByRole("button", { name: /continue/i }));

    expect(await screen.findByText(/welcome, sam sample/i)).toBeInTheDocument();
    expect(callsTo("POST", "/api/profile")).toHaveLength(1);
  });
});
