import { useEffect, useState } from "react";

/**
 * Typed placeholder for the Phase 1 server-sent events stream.
 * The hook is inert until a URL is supplied; Phase 1 will pass the
 * job-progress endpoint and consume `events`.
 */
export interface JobEvent {
  type: string;
  jobId?: string;
  status?: string;
  message?: string;
  progress?: number;
  payload?: Record<string, unknown>;
}

export type SseStatus = "idle" | "connecting" | "open" | "closed" | "error";

export interface JobEventsState {
  status: SseStatus;
  events: JobEvent[];
}

export function useJobEvents(url?: string): JobEventsState {
  const [state, setState] = useState<JobEventsState>({ status: "idle", events: [] });

  useEffect(() => {
    if (!url || typeof EventSource === "undefined") {
      setState({ status: "idle", events: [] });
      return;
    }

    setState((prev) => ({ ...prev, status: "connecting" }));
    const source = new EventSource(url, { withCredentials: true });

    source.onopen = () => setState((prev) => ({ ...prev, status: "open" }));
    source.onerror = () => setState((prev) => ({ ...prev, status: "error" }));
    source.onmessage = (event: MessageEvent<string>) => {
      try {
        const parsed = JSON.parse(event.data) as JobEvent;
        setState((prev) => ({ status: "open", events: [...prev.events.slice(-99), parsed] }));
      } catch {
        // Ignore keep-alive frames that are not JSON events.
      }
    };

    return () => {
      source.close();
      setState({ status: "closed", events: [] });
    };
  }, [url]);

  return state;
}
