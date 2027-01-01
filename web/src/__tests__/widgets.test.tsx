import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { WidgetRenderer } from "@/widgets/WidgetRenderer";
import { resolveWidgetComponent } from "@/widgets/registry";
import type { OverviewResponse, WidgetDefinition } from "@/types";

const overview: OverviewResponse = {
  client_count: 7,
  active_jobs: 2,
  queued_jobs: 3,
  recent_jobs: [],
  app_version: "1.2.3",
  auth_mode: "open",
  lan_urls: [],
  local_urls: ["http://127.0.0.1:8765/"],
};

function widget(overrides: Partial<WidgetDefinition>): WidgetDefinition {
  return {
    id: "client-count",
    title: "Clients",
    description: "Number of clients",
    kind: "stat",
    defaultSize: { w: 3, h: 2 },
    minSize: { w: 2, h: 1 },
    order: 1,
    ...overrides,
  };
}

describe("widget registry", () => {
  it("resolves built-in widget ids", () => {
    expect(resolveWidgetComponent(widget({ id: "client-count" }))).not.toBeNull();
    expect(resolveWidgetComponent(widget({ id: "queue-status" }))).not.toBeNull();
    expect(resolveWidgetComponent(widget({ id: "server-status" }))).not.toBeNull();
    expect(resolveWidgetComponent(widget({ id: "sample-notice" }))).not.toBeNull();
  });

  it("does not resolve unknown widget ids", () => {
    expect(
      resolveWidgetComponent(widget({ id: "some-future-plugin-widget", kind: "stat" })),
    ).toBeNull();
  });

  it("skips unknown widgets and renders known ones", () => {
    render(
      <WidgetRenderer
        overview={overview}
        widgets={[
          widget({ id: "future-widget", title: "Future Widget", kind: "stat", order: 1 }),
          widget({ id: "client-count", title: "Clients (sample)", order: 2 }),
        ]}
      />,
    );

    expect(screen.queryByText("Future Widget")).not.toBeInTheDocument();
    expect(screen.getByText("Clients (sample)")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
  });

  it("renders nothing when every widget is unknown", () => {
    const { container } = render(
      <WidgetRenderer
        overview={overview}
        widgets={[widget({ id: "unknown-1", title: "Nope One" })]}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
