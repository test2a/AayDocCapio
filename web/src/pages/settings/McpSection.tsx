import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Copy, KeyRound, Plug, RefreshCw, Save } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { api } from "@/lib/api";
import type { SettingsMcp } from "@/types";
import { CheckboxField, Feedback, NumberField, useSettingsMutation } from "./shared";

export function McpSection({ mcp }: { mcp: SettingsMcp }) {
  const [enabled, setEnabled] = useState(mcp.enabled);
  const [port, setPort] = useState(mcp.port);
  const [writeEnabled, setWriteEnabled] = useState(mcp.write_enabled);
  const [fullDataEnabled, setFullDataEnabled] = useState(mcp.full_data_enabled);
  const [allowCredentials, setAllowCredentials] = useState(
    mcp.allow_credentials,
  );
  const [feedback, setFeedback] = useState<string | null>(null);
  const [copyFeedback, setCopyFeedback] = useState<string | null>(null);

  useEffect(() => {
    setEnabled(mcp.enabled);
    setPort(mcp.port);
    setWriteEnabled(mcp.write_enabled);
    setFullDataEnabled(mcp.full_data_enabled);
    setAllowCredentials(mcp.allow_credentials);
  }, [mcp]);

  const mutation = useSettingsMutation(
    (body: {
      enabled?: boolean;
      port?: number;
      write_enabled?: boolean;
      full_data_enabled?: boolean;
      allow_credentials?: boolean;
    }) => api.updateSettingsMcp(body),
  );

  const rotateMutation = useMutation({
    mutationFn: () => api.rotateMcpToken(),
  });

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">
          MCP server (local AI tools)
        </h2>
        <p className="text-sm text-muted-foreground">
          Lets AI assistants such as Claude Desktop or Cursor use local
          AayDocCapio tools. Off by default, loopback 127.0.0.1 only, token
          required, every call audited.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">MCP server status</CardTitle>
          <CardDescription>
            Current state of the local MCP server. The access token is never
            sent to this page.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            {mcp.running ? (
              <Badge variant="success">Running</Badge>
            ) : (
              <Badge variant="outline">Stopped</Badge>
            )}
            <Badge variant="outline">Port {mcp.port}</Badge>
            <Badge variant="outline">
              {mcp.connected_clients} connected clients
            </Badge>
            <Badge variant="outline">
              Loopback only ({mcp.host || "127.0.0.1"})
            </Badge>
            {mcp.effective_write_enabled ? (
              <Badge variant="warning">Write actions allowed</Badge>
            ) : (
              <Badge variant="outline">Read-only</Badge>
            )}
            {mcp.effective_full_data_enabled ? (
              <Badge variant="warning">Raw data (full access)</Badge>
            ) : (
              <Badge variant="outline">PII sanitized</Badge>
            )}
            {mcp.effective_credentials_enabled ? (
              <Badge variant="destructive">Credential tools enabled</Badge>
            ) : (
              <Badge variant="outline">Credentials blocked</Badge>
            )}
            {mcp.token_configured ? (
              <Badge variant="success">Access token ready</Badge>
            ) : null}
          </div>
          {mcp.running && mcp.url ? (
            <div>
              <p className="font-medium">Server address</p>
              <p className="mt-1 font-mono text-xs">{mcp.url}</p>
            </div>
          ) : null}
          {mcp.error ? (
            <Alert variant="destructive">
              <AlertTitle>MCP server error</AlertTitle>
              <AlertDescription>{mcp.error}</AlertDescription>
            </Alert>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Plug className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">MCP server settings</CardTitle>
          </div>
          <CardDescription>
            These settings are saved to the shared vault. When the desktop app
            is running, changes restart the MCP server immediately.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <CheckboxField
            id="mcp-enabled"
            label="Enable MCP server"
            description="Serve the local MCP endpoint for AI assistants. The desktop app is unaffected when this is off."
            checked={enabled}
            onChange={(checked) => {
              setEnabled(checked);
              setFeedback(null);
            }}
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <NumberField
              id="mcp-port"
              label="Port"
              value={port}
              min={1024}
              max={65535}
              onChange={(value) => {
                setPort(value);
                setFeedback(null);
              }}
              help="Default 8766. Must be between 1024 and 65535 and differ from the web interface port."
            />
            <CheckboxField
              id="mcp-write-enabled"
              label="Allow write actions"
              description="Every write or destructive call still needs confirm: true and is audited."
              checked={writeEnabled}
              onChange={(checked) => {
                setWriteEnabled(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="mcp-full-data-enabled"
              label="Trusted agent full data access"
              description="Return raw data without PII sanitization (passwords, DOB, PAN, email, raw portal fields and local paths). Off by default."
              checked={fullDataEnabled}
              onChange={(checked) => {
                setFullDataEnabled(checked);
                setFeedback(null);
              }}
            />
            <CheckboxField
              id="mcp-allow-credentials"
              label="Allow credential tools"
              description="Let AI clients read, list wrong, and update saved portal credentials. This is an explicit opt-in exception to password redaction. Off by default."
              checked={allowCredentials}
              onChange={(checked) => {
                setAllowCredentials(checked);
                setFeedback(null);
              }}
            />
          </div>
          {allowCredentials ? (
            <Alert variant="destructive">
              <AlertTitle>Credential access enabled for MCP clients</AlertTitle>
              <AlertDescription>
                Tools can return saved portal passwords and update client
                credentials. Updates require write actions to be allowed and
                confirm: true. Keep this off unless you need an AI agent to fix
                wrong credentials or onboard clients. The MCP audit log stays
                redacted.
              </AlertDescription>
            </Alert>
          ) : null}
          {fullDataEnabled ? (
            <Alert variant="warning">
              <AlertTitle>Raw data returned to MCP clients</AlertTitle>
              <AlertDescription>
                Tool results are returned without PII sanitization. Enable this
                only for trusted agents. The MCP audit log stays redacted.
              </AlertDescription>
            </Alert>
          ) : null}
          {writeEnabled ? (
            <Alert variant="warning">
              <AlertTitle>Write actions allowed</AlertTitle>
              <AlertDescription>
                AI clients will be able to request local tools that change
                data. Every write or destructive call still needs confirm:
                true and is recorded in the audit log.
              </AlertDescription>
            </Alert>
          ) : null}
          <Feedback
            error={mutation.isError ? mutation.error : undefined}
            success={feedback}
          />
          <Button
            type="button"
            disabled={mutation.isPending}
            onClick={() => {
              setFeedback(null);
              mutation.mutate(
                {
                  enabled,
                  port,
                  write_enabled: writeEnabled,
                  full_data_enabled: fullDataEnabled,
                  allow_credentials: allowCredentials,
                },
                {
                  onSuccess: (data) => {
                    const next = data.mcp;
                    if (next.restart_required) {
                      setFeedback(
                        "MCP server settings saved. Start or restart the MCP server from desktop Settings or with python -m server.mcp (HTTP mode).",
                      );
                    } else if (next.running) {
                      setFeedback(
                        `MCP server settings saved and applied: running on port ${next.port}.`,
                      );
                    } else {
                      setFeedback(
                        "MCP server settings saved and applied: server stopped.",
                      );
                    }
                  },
                },
              );
            }}
          >
            <Save aria-hidden="true" />
            {mutation.isPending ? "Saving..." : "Save MCP server settings"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <KeyRound className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">Access token</CardTitle>
          </div>
          <CardDescription>
            The access token is never shown in the browser. Copy it from
            desktop Settings &gt; MCP Server or run python -m server.mcp
            --show-token on the server.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <Feedback
            error={rotateMutation.isError ? rotateMutation.error : undefined}
            success={rotateMutation.data?.message}
            errorTitle="Could not regenerate the token"
          />
          <Button
            type="button"
            variant="outline"
            disabled={rotateMutation.isPending}
            onClick={() => {
              rotateMutation.mutate();
            }}
          >
            <RefreshCw aria-hidden="true" />
            {rotateMutation.isPending ? "Regenerating..." : "Regenerate token"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Copy className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">Client configuration</CardTitle>
          </div>
          <CardDescription>
            Paste this into your AI client configuration. Replace the
            placeholder &lt;your MCP access token&gt; with the real token. See
            Documentation/MCP_SERVER.md for Claude Desktop and Cursor setup.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <pre className="overflow-x-auto rounded-md border bg-muted/50 p-3 font-mono text-xs">
            {mcp.snippet}
          </pre>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setCopyFeedback(null);
                const writeText = navigator.clipboard?.writeText;
                if (!writeText) {
                  setCopyFeedback("Could not copy: clipboard is not available.");
                  return;
                }
                void writeText
                  .call(navigator.clipboard, mcp.snippet)
                  .then(() => setCopyFeedback("Copied configuration to clipboard."))
                  .catch(() =>
                    setCopyFeedback("Could not copy configuration to clipboard."),
                  );
              }}
            >
              <Copy aria-hidden="true" />
              Copy configuration
            </Button>
            {copyFeedback ? (
              <span className="text-xs text-muted-foreground">
                {copyFeedback}
              </span>
            ) : null}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
