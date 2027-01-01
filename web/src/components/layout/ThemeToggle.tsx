import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import type { ThemePreference } from "@/types";

const options: Array<{
  value: ThemePreference;
  label: string;
  Icon: typeof Sun;
}> = [
  { value: "light", label: "Light", Icon: Sun },
  { value: "dark", label: "Dark", Icon: Moon },
  { value: "system", label: "System", Icon: Monitor },
];

/**
 * Theme selector for the top bar. Changing the theme applies it
 * immediately and persists it via PUT /api/preferences.
 */
export function ThemeToggle({ persist = true }: { persist?: boolean }) {
  const { theme, setThemePersisted, setThemeLocal } = useTheme();

  return (
    <div
      role="group"
      aria-label="Theme"
      className="inline-flex items-center gap-0.5 rounded-md border bg-background p-0.5 shadow-sm"
    >
      {options.map(({ value, label, Icon }) => {
        const selected = theme === value;
        return (
          <button
            key={value}
            type="button"
            aria-label={`${label} theme`}
            aria-pressed={selected}
            title={`${label} theme`}
            onClick={() => {
              if (selected) return;
              if (persist) {
                void setThemePersisted(value).catch(() => undefined);
              } else {
                setThemeLocal(value);
              }
            }}
            className={cn(
              "inline-flex size-8 items-center justify-center rounded-md text-muted-foreground transition-[color,background-color,transform] duration-150 hover:text-foreground active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              selected && "bg-primary text-primary-foreground shadow-sm hover:text-primary-foreground",
            )}
          >
            <Icon className="size-4" aria-hidden="true" />
          </button>
        );
      })}
    </div>
  );
}
