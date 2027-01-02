import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DownloadsPage } from "@/pages/DownloadsPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  makeSampleJob,
  mockFetch,
  sampleJobOptions,
  wrapWithProviders,
} from "@/test/mockApi";
import type { Job } from "@/types";

type Listener = (event: { data?: string; type?: string }) => void;

class MockEventSource {
  static instances: MockEventSource[] = [];

  readonly url: string;
  readonly withCredentials: boolean;
  readyState = 0;
  closed = false;
  onopen: Listener | null = null;
  onerror: Listener | null = null;
  onmessage: Listener | null = null;
  private listeners = new Map<string, Set<Listener>>();

  constructor(url: string, init?: { withCredentials?: boolean }) {
    this.url = url;
    this.withCredentials = Boolean(init?.withCredentials);
    MockEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: Listener) {
    const existing = this.listeners.get(type) ?? new Set<Listener>();
    existing.add(listener);
    this.listeners.set(type, existing);
  }

  removeEventListener(type: string, listener: Listener) {
    this.listeners.get(type)?.delete(listener);
  }

  close() {
    this.closed = true;
    this.readyState = 2;
  }

  private fire(type: string, event: { data?: string; type?: string }) {
    const payload = { ...event, type };
    this.listeners.get(type)?.forEach((listener) => listener(payload));
    const property =
      type === "message" ? this.onmessage : type === "open" ? this.onopen : this.onerror;
    property?.(payload);
  }

  emitOpen() {
    this.readyState = 1;
    this.fire("open", {});
  }

  emitData(data: unknown) {
    this.readyState = 1;
    this.fire("message", {
      data: typeof data === "string" ? data : JSON.stringify(data),
    });
  }

  emitError() {
    this.readyState = 0;
    this.fire("error", {});
  }
}

function latestSource(): MockEventSource {
  const source = MockEventSource.instances[MockEventSource.instances.length - 1];
  if (!source) throw new Error("No EventSource was created");
  return source;
}

async function renderDownloads(
  overrides: Parameters<typeof defaultAuthenticatedRoutes>[0] = {},
) {
  mockFetch(defaultAuthenticatedRoutes(overrides));
  const { element, queryClient } = wrapWithProviders(<DownloadsPage />);
  const utils = render(element);
  return { queryClient, ...utils };
}

beforeEach(() => {
  window.localStorage.clear();
  MockEventSource.instances = [];
  vi.stubGlobal("EventSource", MockEventSource);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("downloads page", () => {
  it("renders options, disables start until a valid pick, then posts the job", async () => {
    const user = userEvent.setup();
    await renderDownloads();

    expect(await screen.findByText("C:\\Sample\\Downloads")).toBeInTheDocument();
    expect(screen.getByText(/files are saved on the server/i)).toBeInTheDocument();
    expect(await screen.findByLabelText(/^sample client/i)).toBeInTheDocument();

    const start = screen.getByRole("button", { name: /start downloads/i });
    expect(start).toBeDisabled();

    await user.click(screen.getByLabelText(/^sample client/i));
    expect(start).toBeDisabled();

    await user.click(screen.getByRole("button", { name: /^Select years/i }));
    expect(screen.getByRole("checkbox", { name: "2025-26" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "2024-25" })).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "2025-26" }));
    expect(start).toBeDisabled();

    await user.click(screen.getByLabelText(/^computation$/i));
    expect(start).toBeEnabled();

    await user.click(start);

    await waitFor(() => {
      expect(callsTo("POST", "/api/jobs")).toHaveLength(1);
    });
    expect(callsTo("POST", "/api/jobs")[0].body).toEqual({
      client_ids: ["c1"],
      years: ["2025-26"],
      doc_types: ["computation"],
    });
    expect(callsTo("POST", "/api/jobs")[0].headers["X-Requested-With"]).toBe(
      "AayDocCapioWeb",
    );
    expect(await screen.findByText("job-new")).toBeInTheDocument();
    await waitFor(() => {
      expect(
        MockEventSource.instances.some((s) => s.url.includes("job-new")),
      ).toBe(true);
    });
  });

  it("shows the gate busy note but still allows queueing", async () => {
    await renderDownloads({
      jobsOptions: {
        body: {
          ...structuredClone(sampleJobOptions),
          gate_busy: true,
          gate_message: "Another download is running on this computer.",
        },
      },
    });

    expect(
      await screen.findByText("Another download is running on this computer."),
    ).toBeInTheDocument();
    expect(screen.getByText(/will wait in the queue/i)).toBeInTheDocument();
  });

  it("shows a server error when the job cannot be started", async () => {
    const user = userEvent.setup();
    await renderDownloads({
      jobCreate: { status: 400, body: { detail: "Choose at least one year." } },
    });
    await screen.findByLabelText(/^sample client/i);

    await user.click(screen.getByLabelText(/^sample client/i));
    await user.click(screen.getByRole("button", { name: /^Select years/i }));
    await user.click(screen.getByRole("checkbox", { name: "2025-26" }));
    await user.click(screen.getByLabelText(/^computation$/i));
    await user.click(screen.getByRole("button", { name: /start downloads/i }));

    expect(await screen.findByText("Choose at least one year.")).toBeInTheDocument();
  });

  it("selects years from one dropdown with checkboxes plus All and None", async () => {
    const user = userEvent.setup();
    await renderDownloads();
    await screen.findByLabelText(/^sample client/i);

    const trigger = screen.getByRole("button", { name: /^Select years/i });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("checkbox", { name: "2025-26" })).not.toBeInTheDocument();

    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "All" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "None" })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "2025-26" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "2024-25" })).not.toBeChecked();

    await user.click(screen.getByRole("button", { name: "All" }));
    expect(screen.getByRole("checkbox", { name: "2025-26" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "2024-25" })).toBeChecked();
    expect(trigger).toHaveTextContent("All years (2)");

    await user.click(screen.getByRole("button", { name: "None" }));
    expect(screen.getByRole("checkbox", { name: "2025-26" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "2024-25" })).not.toBeChecked();
    expect(trigger).toHaveTextContent("Select years");

    await user.click(screen.getByRole("checkbox", { name: "2024-25" }));
    expect(trigger).toHaveTextContent("2024-25");
    await user.click(screen.getByRole("checkbox", { name: "2025-26" }));
    expect(trigger).toHaveTextContent("All years (2)");
    await user.click(screen.getByRole("checkbox", { name: "2025-26" }));
    expect(trigger).toHaveTextContent("2024-25");
    await user.keyboard("{Escape}");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveFocus();
    expect(screen.queryByRole("checkbox", { name: "2024-25" })).not.toBeInTheDocument();
    expect(trigger).toHaveTextContent("2024-25");
  });

  it("applies snapshot, job and log events without duplicating rows or log lines on replay", async () => {
    await renderDownloads();
    expect(await screen.findByText(/1 of 2 done \(50%\)/)).toBeInTheDocument();
    await waitFor(() => {
      expect(MockEventSource.instances.length).toBeGreaterThan(0);
    });

    const source = latestSource();
    expect(source.url).toContain("/api/jobs/job-1/events");
    expect(source.withCredentials).toBe(true);

    act(() => source.emitOpen());
    expect(await screen.findByText("Live")).toBeInTheDocument();

    const snapshotJob = makeSampleJob({
      progress: { done: 2, total: 2, percent: 100 },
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
          status: "completed",
          terminal: true,
        },
      ],
      logs: [
        { seq: 1, ts: "09:00:01", line: "Started Sample Client." },
        { seq: 2, ts: "09:00:02", line: "Saved computation for 2025-26." },
        { seq: 3, ts: "09:00:03", line: "Snapshot third line." },
      ],
    });

    act(() =>
      source.emitData({ type: "snapshot", seq: 10, job: snapshotJob }),
    );
    expect(await screen.findByText("Snapshot third line.")).toBeInTheDocument();
    expect(screen.getAllByText(/2 of 2 done \(100%\)/).length).toBeGreaterThan(0);

    act(() =>
      source.emitData({
        type: "log",
        seq: 4,
        job_id: "job-1",
        ts: "09:00:04",
        line: "Live fourth line.",
      }),
    );
    expect(await screen.findByText("Live fourth line.")).toBeInTheDocument();

    // Replay: same log event again, then a fresh snapshot carrying the same
    // log lines. Neither may duplicate lines or rows.
    act(() =>
      source.emitData({
        type: "log",
        seq: 4,
        job_id: "job-1",
        ts: "09:00:04",
        line: "Live fourth line.",
      }),
    );
    const replayJob = makeSampleJob({
      progress: { done: 2, total: 2, percent: 100 },
      rows: snapshotJob.rows,
      logs: [
        ...snapshotJob.logs,
        { seq: 4, ts: "09:00:04", line: "Live fourth line." },
      ],
    });
    act(() => source.emitData({ type: "snapshot", seq: 11, job: replayJob }));

    await waitFor(() => {
      expect(screen.getAllByText("Live fourth line.")).toHaveLength(1);
      expect(screen.getAllByText("Snapshot third line.")).toHaveLength(1);
      expect(screen.getAllByText("Started Sample Client.")).toHaveLength(1);
    });

    // A job update replaces rows wholesale (no appended duplicates).
    const updatedJob = makeSampleJob({
      progress: { done: 1, total: 2, percent: 50 },
      rows: [
        {
          id: "r1",
          client_id: "c1",
          name: "Sample Client",
          pan_masked: "AABCP****F",
          year_label: "2025-26",
          status: "running",
          terminal: false,
        },
      ],
      logs: replayJob.logs,
    });
    act(() => source.emitData({ type: "job", seq: 12, job: updatedJob }));

    await waitFor(() => {
      // Header row plus the single replacement data row.
      expect(screen.getAllByRole("row")).toHaveLength(2);
      expect(screen.getAllByText(/1 of 2 done \(50%\)/).length).toBeGreaterThan(0);
    });
  });

  it("stops the running job through the stop endpoint", async () => {
    const user = userEvent.setup();
    await renderDownloads();
    await screen.findByText(/1 of 2 done \(50%\)/);

    await user.click(await screen.findByRole("button", { name: /stop job/i }));

    await waitFor(() => {
      expect(callsTo("POST", "/api/jobs/job-1/stop")).toHaveLength(1);
    });
    expect(
      screen.queryByRole("button", { name: /stop job/i }),
    ).not.toBeInTheDocument();
    expect(screen.getAllByText("Stopped").length).toBeGreaterThan(0);
  });

  it("shows details when a recent job is clicked", async () => {
    const user = userEvent.setup();
    await renderDownloads();
    await screen.findByText(/1 of 2 done \(50%\)/);

    expect(
      screen.queryByText("Started Second Sample Client."),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /view job job-2/i }));

    expect(
      await screen.findByText("Started Second Sample Client."),
    ).toBeInTheDocument();
  });

  it("falls back to polling the job when the stream errors", async () => {
    let polledJob: Job = makeSampleJob();
    await renderDownloads({
      job: () => ({ body: { job: structuredClone(polledJob) } }),
    });
    expect(await screen.findByText(/1 of 2 done \(50%\)/)).toBeInTheDocument();
    await waitFor(() => {
      expect(MockEventSource.instances.length).toBeGreaterThan(0);
    });
    const initialCalls = callsTo("GET", "/api/jobs/job-1").length;

    polledJob = makeSampleJob({
      progress: { done: 2, total: 2, percent: 100 },
      message: "Polled update arrived.",
      logs: [
        { seq: 1, ts: "09:00:01", line: "Started Sample Client." },
        { seq: 2, ts: "09:00:02", line: "Saved computation for 2025-26." },
        { seq: 3, ts: "09:00:03", line: "Polling brought this line." },
      ],
    });

    act(() => latestSource().emitError());

    expect(
      await screen.findByText("Polling brought this line."),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/polled update arrived/i).length).toBeGreaterThan(0);
    await waitFor(() => {
      expect(callsTo("GET", "/api/jobs/job-1").length).toBeGreaterThan(initialCalls);
    });
  });
});
