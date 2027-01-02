import { useEffect, useState } from "react";
import { PlugZap, Save, Sparkles } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { queryKeys } from "@/lib/hooks";
import type { SettingsAI } from "@/types";
import { CheckboxField, Feedback, errorText, useSettingsMutation } from "./shared";

export function AISection({ ai }: { ai: SettingsAI }) {
  const [enabled, setEnabled] = useState(ai.enabled);
  const [provider, setProvider] = useState(ai.provider);
  const [baseUrl, setBaseUrl] = useState(ai.base_url);
  const [model, setModel] = useState(ai.model);
  const [instructions, setInstructions] = useState(ai.instructions);
  const [apiKey, setApiKey] = useState("");
  const [clearApiKey, setClearApiKey] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [testFeedback, setTestFeedback] = useState<string | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    setEnabled(ai.enabled);
    setProvider(ai.provider);
    setBaseUrl(ai.base_url);
    setModel(ai.model);
    setInstructions(ai.instructions);
    setApiKey("");
    setClearApiKey(false);
  }, [ai]);

  const mutation = useSettingsMutation(
    (body: {
      enabled: boolean;
      provider: string;
      base_url: string;
      model: string;
      instructions: string;
      api_key?: string;
      clear_api_key?: boolean;
    }) => api.updateSettingsAI(body),
    [queryKeys.overview, queryKeys.draftingOverview],
  );

  const activeProvider = ai.providers.find((item) => item.id === provider);

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">AI helper</h2>
        <p className="text-sm text-muted-foreground">
          Connect an AI agent for drafting and review in Litigation Drafting.
          Requests go from this server to the endpoint you choose.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Sparkles className="size-4 text-primary" aria-hidden="true" />
            Agent connection
          </CardTitle>
          <CardDescription>
            The helper is optional and off until you connect and enable it.
            Prompts include the draft, linked case or matter and linked client
            documents so replies stay grounded in the file.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          <CheckboxField
            id="ai-enabled"
            label="Enable the AI drafting helper"
            description="Shows the AI helper panel in Litigation Drafting. Nothing is sent until you ask the helper a question."
            checked={enabled}
            onChange={(checked) => {
              setEnabled(checked);
              setFeedback(null);
            }}
          />

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="ai-provider">Provider</Label>
              <Select
                value={provider}
                onValueChange={(value) => {
                  const previous = ai.providers.find(
                    (item) => item.id === provider,
                  );
                  const next = ai.providers.find((item) => item.id === value);
                  setProvider(value);
                  setFeedback(null);
                  setTestFeedback(null);
                  setTestError(null);
                  const current = baseUrl.trim().replace(/\/+$/, "");
                  const previousDefault = (previous?.default_base_url ?? "")
                    .trim()
                    .replace(/\/+$/, "");
                  if (!current || current === previousDefault) {
                    if (next?.default_base_url) {
                      setBaseUrl(next.default_base_url);
                    }
                  }
                }}
              >
                <SelectTrigger id="ai-provider" aria-label="Provider">
                  <SelectValue placeholder="Choose provider" />
                </SelectTrigger>
                <SelectContent>
                  {ai.providers.map((item) => (
                    <SelectItem key={item.id} value={item.id}>
                      {item.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {activeProvider ? (
                <p className="text-xs text-muted-foreground">
                  {activeProvider.description}
                </p>
              ) : null}
            </div>

            <div className="space-y-2">
              <Label htmlFor="ai-model">Model</Label>
              <Input
                id="ai-model"
                value={model}
                onChange={(event) => {
                  setModel(event.target.value);
                  setFeedback(null);
                }}
                placeholder="Enter the model name"
                autoComplete="off"
                spellCheck={false}
              />
              <p className="text-xs text-muted-foreground">
                Use the exact model identifier your endpoint expects.
              </p>
            </div>
          </div>

          <div className="space-y-2">
            <Label htmlFor="ai-base-url">API base URL</Label>
            <Input
              id="ai-base-url"
              value={baseUrl}
              onChange={(event) => {
                setBaseUrl(event.target.value);
                setFeedback(null);
              }}
              placeholder={activeProvider?.default_base_url ?? "https://api.example.com/v1"}
              autoComplete="off"
              spellCheck={false}
            />
            <p className="text-xs text-muted-foreground">
              For a local model server, enter its local address such as
              http://127.0.0.1:11434/v1. Credentials belong in the API key
              field, not in this URL.
            </p>
          </div>

          <div className="space-y-2">
            <Label htmlFor="ai-api-key">API key</Label>
            <Input
              id="ai-api-key"
              type="password"
              value={apiKey}
              onChange={(event) => {
                setApiKey(event.target.value);
                setFeedback(null);
              }}
              placeholder={
                ai.has_api_key
                  ? "A key is saved. Leave blank to keep it."
                  : "Optional for local servers"
              }
              autoComplete="new-password"
              spellCheck={false}
            />
            <p className="text-xs text-muted-foreground">
              {ai.has_api_key
                ? "The saved key is encrypted in the vault and is never sent back to this browser."
                : "The key is encrypted in the vault and is never sent back to this browser."}
            </p>
          </div>

          {ai.has_api_key ? (
            <CheckboxField
              id="ai-clear-key"
              label="Remove the saved API key"
              description="The stored key is cleared when you save these settings."
              checked={clearApiKey}
              onChange={(checked) => {
                setClearApiKey(checked);
                if (checked) setApiKey("");
                setFeedback(null);
              }}
            />
          ) : null}

          <div className="space-y-2">
            <Label htmlFor="ai-instructions">Standing instructions</Label>
            <Textarea
              id="ai-instructions"
              value={instructions}
              onChange={(event) => {
                setInstructions(event.target.value);
                setFeedback(null);
              }}
              placeholder="Optional. Firm style, preferred tone, formatting rules or points to check every time."
              rows={4}
              maxLength={4000}
            />
            <p className="text-xs text-muted-foreground">
              Sent with every drafting request. Do not include client secrets.
            </p>
          </div>

          <div className="rounded-lg border border-border/70 bg-muted/40 p-3 text-xs leading-relaxed text-muted-foreground">
            When you use the helper, the draft, linked case or matter details
            and linked client documents are sent to the configured endpoint.
            Check your firm&apos;s data policy before enabling a third-party
            provider. Replies can be wrong; review every suggestion before
            inserting it.
          </div>

          <Feedback
            error={mutation.isError ? mutation.error : undefined}
            success={feedback}
            errorTitle="Could not save AI helper settings"
          />

          {testError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not connect to the AI helper</AlertTitle>
              <AlertDescription>{testError}</AlertDescription>
            </Alert>
          ) : null}
          {testFeedback ? (
            <Alert variant="success">
              <AlertDescription>{testFeedback}</AlertDescription>
            </Alert>
          ) : null}

          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={mutation.isPending}
              onClick={() => {
                setFeedback(null);
                setTestFeedback(null);
                setTestError(null);
                mutation.mutate(
                  {
                    enabled,
                    provider,
                    base_url: baseUrl.trim(),
                    model: model.trim(),
                    instructions,
                    api_key: apiKey ? apiKey : undefined,
                    clear_api_key: clearApiKey,
                  },
                  {
                    onSuccess: () => {
                      setApiKey("");
                      setClearApiKey(false);
                      setFeedback("AI helper settings saved.");
                    },
                  },
                );
              }}
            >
              <Save aria-hidden="true" />
              {mutation.isPending ? "Saving..." : "Save AI settings"}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={testing || mutation.isPending}
              onClick={() => {
                setTestFeedback(null);
                setTestError(null);
                setTesting(true);
                api
                  .testAISettings()
                  .then((result) => {
                    setTestFeedback(result.message || "AI helper connected.");
                  })
                  .catch((error: unknown) => {
                    setTestError(
                      errorText(error, "Could not reach the AI provider."),
                    );
                  })
                  .finally(() => setTesting(false));
              }}
            >
              <PlugZap aria-hidden="true" />
              {testing ? "Testing..." : "Test connection"}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            Test connection uses the saved settings. Save changes before
            testing.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
