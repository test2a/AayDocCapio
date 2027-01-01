import { Button } from "@/components/ui/button";

export interface WorkspaceTabOption {
  id: string;
  label: string;
}

export function TaxWorkspaceTabs({
  tabs,
  active,
  onChange,
  ariaLabel,
}: {
  tabs: WorkspaceTabOption[];
  active: string;
  onChange: (id: string) => void;
  ariaLabel: string;
}) {
  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className="flex flex-wrap gap-2 border-b pb-4"
    >
      {tabs.map((tab) => (
        <Button
          key={tab.id}
          type="button"
          size="sm"
          variant={active === tab.id ? "default" : "outline"}
          aria-pressed={active === tab.id}
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
        </Button>
      ))}
    </div>
  );
}
