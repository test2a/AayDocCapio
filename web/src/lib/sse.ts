import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { QueryClientContext, type QueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { queryKeys } from "@/lib/hooks";
import { isTerminalJobStatus, type Job, type JobLogLine, type JobSummary } from "@/types";

/** Backwards-compatible shape for the old placeholder hook. */
export interface JobEvent {
  type: string;
  seq?: number;
  jobId?: string;
  status?: string;
  message?: string;
  progress?: number;
  job?: Job;
  line?: string;
  ts?: string;
  payload?: Record<string, unknown>;
}

export type SseStatus = "idle" | "connecting" | "open" | "closed" | "error";
export type JobStreamStatus =
  | "idle"
  | "connecting"
  | "live"
  | "reconnecting"
  | "offline"
  | "closed";

export type ConnectionLabel = "Live" | "Reconnecting" | "Offline";

export interface JobStreamState {
  status: JobStreamStatus;
  /** Plain label for the UI: Live / Reconnecting / Offline. */
  connectionLabel: ConnectionLabel;
  events: JobEvent[];
  retry: () => void;
  refresh: () => Promise<void>;
}

export interface JobEventsState {
  status: SseStatus;
  events: JobEvent[];
}

function connectionLabelFor(status: JobStreamStatus): ConnectionLabel {
  if (status === "live") return "Live";
  if (status === "connecting" || status === "reconnecting") return "Reconnecting";
  return "Offline";
}

export function mergeLogLines(
  existing: JobLogLine[],
  incoming: JobLogLine[],
): JobLogLine[] {
  const bySeq = new Map<number, JobLogLine>();
  for (const line of existing) bySeq.set(line.seq, line);
  for (const line of incoming) bySeq.set(line.seq, line);
  return [...bySeq.values()].sort((a, b) => a.seq - b.seq);
}

function toSummary(job: Job): JobSummary {
  return { ...job };
}

/**
 * Replace the cached job with the server job (rows always replaced, never
 * appended to) while merging log lines by seq so a reconnect snapshot or a
 * replayed log event cannot duplicate or drop lines. Also keeps the jobs
 * list cache in step. Returns true when the job is terminal.
 */
export function applyJobToCache(queryClient: QueryClient | null, incoming: Job): boolean {
  if (!queryClient) return isTerminalJobStatus(incoming.status);
  const key = queryKeys.job(incoming.id);
  const previous = queryClient.getQueryData<{ job: Job }>(key);
  const previousStatus = previous?.job.status;
  const mergedLogs = mergeLogLines(previous?.job.logs ?? [], incoming.logs ?? []);
  const job: Job = { ...incoming, logs: mergedLogs };
  queryClient.setQueryData(key, { job });
  queryClient.setQueryData<{ jobs: JobSummary[] }>(queryKeys.jobs, (old) => {
    if (!old) return old;
    const exists = old.jobs.some((entry) => entry.id === job.id);
    const jobs = exists
      ? old.jobs.map((entry) => (entry.id === job.id ? toSummary(job) : entry))
      : [toSummary(job), ...old.jobs];
    return { jobs };
  });
  const terminal = isTerminalJobStatus(job.status);
  if (terminal) {
    void queryClient.invalidateQueries({ queryKey: queryKeys.jobs });
    void queryClient.invalidateQueries({ queryKey: queryKeys.overview });
  } else if (previousStatus && previousStatus !== job.status) {
    void queryClient.invalidateQueries({ queryKey: queryKeys.overview });
  }
  return terminal;
}

/** Append one log line unless its seq is already present in the cached job. */
export function applyLogLineToCache(
  queryClient: QueryClient | null,
  jobId: string,
  line: JobLogLine,
): boolean {
  if (!queryClient) return false;
  const key = queryKeys.job(jobId);
  const previous = queryClient.getQueryData<{ job: Job }>(key);
  if (!previous) return false;
  if (previous.job.logs.some((entry) => entry.seq === line.seq)) return false;
  const job: Job = {
    ...previous.job,
    logs: mergeLogLines(previous.job.logs, [line]),
  };
  queryClient.setQueryData(key, { job });
  return true;
}

interface SseEnvelope {
  type?: unknown;
  seq?: unknown;
  job?: unknown;
  job_id?: unknown;
  line?: unknown;
  ts?: unknown;
}

function isJob(value: unknown): value is Job {
  return (
    value !== null &&
    typeof value === "object" &&
    "id" in value &&
    "status" in value &&
    "rows" in value
  );
}

const POLL_MS = 2000;

/**
 * Live stream for one job. Opens EventSource with credentials, applies
 * snapshot/job/log events by seq (dedupe), and falls back to polling
 * GET /api/jobs/{id} while the stream is down and the job is not finished.
 * The browser reconnects EventSource automatically (Last-Event-ID); a
 * manual retry/refresh is also exposed for when the stream is closed.
 */
export function useJobStream(
  jobId: string | null | undefined,
  enabled = true,
): JobStreamState {
  const queryClient = useContext(QueryClientContext) ?? null;
  const [status, setStatus] = useState<JobStreamStatus>("idle");
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [retryNonce, setRetryNonce] = useState(0);
  const lastJobSeqRef = useRef(-1);
  const seenLogSeqRef = useRef<Set<number>>(new Set());
  const pendingLogsRef = useRef<JobLogLine[]>([]);

  const retry = useCallback(() => {
    setRetryNonce((value) => value + 1);
  }, []);

  const refresh = useCallback(async () => {
    if (!jobId) return;
    try {
      const { job } = await api.getJob(jobId);
      applyJobToCache(queryClient, job);
    } catch {
      // Keep the current view; the stream/polling will surface Offline.
    }
    setRetryNonce((value) => value + 1);
  }, [jobId, queryClient]);

  useEffect(() => {
    // Reset per-job dedupe state whenever the job (or a manual retry) changes.
    lastJobSeqRef.current = -1;
    seenLogSeqRef.current = new Set();
    pendingLogsRef.current = [];
    setEvents([]);

    if (!jobId || !enabled) {
      setStatus(jobId ? "closed" : "idle");
      return;
    }

    let disposed = false;
    let pollTimer: number | undefined;
    let source: EventSource | null = null;

    const cached = queryClient?.getQueryData<{ job: Job }>(queryKeys.job(jobId));
    if (cached) {
      for (const line of cached.job.logs ?? []) seenLogSeqRef.current.add(line.seq);
    }

    const stopPolling = () => {
      if (pollTimer !== undefined) {
        window.clearInterval(pollTimer);
        pollTimer = undefined;
      }
    };

    const pollOnce = async () => {
      try {
        const { job } = await api.getJob(jobId);
        if (disposed) return;
        for (const line of job.logs ?? []) seenLogSeqRef.current.add(line.seq);
        const terminal = applyJobToCache(queryClient, job);
        if (terminal) {
          stopPolling();
          source?.close();
          setStatus("closed");
        }
      } catch {
        if (!disposed) setStatus("offline");
      }
    };

    const startPolling = () => {
      if (pollTimer !== undefined) return;
      void pollOnce();
      pollTimer = window.setInterval(() => void pollOnce(), POLL_MS);
    };

    const recordEvent = (event: JobEvent) =>
      setEvents((prev) => [...prev.slice(-99), event]);

    const handleData = (raw: string) => {
      let parsed: unknown;
      try {
        parsed = JSON.parse(raw) as unknown;
      } catch {
        return; // keep-alive comments and non-JSON frames are ignored
      }
      if (parsed === null || typeof parsed !== "object") return;
      const envelope = parsed as SseEnvelope;
      const seq = typeof envelope.seq === "number" ? envelope.seq : undefined;
      const type = typeof envelope.type === "string" ? envelope.type : "";

      setStatus((prev) => (prev === "closed" ? prev : "live"));

      if ((type === "snapshot" || type === "job") && isJob(envelope.job)) {
        if (seq !== undefined && seq < lastJobSeqRef.current) return;
        if (seq !== undefined) lastJobSeqRef.current = seq;
        const merged: Job = {
          ...envelope.job,
          logs: mergeLogLines(pendingLogsRef.current, envelope.job.logs ?? []),
        };
        pendingLogsRef.current = [];
        for (const line of merged.logs) seenLogSeqRef.current.add(line.seq);
        const terminal = applyJobToCache(queryClient, merged);
        recordEvent({
          type,
          seq,
          jobId: merged.id,
          status: merged.status,
          message: merged.message,
          progress: merged.progress?.percent,
          job: merged,
        });
        if (terminal) {
          stopPolling();
          source?.close();
          setStatus("closed");
        }
        return;
      }

      if (type === "log" && typeof envelope.line === "string") {
        const lineSeq = seq ?? -1;
        const line: JobLogLine = {
          seq: lineSeq,
          ts: typeof envelope.ts === "string" ? envelope.ts : "",
          line: envelope.line,
        };
        recordEvent({
          type,
          seq,
          jobId: typeof envelope.job_id === "string" ? envelope.job_id : jobId,
          line: line.line,
          ts: line.ts,
        });
        if (lineSeq >= 0 && seenLogSeqRef.current.has(lineSeq)) return;
        const cachedJob = queryClient?.getQueryData<{ job: Job }>(queryKeys.job(jobId));
        if (cachedJob && cachedJob.job.logs.some((entry) => entry.seq === lineSeq)) {
          if (lineSeq >= 0) seenLogSeqRef.current.add(lineSeq);
          return;
        }
        if (lineSeq >= 0) seenLogSeqRef.current.add(lineSeq);
        const applied = applyLogLineToCache(queryClient, jobId, line);
        if (!applied) pendingLogsRef.current.push(line);
        return;
      }

      // Unknown envelope: keep it for legacy consumers, otherwise ignore.
      recordEvent({ type, seq });
    };

    const onOpen = () => {
      if (disposed) return;
      stopPolling();
      setStatus("live");
    };
    const onError = () => {
      if (disposed) return;
      const readyState = source?.readyState;
      setStatus(readyState === 2 ? "offline" : "reconnecting");
      startPolling();
    };

    if (typeof EventSource === "undefined") {
      setStatus("offline");
      startPolling();
    } else {
      setStatus("connecting");
      source = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/events`, {
        withCredentials: true,
      });
      const messageHandler = (event: MessageEvent<string>) => {
        if (!disposed) handleData(String(event.data ?? ""));
      };
      const errorHandler = () => onError();
      const openHandler = () => onOpen();
      // Attach both ways: real EventSource supports both, and hand-rolled
      // test doubles may only implement one. Seq dedupe makes any double
      // delivery harmless.
      if (typeof source.addEventListener === "function") {
        source.addEventListener("message", messageHandler);
        source.addEventListener("error", errorHandler);
        source.addEventListener("open", openHandler);
      }
      source.onmessage = messageHandler;
      source.onerror = errorHandler;
      source.onopen = openHandler;
    }

    return () => {
      disposed = true;
      stopPolling();
      source?.close();
      setStatus("closed");
    };
  }, [jobId, enabled, retryNonce, queryClient]);

  return {
    status,
    connectionLabel: connectionLabelFor(status),
    events,
    retry,
    refresh,
  };
}

/** Legacy placeholder signature, now backed by the real job stream. */
export function useJobEvents(url?: string): JobEventsState {
  const match = url ? /\/jobs\/([^/]+)\/events/.exec(url) : null;
  const jobId = match ? decodeURIComponent(match[1]) : null;
  const stream = useJobStream(jobId, Boolean(jobId));
  const status: SseStatus =
    stream.status === "live"
      ? "open"
      : stream.status === "connecting" || stream.status === "reconnecting"
        ? "connecting"
        : stream.status === "offline"
          ? "error"
          : stream.status === "closed"
            ? "closed"
            : "idle";
  return { status, events: stream.events };
}
