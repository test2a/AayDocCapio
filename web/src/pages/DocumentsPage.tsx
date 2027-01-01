import { DocumentsWorkspace } from "@/components/workspace/DocumentsWorkspace";

/**
 * Standalone documents route kept for old bookmarks and default-page
 * preferences. The main navigation now opens documents inside each tax
 * workspace.
 */
export function DocumentsPage() {
  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Documents</h1>
        <p className="text-sm text-muted-foreground">
          Browse files saved on the server by client and year, then download them
          to this device. Documents are also available inside Income Tax, GST
          and TDS.
        </p>
      </div>
      <DocumentsWorkspace downloadsHref="/downloads" />
    </div>
  );
}
