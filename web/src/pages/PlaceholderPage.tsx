import { Link } from "react-router-dom";
import { Construction } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

interface PlaceholderPageProps {
  title: string;
  available: boolean;
}

export function PlaceholderPage({ title, available }: PlaceholderPageProps) {
  return (
    <div className="mx-auto w-full max-w-2xl">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Construction className="size-5 text-primary" aria-hidden="true" />
            {title}
          </CardTitle>
          <CardDescription>
            {available
              ? "This area exists on the server but is not part of the Phase 0 web app yet."
              : "This area is not available in the web app yet. It will appear here when it is ready."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <p className="mb-4 text-sm text-muted-foreground">
            Nothing is broken — this page is a placeholder while the web
            frontend is built out in phases.
          </p>
          <Button asChild variant="outline">
            <Link to="/">Back to Dashboard</Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
