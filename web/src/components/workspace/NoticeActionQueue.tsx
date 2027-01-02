import { useState } from "react";
import { ArrowRight, ListChecks } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { TriageActionItem } from "@/lib/notice-triage";

const DEFAULT_VISIBLE = 5;

export function NoticeActionQueue({
  items,
  emptyText,
  description = "Unreplied notices ordered by deadline. Open a case to review the notice and its documents.",
  onOpenCase,
}: {
  items: TriageActionItem[];
  emptyText: string;
  description?: string;
  onOpenCase: (caseId: string) => void;
}) {
  const [showAll, setShowAll] = useState(false);
  const visible = showAll ? items : items.slice(0, DEFAULT_VISIBLE);

  return (
    <section aria-label="Action queue">
      <Card>
        <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2 text-base">
              <ListChecks className="size-4 text-primary" aria-hidden="true" />
              Action queue
            </CardTitle>
            <CardDescription>{description}</CardDescription>
          </div>
          <Badge variant={items.length > 0 ? "warning" : "success"}>
            {items.length} {items.length === 1 ? "notice" : "notices"} to action
          </Badge>
        </div>
      </CardHeader>
        <CardContent>
          {items.length === 0 ? (
            <p className="text-sm text-muted-foreground">{emptyText}</p>
          ) : (
            <div className="space-y-3">
              <ul className="divide-y rounded-md border">
                {visible.map((item) => (
                  <li
                    key={item.id}
                    className="flex flex-wrap items-start justify-between gap-3 p-3 first:rounded-t-md last:rounded-b-md"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant={item.tone}>{item.dueLabel}</Badge>
                        <span className="text-sm font-medium">{item.title}</span>
                      </div>
                      <p className="text-xs text-muted-foreground">
                        {item.client}
                        {item.meta ? ` · ${item.meta}` : ""}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        Deadline: {item.deadline}
                      </p>
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      aria-label={`Open case for ${item.client} - ${item.title}`}
                      onClick={() => onOpenCase(item.caseId)}
                    >
                      Open case
                      <ArrowRight aria-hidden="true" />
                    </Button>
                  </li>
                ))}
              </ul>
              {items.length > DEFAULT_VISIBLE ? (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs text-muted-foreground">
                    {showAll
                      ? `Showing all ${items.length} notices.`
                      : `Showing ${visible.length} of ${items.length} notices.`}
                  </p>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    aria-expanded={showAll}
                    onClick={() => setShowAll((current) => !current)}
                  >
                    {showAll ? "Show fewer" : `Show all ${items.length}`}
                  </Button>
                </div>
              ) : null}
            </div>
          )}
        </CardContent>
      </Card>
    </section>
  );
}
