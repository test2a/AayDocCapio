import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Globe2, Plug, RefreshCw, Save } from "lucide-react";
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
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import { queryKeys, useOverview, useRegistry } from "@/lib/hooks";
import type { SettingsWeb } from "@/types";
import { CheckboxField, Feedback, NumberField, useSettingsMutation } from "./shared";

export function WebPluginsSection({ web }: { web: SettingsWeb }) {
  const overviewQuery = useOverview();
  const registryQuery = useRegistry();

  const [enabled, setEnabled] = useState(web.enabled);
  const [port, setPort] = useState(web.port);
  const [bindMode, setBindMode] = useState(web.bind_mode);
  const [accessMode, setAccessMode] = useState(web.access_mode);
  const [plugins, setPlugins] = useState<string[]>(web.plugins);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    setEnabled(web.enabled);
    setPort(web.port);
    setBindMode(web.bind_mode);
    setAccessMode(web.access_mode);
    setPlugins(web.plugins);
  }, [web]);

  const mutation = useSettingsMutation(
    (body: {
      enabled?: boolean;
      port?: number;
      bind_mode?: string;
      access_mode?: string;
      plugins?: string[];
    }) => api.updateSettingsWeb(body),
    [queryKeys.overview],
  );

  const restartMutation = useMutation({
    mutationFn: () => api.restartWebServer(),
  });

  const sampleEnabled = plugins.includes("sample_notice");

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">
          Web interface and plugins
        </h2>
        <p className="text-sm text-muted-foreground">
          Control browser access to this server, the network port and local
          plugins. Save changes, then restart the server to apply them.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Server and remote access</CardTitle>
          <CardDescription>
            Details of the running server. The access token is never sent to
            this page; show or rotate it with python -m server --show-token /
            --rotate-token or from desktop Settings.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <p className="font-medium">Local addresses</p>
              {overviewQuery.data?.local_urls?.length ? (
                <ul className="mt-1 list-disc space-y-1 pl-5 font-mono text-xs">
                  {overviewQuery.data.local_urls.map((url) => (
                    <li key={url}>{url}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-muted-foreground">
                  {overviewQuery.isPending
                    ? "Loading..."
                    : web.current.url || "Not available."}
                </p>
              )}
            </div>
            <div>
              <p className="font-medium">Local network addresses</p>
              {overviewQuery.data?.lan_urls?.length ? (
                <ul className="mt-1 list-disc space-y-1 pl-5 font-mono text-xs">
                  {overviewQuery.data.lan_urls.map((url) => (
                    <li key={url}>{url}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-muted-foreground">
                  Limited to this computer.
                </p>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline">
              Running on port {web.current.port}
            </Badge>
            <Badge variant="outline">
              {web.current.bind_mode === "localhost"
                ? "This device only"
                : "Local network (LAN)"}
            </Badge>
            <Badge variant="outline">
              {web.current.auth_mode === "token"
                ? "Token sign-in"
                : "Open access"}
            </Badge>
            {web.token_configured ? (
              <Badge variant="success">Access token ready</Badge>
            ) : null}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Globe2 className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">Web interface</CardTitle>
          </div>
          <CardDescription>
            These settings are saved to the server vault. Use Apply and
            restart to start or stop the web server or change its port and
            network binding.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <CheckboxField
            id="web-enabled"
            label="Enable web interface (browser access)"
            description="Serve this browser interface from the desktop app or standalone server. Turning it off closes the network port after restart."
            checked={enabled}
            onChange={(checked) => {
              setEnabled(checked);
              setFeedback(null);
            }}
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <NumberField
              id="web-port"
              label="Port"
              value={port}
              min={1024}
              max={65535}
              onChange={(value) => {
                setPort(value);
                setFeedback(null);
              }}
              help="A whole number between 1024 and 65535."
            />
            <div className="space-y-2">
              <Label htmlFor="web-bind-mode">Network access</Label>
              <Select
                value={bindMode}
                onValueChange={(value) => {
                  setBindMode(value);
                  setFeedback(null);
                }}
              >
                <SelectTrigger id="web-bind-mode" aria-label="Network access">
                  <SelectValue placeholder="Choose network access" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="lan">Local network (LAN)</SelectItem>
                  <SelectItem value="localhost">This device only</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                Local network lets other devices on your network open the app.
              </p>
            </div>
            <div className="space-y-2">
              <Label htmlFor="web-access-mode">Sign-in mode</Label>
              <Select
                value={accessMode}
                onValueChange={(value) => {
                  setAccessMode(value);
                  setFeedback(null);
                }}
              >
                <SelectTrigger id="web-access-mode" aria-label="Sign-in mode">
                  <SelectValue placeholder="Choose sign-in mode" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="open">Open (no sign-in)</SelectItem>
                  <SelectItem value="token">Token required</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                Token mode asks for the access token. Read it from desktop
                Settings or run python -m server --show-token on the server.
              </p>
            </div>
            <CheckboxField
              id="web-sample-plugin"
              label="Enable sample plugin"
              description="Loads the example plugin in plugins/sample_notice and adds its dashboard widget and page after restart."
              checked={sampleEnabled}
              onChange={(checked) => {
                setPlugins((previous) => {
                  if (checked) {
                    return previous.includes("sample_notice")
                      ? previous
                      : [...previous, "sample_notice"];
                  }
                  return previous.filter((item) => item !== "sample_notice");
                });
                setFeedback(null);
              }}
            />
          </div>
          {accessMode === "token" && !web.token_configured ? (
            <Alert variant="warning">
              <AlertTitle>Access token will be prepared</AlertTitle>
              <AlertDescription>
                Saving with token sign-in creates an access token. Read it from
                desktop Settings or run python -m server --show-token on the
                server before signing in from another device.
              </AlertDescription>
            </Alert>
          ) : null}
          {accessMode === "token" && web.token_configured ? (
            <Alert>
              <AlertTitle>Token sign-in is ready</AlertTitle>
              <AlertDescription>
                Use the access token from desktop Settings or python -m server
                --show-token. It is never shown on this page.
              </AlertDescription>
            </Alert>
          ) : null}
          <Feedback
            error={mutation.isError ? mutation.error : undefined}
            success={feedback}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={mutation.isPending}
              onClick={() => {
                setFeedback(null);
                mutation.mutate(
                  {
                    enabled,
                    port,
                    bind_mode: bindMode,
                    access_mode: accessMode,
                    plugins,
                  },
                  {
                    onSuccess: () =>
                      setFeedback(
                        "Web interface settings saved. Use Apply and restart to apply server changes.",
                      ),
                  },
                );
              }}
            >
              <Save aria-hidden="true" />
              {mutation.isPending ? "Saving..." : "Save web interface settings"}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={restartMutation.isPending}
              onClick={() => {
                setFeedback(null);
                restartMutation.mutate();
              }}
            >
              <RefreshCw aria-hidden="true" />
              {restartMutation.isPending
                ? "Restarting..."
                : "Apply and restart server"}
            </Button>
          </div>
          {restartMutation.isSuccess ? (
            <Feedback success={restartMutation.data.message} />
          ) : null}
          {restartMutation.isError ? (
            <Feedback
              error={restartMutation.error}
              errorTitle="Could not restart the server"
            />
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Plug className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">Plugins</CardTitle>
          </div>
          <CardDescription>
            Local plugins add widgets and pages without changing the core web
            interface. Plugin files live in the plugins folder on the server.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div>
            <p className="font-medium">Configured plugins</p>
            {plugins.length ? (
              <div className="mt-2 flex flex-wrap gap-2">
                {plugins.map((plugin) => (
                  <Badge key={plugin} variant="outline" className="font-mono text-xs">
                    {plugin}
                  </Badge>
                ))}
              </div>
            ) : (
              <p className="mt-1 text-muted-foreground">
                No plugins are enabled.
              </p>
            )}
          </div>
          <div>
            <p className="font-medium">Loaded plugins</p>
            {registryQuery.isPending ? (
              <p className="mt-1 text-muted-foreground">Loading plugins...</p>
            ) : registryQuery.isError ? (
              <p className="mt-1 text-muted-foreground">
                Could not load plugins.
              </p>
            ) : registryQuery.data?.plugins?.length ? (
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {registryQuery.data.plugins.map((plugin) => (
                  <li key={plugin.id}>
                    <span className="font-medium">{plugin.name}</span>{" "}
                    <span className="font-mono text-xs text-muted-foreground">
                      ({plugin.id})
                    </span>
                    {plugin.description ? (
                      <span className="block text-xs text-muted-foreground">
                        {plugin.description}
                      </span>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-muted-foreground">
                No plugins are loaded. Enable the sample plugin above and
                restart the server to try it.
              </p>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
