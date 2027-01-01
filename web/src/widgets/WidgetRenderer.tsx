import { useMemo } from "react";
import { Skeleton } from "@/components/ui/skeleton";
import type { OverviewResponse, WidgetDefinition } from "@/types";
import { resolveWidgetComponent } from "@/widgets/registry";

interface WidgetRendererProps {
  widgets: WidgetDefinition[];
  overview?: OverviewResponse;
  isLoading?: boolean;
}

/**
 * Renders the widgets named by GET /api/registry, in registry order.
 * Unknown widget ids are skipped gracefully so a newer server cannot
 * break an older frontend build.
 */
export function WidgetRenderer({ widgets, overview, isLoading }: WidgetRendererProps) {
  const ordered = useMemo(
    () => [...widgets].sort((a, b) => a.order - b.order),
    [widgets],
  );

  if (isLoading) {
    return (
      <div
        className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3"
        aria-label="Loading widgets"
      >
        <Skeleton className="h-36" />
        <Skeleton className="h-36" />
        <Skeleton className="h-36" />
      </div>
    );
  }

  const rendered = ordered
    .map((widget) => ({ widget, Component: resolveWidgetComponent(widget) }))
    .filter((entry) => entry.Component !== null);

  if (rendered.length === 0) {
    return null;
  }

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
      {rendered.map(({ widget, Component }) => (
        <div key={widget.id} className="min-w-0">
          {Component ? <Component widget={widget} overview={overview} /> : null}
        </div>
      ))}
    </div>
  );
}
