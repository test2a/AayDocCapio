import { useSearchParams } from "react-router-dom";
import { DownloadsWorkspace } from "@/components/workspace/DownloadsWorkspace";

/**
 * Standalone downloads route kept for old bookmarks and default-page
 * preferences. The main navigation now opens downloads inside each tax
 * workspace; this page still shows every document type.
 */
export function DownloadsPage() {
  const [searchParams] = useSearchParams();
  const presetDocType = searchParams.get("docType") ?? "";

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Downloads</h1>
        <p className="text-sm text-muted-foreground">
          Pick clients, years and document types, then start a download job on
          this server. Downloads for each tax type are also available inside
          Income Tax, GST and TDS.
        </p>
      </div>
      <DownloadsWorkspace presetDocType={presetDocType} />
    </div>
  );
}
