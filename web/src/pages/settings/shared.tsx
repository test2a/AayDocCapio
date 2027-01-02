import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";
import { queryKeys } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import type { SettingsResponse } from "@/types";

export function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

export function Feedback({
  error,
  success,
  errorTitle = "Could not save these settings",
  className,
}: {
  error?: unknown;
  success?: string | null;
  errorTitle?: string;
  className?: string;
}) {
  if (!error && !success) return null;
  if (error) {
    return (
      <Alert variant="destructive" className={className}>
        <AlertTitle>{errorTitle}</AlertTitle>
        <AlertDescription>{errorText(error, "Please try again.")}</AlertDescription>
      </Alert>
    );
  }
  return (
    <Alert variant="success" className={className}>
      <AlertDescription>{success}</AlertDescription>
    </Alert>
  );
}

export function CheckboxField({
  id,
  label,
  description,
  checked,
  onChange,
  disabled = false,
  className,
}: {
  id: string;
  label: string;
  description?: ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <label
      htmlFor={id}
      className={cn(
        "flex cursor-pointer items-start gap-3 rounded-lg border border-border/70 bg-background/60 p-3 transition-colors hover:border-primary/40 has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-60",
        className,
      )}
    >
      <input
        id={id}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
        className="mt-0.5 size-4 shrink-0 cursor-pointer accent-[hsl(var(--primary))] disabled:cursor-not-allowed"
      />
      <span className="min-w-0">
        <span className="block text-sm font-medium leading-5">{label}</span>
        {description ? (
          <span className="mt-1 block text-xs leading-relaxed text-muted-foreground">
            {description}
          </span>
        ) : null}
      </span>
    </label>
  );
}

export function useSettingsMutation<TVariables>(
  mutationFn: (variables: TVariables) => Promise<SettingsResponse>,
  invalidate: ReadonlyArray<readonly unknown[]> = [],
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.settings, data);
      for (const queryKey of invalidate) {
        void queryClient.invalidateQueries({ queryKey });
      }
    },
  });
}

export function NumberField({
  id,
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
  help,
  className,
}: {
  id: string;
  label: string;
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  step?: number;
  help?: string;
  className?: string;
}) {
  const [text, setText] = useState(String(value));

  useEffect(() => {
    setText((previous) => {
      if (previous.trim() !== "" && Number(previous) === value) return previous;
      return String(value);
    });
  }, [value]);

  return (
    <div className={cn("space-y-2", className)}>
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type="number"
        inputMode="decimal"
        value={text}
        min={min}
        max={max}
        step={step}
        onChange={(event) => {
          const next = event.target.value;
          setText(next);
          if (next.trim() === "") return;
          const parsed = Number(next);
          if (Number.isFinite(parsed)) onChange(parsed);
        }}
        onBlur={() => {
          if (text.trim() === "") setText(String(value));
        }}
      />
      {help ? <p className="text-xs text-muted-foreground">{help}</p> : null}
    </div>
  );
}

export function formatStamp(value: string): string {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function readFileText(file: File): Promise<string> {
  if (typeof file.text === "function") {
    return file.text();
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.readAsText(file);
  });
}

export function formatBytes(bytes: number): string {
  const value = Math.max(0, Number(bytes) || 0);
  if (value < 1024) {
    return `${Math.round(value)} B`;
  }
  const units = ["KB", "MB", "GB", "TB"];
  let amount = value;
  let unit = "B";
  for (const next of units) {
    amount /= 1024;
    unit = next;
    if (amount < 1024) break;
  }
  return `${amount.toFixed(amount >= 100 ? 0 : 1)} ${unit}`;
}

export function parseNumberInput(value: string, fallback: number): number {
  const parsed = Number.parseInt(value, 10);
  return Number.isFinite(parsed) ? parsed : fallback;
}
