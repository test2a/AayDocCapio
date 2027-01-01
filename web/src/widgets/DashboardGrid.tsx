import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Minus, Plus, RotateCcw, Trash2, X } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";
import { queryKeys, usePreferences } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import type { OverviewResponse, WidgetDefinition } from "@/types";
import { isKnownWidget, resolveWidgetComponent } from "@/widgets/registry";

interface GridItem {
  id: string;
  w: number;
  h: number;
  order: number;
  hidden: boolean;
}

interface DashboardGridProps {
  widgets: WidgetDefinition[];
  overview?: OverviewResponse;
  isLoading?: boolean;
}

function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.max(min, Math.min(max, Math.round(value)));
}

function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

function widthClass(w: number): string {
  if (w <= 1) return "md:col-span-2";
  if (w === 2) return "md:col-span-3";
  return "md:col-span-6";
}

function buildItems(
  widgets: WidgetDefinition[],
  saved: GridItem[] | undefined,
): GridItem[] {
  const savedById = new Map((saved ?? []).map((item) => [item.id, item]));
  return widgets
    .filter(isKnownWidget)
    .map((widget, index) => {
      const previous = savedById.get(widget.id);
      return {
        id: widget.id,
        w: clamp(previous?.w ?? widget.defaultSize.w, 1, 3),
        h: clamp(previous?.h ?? widget.defaultSize.h, 1, 4),
        order: previous?.order ?? index,
        hidden: previous?.hidden ?? false,
      };
    })
    .sort((a, b) => a.order - b.order);
}

export function DashboardGrid({ widgets, overview, isLoading }: DashboardGridProps) {
  const queryClient = useQueryClient();
  const preferencesQuery = usePreferences();
  const [items, setItems] = useState<GridItem[]>([]);
  const [editing, setEditing] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [dragId, setDragId] = useState<string | null>(null);

  const savedWidgets = preferencesQuery.data?.dashboard?.widgets;

  useEffect(() => {
    setItems(buildItems(widgets, savedWidgets));
  }, [widgets, savedWidgets]);

  const widgetById = useMemo(
    () => new Map(widgets.map((widget) => [widget.id, widget])),
    [widgets],
  );

  const saveMutation = useMutation({
    mutationFn: (next: GridItem[]) =>
      api.updatePreferences({
        dashboard: {
          widgets: next.map((item) => ({ ...item })),
        },
      }),
    onSuccess: () => {
      setFeedback("Dashboard layout saved.");
      void queryClient.invalidateQueries({ queryKey: queryKeys.preferences });
    },
    onError: (error) => {
      setFeedback(errorText(error));
    },
  });

  function persist(next: GridItem[]) {
    const ordered = [...next]
      .sort((a, b) => a.order - b.order)
      .map((item, index) => ({ ...item, order: index }));
    setItems(ordered);
    saveMutation.mutate(ordered);
  }

  function updateItem(id: string, patch: Partial<GridItem>) {
    const changed = items.map((item) =>
      item.id === id ? { ...item, ...patch } : item,
    );
    if (patch.hidden !== undefined) {
      const ordered = [...changed].sort((a, b) => a.order - b.order);
      persist(ordered.map((item, order) => ({ ...item, order })));
      return;
    }
    persist(changed);
  }

  function persistVisibleOrder(visibleList: GridItem[]) {
    const hiddenList = [...items]
      .filter((item) => item.hidden)
      .sort((a, b) => a.order - b.order);
    persist(
      [...visibleList, ...hiddenList].map((item, order) => ({ ...item, order })),
    );
  }

  function moveItem(id: string, delta: number) {
    const visibleList = items
      .filter((item) => !item.hidden)
      .sort((a, b) => a.order - b.order);
    const index = visibleList.findIndex((item) => item.id === id);
    const targetIndex = index + delta;
    if (index < 0 || targetIndex < 0 || targetIndex >= visibleList.length) {
      return;
    }
    const next = [...visibleList];
    const [moved] = next.splice(index, 1);
    next.splice(targetIndex, 0, moved);
    persistVisibleOrder(next);
  }

  function reorderItem(draggedId: string, targetId: string) {
    if (draggedId === targetId) return;
    const visibleList = items
      .filter((item) => !item.hidden)
      .sort((a, b) => a.order - b.order);
    const from = visibleList.findIndex((item) => item.id === draggedId);
    const to = visibleList.findIndex((item) => item.id === targetId);
    if (from < 0 || to < 0) return;
    const next = [...visibleList];
    const [moved] = next.splice(from, 1);
    next.splice(to, 0, moved);
    persistVisibleOrder(next);
  }

  function resetLayout() {
    const supported = widgets.filter(isKnownWidget).sort((a, b) => a.order - b.order);
    const next = supported.map((widget, index) => ({
      id: widget.id,
      w: clamp(widget.defaultSize.w, 1, 3),
      h: clamp(widget.defaultSize.h, 1, 4),
      order: index,
      hidden: false,
    }));
    persist(next);
  }

  if (isLoading) {
    return (
      <div
        className="grid grid-cols-1 gap-4 md:grid-cols-6"
        aria-label="Loading widgets"
      >
        <Skeleton className="h-36 md:col-span-3" />
        <Skeleton className="h-36 md:col-span-3" />
        <Skeleton className="h-36 md:col-span-6" />
      </div>
    );
  }

  const ordered = [...items].sort((a, b) => a.order - b.order);
  const visible = ordered.filter((item) => !item.hidden && widgetById.has(item.id));
  const hidden = ordered.filter((item) => item.hidden && widgetById.has(item.id));
  const visibleIds = new Set(visible.map((item) => item.id));

  if (ordered.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No dashboard widgets are available on this server.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant={editing ? "default" : "outline"}
          size="sm"
          onClick={() => {
            setEditing((value) => !value);
            setFeedback("");
          }}
          aria-pressed={editing}
        >
          {editing ? "Done editing" : "Edit dashboard"}
        </Button>
        {editing ? (
          <Button type="button" variant="outline" size="sm" onClick={resetLayout}>
            <RotateCcw aria-hidden="true" />
            Reset layout
          </Button>
        ) : null}
        {saveMutation.isPending ? (
          <span className="text-xs text-muted-foreground" role="status">
            Saving layout...
          </span>
        ) : feedback ? (
          <span className="text-xs text-muted-foreground" role="status">
            {feedback}
          </span>
        ) : null}
      </div>

      {editing ? (
        <p className="text-xs text-muted-foreground">
          Drag a card or use the arrow buttons to move it. Change its width and
          height with the resize buttons, or remove it. Changes are saved for
          your profile.
        </p>
      ) : null}

      {editing && hidden.length > 0 ? (
        <div className="rounded-md border bg-muted/30 p-3">
          <h3 className="mb-2 text-sm font-medium">Add a widget</h3>
          <ul className="flex flex-wrap gap-2">
            {hidden.map((item) => {
              const widget = widgetById.get(item.id);
              if (!widget) return null;
              return (
                <li key={item.id}>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => updateItem(item.id, { hidden: false })}
                    aria-label={`Add ${widget.title}`}
                  >
                    <Plus aria-hidden="true" />
                    {widget.title}
                  </Button>
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}

      {editing && hidden.length === 0 ? (
        <p className="text-xs text-muted-foreground">All widgets are shown.</p>
      ) : null}

      {visible.length === 0 ? (
        <Alert>
          <AlertTitle>No widgets shown</AlertTitle>
          <AlertDescription>
            All dashboard widgets are hidden. Turn on Edit dashboard and add a
            widget to show it again.
          </AlertDescription>
        </Alert>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-6">
          {visible.map((item, index) => {
            const widget = widgetById.get(item.id);
            if (!widget) return null;
            const Component = resolveWidgetComponent(widget);
            if (!Component) return null;
            const isFirstVisible = index === 0;
            const isLastVisible = index === visible.length - 1;
            return (
              <div
                key={item.id}
                data-testid={`widget-${item.id}`}
                draggable={editing}
                onDragStart={(event) => {
                  if (!editing) return;
                  setDragId(item.id);
                  event.dataTransfer.effectAllowed = "move";
                  event.dataTransfer.setData("text/plain", item.id);
                }}
                onDragOver={(event) => {
                  if (editing) event.preventDefault();
                }}
                onDrop={(event) => {
                  if (!editing) return;
                  event.preventDefault();
                  const source =
                    dragId || event.dataTransfer.getData("text/plain") || "";
                  if (source) reorderItem(source, item.id);
                  setDragId(null);
                }}
                onDragEnd={() => setDragId(null)}
                className={cn(
                  "min-w-0 rounded-lg",
                  widthClass(item.w),
                  editing &&
                    "border border-dashed border-border bg-muted/20 p-1",
                  dragId === item.id && "opacity-60",
                )}
                style={{ minHeight: `${Math.max(5, item.h * 5)}rem` }}
              >
                {editing ? (
                  <div className="flex flex-wrap items-center gap-1 pb-1">
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="size-8"
                      disabled={isFirstVisible}
                      onClick={() => moveItem(item.id, -1)}
                      aria-label={`Move ${widget.title} up`}
                      title="Move up"
                    >
                      <ArrowUp aria-hidden="true" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="size-8"
                      disabled={isLastVisible}
                      onClick={() => moveItem(item.id, 1)}
                      aria-label={`Move ${widget.title} down`}
                      title="Move down"
                    >
                      <ArrowDown aria-hidden="true" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="size-8"
                      disabled={item.w <= 1}
                      onClick={() => updateItem(item.id, { w: item.w - 1 })}
                      aria-label={`Make ${widget.title} narrower`}
                      title="Make narrower"
                    >
                      <Minus aria-hidden="true" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="size-8"
                      disabled={item.w >= 3}
                      onClick={() => updateItem(item.id, { w: item.w + 1 })}
                      aria-label={`Make ${widget.title} wider`}
                      title="Make wider"
                    >
                      <Plus aria-hidden="true" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-8"
                      disabled={item.h <= 1}
                      onClick={() => updateItem(item.id, { h: item.h - 1 })}
                      aria-label={`Make ${widget.title} shorter`}
                    >
                      Shorter
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-8"
                      disabled={item.h >= 4}
                      onClick={() => updateItem(item.id, { h: item.h + 1 })}
                      aria-label={`Make ${widget.title} taller`}
                    >
                      Taller
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="ml-auto h-8 text-destructive"
                      onClick={() => updateItem(item.id, { hidden: true })}
                      aria-label={`Remove ${widget.title}`}
                    >
                      <Trash2 aria-hidden="true" />
                      Remove
                    </Button>
                  </div>
                ) : null}
                <Component widget={widget} overview={overview} />
              </div>
            );
          })}
        </div>
      )}

      {editing && visibleIds.size === 0 && hidden.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          All widgets are hidden or unavailable.
        </p>
      ) : null}
      {editing ? (
        <p className="flex items-center gap-1 text-xs text-muted-foreground">
          <X className="size-3" aria-hidden="true" />
          Remove only hides a widget from your dashboard; it can be added back
          at any time.
        </p>
      ) : null}
    </div>
  );
}
