import { useEffect, useState } from "react";
import { FolderOpen, RotateCcw, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api";
import { queryKeys } from "@/lib/hooks";
import type { SettingsGeneral } from "@/types";
import { CheckboxField, Feedback, useSettingsMutation } from "./shared";

export function GeneralSection({ general }: { general: SettingsGeneral }) {
  const [headless, setHeadless] = useState(general.headless);
  const [autoMinimise, setAutoMinimise] = useState(general.auto_minimise);
  const [showSplash, setShowSplash] = useState(general.show_splash);
  const [outputFolder, setOutputFolder] = useState("");
  const [generalFeedback, setGeneralFeedback] = useState<string | null>(null);
  const [folderFeedback, setFolderFeedback] = useState<string | null>(null);

  useEffect(() => {
    setHeadless(general.headless);
    setAutoMinimise(general.auto_minimise);
    setShowSplash(general.show_splash);
  }, [general]);

  const generalMutation = useSettingsMutation(
    (body: {
      headless?: boolean;
      auto_minimise?: boolean;
      show_splash?: boolean;
    }) => api.updateSettingsGeneral(body),
    [queryKeys.overview],
  );
  const folderMutation = useSettingsMutation(
    (body: { output_folder?: string; reset_output_folder?: boolean }) =>
      api.updateSettingsGeneral(body),
    [queryKeys.jobsOptions, queryKeys.overview],
  );

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">General</h2>
        <p className="text-sm text-muted-foreground">
          Behaviour of the desktop app on this computer and where downloaded
          documents are saved.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Desktop app behaviour</CardTitle>
          <CardDescription>
            These preferences apply the next time AayDocCapio starts on this
            computer.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-3">
            <CheckboxField
              id="general-headless"
              label="Run in background (hide browser)"
              description="Keep the automation browser window hidden while downloads run. Turn this off to watch progress or handle a CAPTCHA."
              checked={headless}
              onChange={(checked) => {
                setHeadless(checked);
                setGeneralFeedback(null);
              }}
            />
            <CheckboxField
              id="general-auto-minimise"
              label="Send to system tray when a download starts"
              description="Hide the desktop app to the system tray while a batch runs, then restore it when the batch finishes."
              checked={autoMinimise}
              onChange={(checked) => {
                setAutoMinimise(checked);
                setGeneralFeedback(null);
              }}
            />
            <CheckboxField
              id="general-show-splash"
              label="Show splash screen on startup"
              description="Show the AayDocCapio logo screen briefly while the desktop app starts."
              checked={showSplash}
              onChange={(checked) => {
                setShowSplash(checked);
                setGeneralFeedback(null);
              }}
            />
          </div>
          <Feedback
            error={generalMutation.isError ? generalMutation.error : undefined}
            success={generalFeedback}
          />
          <Button
            type="button"
            disabled={generalMutation.isPending}
            onClick={() => {
              setGeneralFeedback(null);
              generalMutation.mutate(
                {
                  headless,
                  auto_minimise: autoMinimise,
                  show_splash: showSplash,
                },
                {
                  onSuccess: () => setGeneralFeedback("General settings saved."),
                },
              );
            }}
          >
            <Save aria-hidden="true" />
            {generalMutation.isPending ? "Saving..." : "Save general settings"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Output folder</CardTitle>
          <CardDescription>
            Where downloaded documents are saved on the computer running
            AayDocCapio. The full server path is never sent back to this
            browser.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="rounded-lg border border-border/70 bg-muted/40 p-3">
            <p className="text-sm font-medium">
              {general.output_folder_configured
                ? "A custom output folder is configured."
                : "The default Downloads folder is in use."}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              Folder changes apply to new download jobs. Existing files stay
              where they are.
            </p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="general-output-folder">
              Change output folder
            </Label>
            <Input
              id="general-output-folder"
              value={outputFolder}
              onChange={(event) => {
                setOutputFolder(event.target.value);
                setFolderFeedback(null);
              }}
              placeholder="Full folder path on the computer running AayDocCapio"
              spellCheck={false}
              autoComplete="off"
            />
            <p className="text-xs text-muted-foreground">
              The folder must already exist on the server computer. Enter an
              absolute path such as C:\Users\Sample\Downloads.
            </p>
          </div>
          <Feedback
            error={folderMutation.isError ? folderMutation.error : undefined}
            success={folderFeedback}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={
                folderMutation.isPending || outputFolder.trim().length === 0
              }
              onClick={() => {
                setFolderFeedback(null);
                folderMutation.mutate(
                  { output_folder: outputFolder.trim() },
                  {
                    onSuccess: () => {
                      setOutputFolder("");
                      setFolderFeedback("Output folder saved.");
                    },
                  },
                );
              }}
            >
              <FolderOpen aria-hidden="true" />
              {folderMutation.isPending ? "Saving..." : "Save output folder"}
            </Button>
            {general.output_folder_configured ? (
              <Button
                type="button"
                variant="outline"
                disabled={folderMutation.isPending}
                onClick={() => {
                  setFolderFeedback(null);
                  folderMutation.mutate(
                    { reset_output_folder: true },
                    {
                      onSuccess: () => {
                        setOutputFolder("");
                        setFolderFeedback("Output folder reset to the default.");
                      },
                    },
                  );
                }}
              >
                <RotateCcw aria-hidden="true" />
                Reset to default
              </Button>
            ) : null}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
