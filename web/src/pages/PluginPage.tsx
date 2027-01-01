import { useQuery } from "@tanstack/react-query";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { request } from "@/lib/api";
import type { NavItem, PluginPageData } from "@/types";

interface PluginPageProps {
  item: NavItem;
}

/** Generic page for a plugin nav entry backed by its own data endpoint. */
export function PluginPage({ item }: PluginPageProps) {
  const endpoint = item.dataEndpoint ?? "";
  const query = useQuery({
    queryKey: ["plugin-page", item.id, endpoint],
    queryFn: () => request<PluginPageData>(endpoint),
    enabled: Boolean(endpoint),
    retry: false,
  });
  const data = query.data;

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{item.label}</h1>
        {item.plugin ? (
          <p className="text-sm text-muted-foreground">
            Added by the {item.plugin} plugin.
          </p>
        ) : null}
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">
            {data?.title || item.label}
          </CardTitle>
          {data?.hint ? <CardDescription>{data.hint}</CardDescription> : null}
        </CardHeader>
        <CardContent className="space-y-4 text-sm leading-relaxed">
          {query.isPending ? (
            <div className="space-y-2" aria-label="Loading plugin page">
              <Skeleton className="h-6 w-full" />
              <Skeleton className="h-6 w-2/3" />
            </div>
          ) : query.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load this page</AlertTitle>
              <AlertDescription>
                The plugin page data could not be loaded. Please try again.
              </AlertDescription>
            </Alert>
          ) : (
            <>
              {data?.markdown ? (
                <p className="whitespace-pre-line">{data.markdown}</p>
              ) : null}
              {typeof data?.value === "string" || typeof data?.value === "number" ? (
                <p className="text-3xl font-semibold tracking-tight">
                  {String(data.value)}
                </p>
              ) : null}
              {Array.isArray(data?.items) && data.items.length > 0 ? (
                <ul className="list-disc space-y-1 pl-5">
                  {data.items.map((entry) => (
                    <li key={entry}>{entry}</li>
                  ))}
                </ul>
              ) : null}
              {!data?.markdown &&
              !data?.items?.length &&
              data?.value === undefined ? (
                <p className="text-muted-foreground">
                  This plugin did not return any content.
                </p>
              ) : null}
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
