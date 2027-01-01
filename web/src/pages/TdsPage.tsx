import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Download } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";
import { useClients, useTdsChallans } from "@/lib/hooks";
import { DownloadsWorkspace } from "@/components/workspace/DownloadsWorkspace";
import { DocumentsWorkspace } from "@/components/workspace/DocumentsWorkspace";
import { TaxWorkspaceTabs } from "@/components/workspace/TaxWorkspaceTabs";
import { useWorkspaceTab } from "@/lib/workspace-tabs";
import type { ChallanRecord } from "@/types";

const ALL = "__all__";

type TabId = "overview" | "downloads" | "documents";
const TAB_IDS: TabId[] = ["overview", "downloads", "documents"];
const TABS: { id: TabId; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "downloads", label: "Downloads" },
  { id: "documents", label: "Documents" },
];
const TDS_DOC_TYPES = ["tds_challans"];

const QUICK_ACTIONS = [
  { to: "/tds?tab=downloads&docType=tds_challans", label: "Download TDS/TCS Challans" },
  { to: "/tds?tab=documents", label: "Browse saved documents" },
];

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return fallback;
}

function formatModified(value: string): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function statusVariant(
  status: string,
): "success" | "warning" | "destructive" | "secondary" {
  const value = status.toLowerCase();
  if (/(filed|processed|success|paid|completed|submitted)/.test(value)) {
    return "success";
  }
  if (/(pending|due|not filed|in process|default|late)/.test(value)) {
    return "warning";
  }
  if (/(fail|error|reject|invalid)/.test(value)) return "destructive";
  return "secondary";
}

function challanClient(challan: ChallanRecord): string {
  return challan.client_name || challan.client_label || "-";
}

function TdsChallanTable({ challans }: { challans: ChallanRecord[] }) {
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full min-w-[900px] text-sm">
        <caption className="sr-only">Saved TDS/TCS challans</caption>
        <thead className="bg-muted/50 text-left text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">File</th>
            <th scope="col" className="px-3 py-2 font-medium">Client</th>
            <th scope="col" className="px-3 py-2 font-medium">Year</th>
            <th scope="col" className="px-3 py-2 font-medium">Status</th>
            <th scope="col" className="px-3 py-2 font-medium">Payment type</th>
            <th scope="col" className="px-3 py-2 font-medium">Size</th>
            <th scope="col" className="px-3 py-2 font-medium">Modified</th>
            <th scope="col" className="px-3 py-2 font-medium">Action</th>
          </tr>
        </thead>
        <tbody>
          {challans.map((challan) => (
            <tr key={challan.id} className="border-t">
              <td className="px-3 py-2">
                <span className="break-all font-mono text-xs">
                  {challan.filename}
                </span>
              </td>
              <td className="px-3 py-2">{challanClient(challan)}</td>
              <td className="whitespace-nowrap px-3 py-2">{challan.year || "-"}</td>
              <td className="whitespace-nowrap px-3 py-2">
                {challan.status ? (
                  <Badge variant={statusVariant(challan.status)}>
                    {challan.status}
                  </Badge>
                ) : (
                  "-"
                )}
              </td>
              <td className="px-3 py-2">{challan.payment_type || "-"}</td>
              <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">
                {challan.size_label || "-"}
              </td>
              <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">
                {formatModified(challan.modified)}
              </td>
              <td className="whitespace-nowrap px-3 py-2">
                <Button asChild variant="outline" size="sm">
                  <a
                    href={challan.download_url}
                    download
                    aria-label={`Download ${challan.filename}`}
                  >
                    <Download aria-hidden="true" />
                    Download
                  </a>
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function TdsPage() {
  const { activeTab, selectTab, docType } = useWorkspaceTab(TAB_IDS, "overview");
  const [challanClientId, setChallanClientId] = useState("");
  const [challanYear, setChallanYear] = useState("");

  const clientsQuery = useClients();
  const challansQuery = useTdsChallans(challanClientId, challanYear);

  const clients = clientsQuery.data?.clients ?? [];
  const challans = challansQuery.data?.challans ?? [];

  const challanYears = useMemo(() => {
    const years = new Set(
      challans.map((challan) => challan.year).filter((year) => year !== ""),
    );
    if (challanYear) years.add(challanYear);
    return [...years].sort((a, b) => b.localeCompare(a));
  }, [challans, challanYear]);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">TDS / TCS</h1>
        <p className="text-sm text-muted-foreground">
          Deductor (TAN) workspace for saved challans, downloads and documents.
        </p>
      </div>

      <TaxWorkspaceTabs
        tabs={TABS}
        active={activeTab}
        onChange={(id) => selectTab(id as TabId)}
        ariaLabel="TDS sections"
      />

      {activeTab === "downloads" ? (
        <DownloadsWorkspace
          allowedDocTypes={TDS_DOC_TYPES}
          presetDocType={docType}
          taxType="tds"
        />
      ) : activeTab === "documents" ? (
        <DocumentsWorkspace downloadsHref="/tds?tab=downloads" />
      ) : (
        <>
      <Alert>
        <AlertTitle>Creating new challans</AlertTitle>
        <AlertDescription>
          Generating new TDS/TCS challans is still desktop-only for now; use the
          desktop app under TDS to create a new challan.
        </AlertDescription>
      </Alert>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Quick actions</CardTitle>
          <CardDescription>
            Open TDS/TCS downloads or browse files already saved on this server.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {QUICK_ACTIONS.map((action) => (
            <Button key={action.to} asChild variant="outline">
              <Link to={action.to}>{action.label}</Link>
            </Button>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Saved TDS/TCS challans</CardTitle>
          <CardDescription>
            Challan files saved on this server. Pick a client or year to narrow
            the list, then download a copy to this device.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid max-w-2xl gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="tds-challan-client">Client</Label>
              <Select
                value={challanClientId || ALL}
                onValueChange={(value) =>
                  setChallanClientId(value === ALL ? "" : value)
                }
              >
                <SelectTrigger
                  id="tds-challan-client"
                  aria-label="Filter TDS challans by client"
                >
                  <SelectValue placeholder="All clients" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>All clients</SelectItem>
                  {clients.map((client) => (
                    <SelectItem key={client.id} value={client.id}>
                      {client.name}
                      {client.pan ? ` (${client.pan})` : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="tds-challan-year">Year</Label>
              <Select
                value={challanYear || ALL}
                onValueChange={(value) =>
                  setChallanYear(value === ALL ? "" : value)
                }
              >
                <SelectTrigger
                  id="tds-challan-year"
                  aria-label="Filter TDS challans by year"
                >
                  <SelectValue placeholder="All years" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>All years</SelectItem>
                  {challanYears.map((year) => (
                    <SelectItem key={year} value={year}>
                      {year}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          {challansQuery.isPending ? (
            <div className="space-y-2" aria-label="Loading TDS challans">
              <p className="text-sm text-muted-foreground">Loading challans…</p>
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : challansQuery.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load saved TDS/TCS challans</AlertTitle>
              <AlertDescription className="space-y-2">
                <p>
                  {errorText(
                    challansQuery.error,
                    "Something went wrong. Please try again.",
                  )}
                </p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void challansQuery.refetch()}
                >
                  Try again
                </Button>
              </AlertDescription>
            </Alert>
          ) : challans.length === 0 ? (
            <div className="rounded-md border border-dashed p-6 text-center">
              <p className="text-sm text-muted-foreground">
                No saved TDS/TCS challans were found.
              </p>
            </div>
          ) : (
            <TdsChallanTable challans={challans} />
          )}
        </CardContent>
      </Card>
        </>
      )}
    </div>
  );
}
