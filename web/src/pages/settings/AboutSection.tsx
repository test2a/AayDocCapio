import { Info, Keyboard } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export function AboutSection({
  appVersion,
  authMode,
}: {
  appVersion: string | null;
  authMode: string;
}) {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">
          About and shortcuts
        </h2>
        <p className="text-sm text-muted-foreground">
          Version, sign-in mode and keyboard shortcuts for this browser
          interface.
        </p>
      </div>

      <Alert>
        <Info aria-hidden="true" />
        <AlertTitle>About this server</AlertTitle>
        <AlertDescription className="space-y-2">
          <p>
            App version:{" "}
            <span className="font-medium">{appVersion ?? "Unknown"}</span>
            {" · "}
            Sign-in mode:{" "}
            <span className="font-medium">
              {authMode === "token" ? "Token required" : "Open (no sign-in)"}
            </span>
          </p>
          <p>
            This web page and the desktop app share the same vault on the
            server, so changes to settings are visible in both. Server port,
            network binding and access token changes are made under Web and
            plugins and take effect after restarting the desktop app.
          </p>
        </AlertDescription>
      </Alert>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Keyboard className="size-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-base">Keyboard shortcuts</CardTitle>
          </div>
          <CardDescription>
            Shortcuts available in the web interface. Desktop shortcut
            customisation stays in the desktop app.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <div className="flex items-center justify-between gap-4 rounded-lg border border-border/70 bg-background/60 p-3">
              <dt>Open command palette</dt>
              <dd>
                <kbd className="rounded border bg-muted px-1.5 py-0.5 font-mono text-xs">
                  Ctrl / Cmd + K
                </kbd>
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4 rounded-lg border border-border/70 bg-background/60 p-3">
              <dt>Move through command results</dt>
              <dd>
                <kbd className="rounded border bg-muted px-1.5 py-0.5 font-mono text-xs">
                  Up / Down
                </kbd>
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4 rounded-lg border border-border/70 bg-background/60 p-3">
              <dt>Close a dialog or the palette</dt>
              <dd>
                <kbd className="rounded border bg-muted px-1.5 py-0.5 font-mono text-xs">
                  Esc
                </kbd>
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4 rounded-lg border border-border/70 bg-background/60 p-3">
              <dt>Skip to page content</dt>
              <dd>
                <kbd className="rounded border bg-muted px-1.5 py-0.5 font-mono text-xs">
                  Tab on page load
                </kbd>
              </dd>
            </div>
          </dl>
        </CardContent>
      </Card>
    </div>
  );
}
