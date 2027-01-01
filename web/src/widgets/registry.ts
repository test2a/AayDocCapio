import type { ComponentType } from "react";
import type { WidgetDefinition } from "@/types";
import {
  ClientCountWidget,
  QueueStatusWidget,
  RecentJobsWidget,
  SampleNoticeWidget,
  ServerStatusWidget,
  StatWidget,
  MarkdownWidget,
  PluginDataWidget,
  type WidgetProps,
} from "@/widgets/builtins";

/**
 * Widget render layer.
 *
 * `widgetKindComponents` maps a registry `kind` to a generic renderer.
 * `builtinWidgetComponents` maps the built-in widget ids served by
 * GET /api/registry to a concrete component. Phase 4 plugins register a
 * new id (and, when needed, a new kind renderer) here instead of editing
 * the dashboard: `resolveWidgetComponent` is the only lookup the
 * renderer uses, and unknown ids resolve to `null` so they are skipped.
 */
export const widgetKindComponents: Record<string, ComponentType<WidgetProps>> = {
  stat: StatWidget,
  markdown: MarkdownWidget,
};

export const builtinWidgetComponents: Record<string, ComponentType<WidgetProps>> = {
  "client-count": ClientCountWidget,
  "queue-status": QueueStatusWidget,
  "recent-jobs": RecentJobsWidget,
  "recent-activity": RecentJobsWidget,
  "server-status": ServerStatusWidget,
  "sample-notice": SampleNoticeWidget,
};

export function resolveWidgetComponent(
  widget: WidgetDefinition,
): ComponentType<WidgetProps> | null {
  const builtin = builtinWidgetComponents[widget.id];
  if (builtin) return builtin;
  if (widget.dataEndpoint) return PluginDataWidget;
  return null;
}

export function isKnownWidget(widget: WidgetDefinition): boolean {
  return resolveWidgetComponent(widget) !== null;
}
