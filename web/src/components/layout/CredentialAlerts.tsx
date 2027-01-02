import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Pencil, X } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { queryKeys, useWrongCredentials } from "@/lib/hooks";

const PORTAL_LABELS: Record<string, string> = {
  income_tax: "Income Tax",
  gst: "GST",
  tds: "TDS",
};

interface CredentialEventEnvelope {
  type?: string;
  revision?: number;
  client_id?: string;
  client_key?: string;
  client_name?: string;
  portal?: string;
  portal_label?: string;
  flagged_at?: string;
  last_attempt?: string;
  reason?: string;
  updated?: number;
  unmatched?: number;
  invalid?: number;
}

interface CredentialNotification {
  id: string;
  clientId: string;
  clientKey: string;
  clientName: string;
  portal: string;
  portalLabel: string;
  reason: string;
}

function portalLabelFor(envelope: CredentialEventEnvelope): string {
  const explicit = (envelope.portal_label ?? "").trim();
  if (explicit) return explicit;
  const portal = (envelope.portal ?? "").trim();
  return PORTAL_LABELS[portal] ?? portal ?? "Portal";
}

/**
 * Global wrong-credentials awareness: a persistent warning while any client
 * has a rejected portal login, plus non-modal notices from the authenticated
 * credential event stream with a direct update-password action.
 */
export function CredentialAlerts() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const wrongQuery = useWrongCredentials();
  const [notifications, setNotifications] = useState<CredentialNotification[]>(
    [],
  );

  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    let disposed = false;
    let openedBefore = false;

    const refresh = () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.wrongCredentials });
      void queryClient.invalidateQueries({ queryKey: queryKeys.clients });
    };

    const source = new EventSource("/api/credentials/events", {
      withCredentials: true,
    });

    const handleOpen = () => {
      if (disposed) return;
      if (openedBefore) refresh();
      openedBefore = true;
    };

    const handleError = () => {
      // EventSource reconnects on its own; never escalate to the global
      // unauthorized handler from a background stream.
    };

    const handleFailure = (envelope: CredentialEventEnvelope) => {
      const clientId = (envelope.client_id ?? "").trim();
      const clientKey = (envelope.client_key ?? "").trim();
      const clientName =
        (envelope.client_name ?? "").trim() || clientKey || "A client";
      const portal = (envelope.portal ?? "").trim();
      const portalLabel = portalLabelFor(envelope);
      const reason = (envelope.reason ?? "").trim();
      const id = `${clientId || clientKey}|${portal}`;
      setNotifications((current) => {
        const next = current.filter((entry) => entry.id !== id);
        next.push({
          id,
          clientId,
          clientKey,
          clientName,
          portal,
          portalLabel,
          reason,
        });
        return next.slice(-4);
      });
      refresh();
    };

    const handleCleared = (envelope: CredentialEventEnvelope) => {
      const clientId = (envelope.client_id ?? "").trim();
      const clientKey = (envelope.client_key ?? "").trim();
      const portal = (envelope.portal ?? "").trim();
      setNotifications((current) =>
        current.filter((entry) => {
          const sameClient =
            (clientId && entry.clientId === clientId) ||
            (!clientId && clientKey && entry.clientKey === clientKey);
          if (!sameClient) return true;
          return Boolean(portal) && entry.portal !== portal;
        }),
      );
      refresh();
    };

    const handleImported = (envelope: CredentialEventEnvelope) => {
      if ((envelope.updated ?? 0) > 0) {
        setNotifications([]);
      }
      refresh();
    };

    const handleData = (raw: string) => {
      if (disposed) return;
      let parsed: unknown;
      try {
        parsed = JSON.parse(raw) as unknown;
      } catch {
        return;
      }
      if (parsed === null || typeof parsed !== "object") return;
      const envelope = parsed as CredentialEventEnvelope;
      switch (envelope.type) {
        case "credential_failure":
          handleFailure(envelope);
          break;
        case "credential_cleared":
          handleCleared(envelope);
          break;
        case "credentials_imported":
          handleImported(envelope);
          break;
        default:
          // "hello" and unknown envelopes need no UI change.
          break;
      }
    };

    const messageHandler = (event: MessageEvent<string>) => {
      handleData(String(event.data ?? ""));
    };
    const openHandler = () => handleOpen();
    const errorHandler = () => handleError();

    if (typeof source.addEventListener === "function") {
      source.addEventListener("message", messageHandler);
      source.addEventListener("open", openHandler);
      source.addEventListener("error", errorHandler);
    }
    source.onmessage = messageHandler;
    source.onopen = openHandler;
    source.onerror = errorHandler;

    return () => {
      disposed = true;
      source.close();
    };
  }, [queryClient]);

  function dismiss(id: string) {
    setNotifications((current) => current.filter((entry) => entry.id !== id));
  }

  function openUpdate(notification: CredentialNotification) {
    if (notification.clientId) {
      const params = new URLSearchParams({
        edit: notification.clientId,
        portal: notification.portal,
      });
      navigate(`/clients?${params.toString()}`);
    } else {
      navigate("/clients/wrong-credentials");
    }
    dismiss(notification.id);
  }

  const items = wrongQuery.data?.items ?? [];
  const count = wrongQuery.data?.count ?? items.length;
  const clientCount =
    wrongQuery.data?.client_count ??
    new Set(items.map((item) => item.client_id || item.client_key)).size;

  return (
    <>
      {count > 0 ? (
        <div
          role="status"
          aria-label="Wrong credentials warning"
          className="border-b border-amber-500/40 bg-amber-50/80 px-4 py-2 text-amber-950 dark:bg-amber-950/30 dark:text-amber-100 sm:px-6 lg:px-8"
        >
          <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 text-sm">
            <AlertTriangle
              className="size-4 shrink-0"
              aria-hidden="true"
            />
            <span className="min-w-0 flex-1">
              {count} wrong credential {count === 1 ? "warning" : "warnings"}{" "}
              across {clientCount} {clientCount === 1 ? "client" : "clients"}.
              Automatic sync is skipping them until the passwords are updated.
            </span>
            <Button asChild variant="outline" size="sm">
              <Link to="/clients/wrong-credentials">
                View wrong credentials
              </Link>
            </Button>
          </div>
        </div>
      ) : null}

      {notifications.length > 0 ? (
        <div
          aria-label="Credential notifications"
          className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2"
        >
          {notifications.map((notification) => (
            <Alert
              key={notification.id}
              variant="warning"
              className="pointer-events-auto shadow-lg"
            >
              <AlertTriangle aria-hidden="true" />
              <div className="flex items-start justify-between gap-2 pl-7">
                <div className="min-w-0 space-y-1">
                  <AlertTitle>
                    {notification.clientName} — {notification.portalLabel}
                  </AlertTitle>
                  <AlertDescription className="space-y-2">
                    <p>
                      The {notification.portalLabel} portal rejected the saved
                      credentials
                      {notification.reason ? `: ${notification.reason}` : "."}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => openUpdate(notification)}
                      >
                        <Pencil aria-hidden="true" />
                        Update password
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          navigate("/clients/wrong-credentials");
                          dismiss(notification.id);
                        }}
                      >
                        View wrong credentials
                      </Button>
                    </div>
                  </AlertDescription>
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="size-7 shrink-0"
                  aria-label={`Dismiss warning for ${notification.clientName}`}
                  onClick={() => dismiss(notification.id)}
                >
                  <X aria-hidden="true" />
                </Button>
              </div>
            </Alert>
          ))}
        </div>
      ) : null}
    </>
  );
}
