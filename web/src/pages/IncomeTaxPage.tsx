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
import { useClients, useIncomeTaxChallans, useReturnStatus } from "@/lib/hooks";
import { DownloadsWorkspace } from "@/components/workspace/DownloadsWorkspace";
import { DocumentsWorkspace } from "@/components/workspace/DocumentsWorkspace";
import { ReturnStatusCheck } from "@/components/workspace/ReturnStatusCheck";
import { TaxWorkspaceTabs } from "@/components/workspace/TaxWorkspaceTabs";
import { useWorkspaceTab } from "@/lib/workspace-tabs";
import type { ChallanRecord, ReturnStatusRow } from "@/types";

const ALL = "__all__";

type TabId = "overview" | "downloads" | "documents";
const TAB_IDS: TabId[] = ["overview", "downloads", "documents"];
const TABS: { id: TabId; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "downloads", label: "Downloads" },
  { id: "documents", label: "Documents" },
];
const INCOME_TAX_DOC_TYPES = [
  "26as",
  "request_ais",
  "ais_tis",
  "filed_returns",
  "filed_forms",
  "challans",
  "e_proceedings",
];

const QUICK_ACTIONS = [
  { to: "/income-tax?tab=downloads&docType=26as", label: "Download 26AS / Form 168" },
  { to: "/income-tax?tab=downloads&docType=filed_returns", label: "Download Filed Returns" },
  { to: "/income-tax?tab=downloads&docType=ais_tis", label: "Download AIS/TIS" },
  { to: "/income-tax?tab=downloads&docType=e_proceedings", label: "Download e-Proceedings" },
  { to: "/income-tax?tab=downloads&docType=challans", label: "Download Tax Challans" },
  { to: "/income-tax?tab=downloads&docType=filed_forms", label: "Download Filed IT Forms" },
  { to: "/income-tax?tab=documents", label: "Browse saved documents" },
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

function ReturnStatusTable({ rows }: { rows: ReturnStatusRow[] }) {
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full min-w-[900px] text-sm">
        <caption className="sr-only">
          Saved return status by client and year
        </caption>
        <thead className="bg-muted/50 text-left text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">Client</th>
            <th scope="col" className="px-3 py-2 font-medium">PAN</th>
            <th scope="col" className="px-3 py-2 font-medium">Year</th>
            <th scope="col" className="px-3 py-2 font-medium">Status</th>
            <th scope="col" className="px-3 py-2 font-medium">Filed on / Status date</th>
            <th scope="col" className="px-3 py-2 font-medium">Ack no</th>
            <th scope="col" className="px-3 py-2 font-medium">Section / Refund status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={`${row.client_id}-${row.pan}-${row.year}-${index}`}
              className="border-t"
            >
              <td className="px-3 py-2 font-medium">{row.name || row.pan || "-"}</td>
              <td className="whitespace-nowrap px-3 py-2 font-mono text-xs">
                {row.pan || "-"}
              </td>
              <td className="whitespace-nowrap px-3 py-2">{row.year || "-"}</td>
              <td className="whitespace-nowrap px-3 py-2">
                {row.status ? (
                  <Badge variant={statusVariant(row.status)}>{row.status}</Badge>
                ) : (
                  "-"
                )}
              </td>
              <td className="whitespace-nowrap px-3 py-2">
                <div className="space-y-1">
                  <span>{row.filing_date ? `Filed on ${row.filing_date}` : "-"}</span>
                  {row.status_date ? (
                    <span className="block text-xs text-muted-foreground">
                      Status date {row.status_date}
                    </span>
                  ) : null}
                </div>
              </td>
              <td className="whitespace-nowrap px-3 py-2 font-mono text-xs">
                {row.ack_no || "-"}
              </td>
              <td className="whitespace-nowrap px-3 py-2">
                <div className="space-y-1">
                  <span>{row.revised_section || row.section || "-"}</span>
                  {row.refund_status ? (
                    <span className="block text-xs text-muted-foreground">
                      {row.refund_status}
                    </span>
                  ) : null}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ChallanTable({ challans }: { challans: ChallanRecord[] }) {
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full min-w-[900px] text-sm">
        <caption className="sr-only">Saved Income Tax challans</caption>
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
              <td className="px-3 py-2">
                {challan.payment_type || "-"}
              </td>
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

export function IncomeTaxPage() {
  const { activeTab, selectTab, docType } = useWorkspaceTab(TAB_IDS, "overview");
  const [statusYear, setStatusYear] = useState("");
  const [challanClientId, setChallanClientId] = useState("");
  const [challanYear, setChallanYear] = useState("");

  const statusQuery = useReturnStatus(statusYear);
  const clientsQuery = useClients();
  const challansQuery = useIncomeTaxChallans(challanClientId, challanYear);

  const clients = clientsQuery.data?.clients ?? [];
  const rows = statusQuery.data?.rows ?? [];
  const challans = challansQuery.data?.challans ?? [];

  const statusYears = useMemo(() => {
    const years = new Set(statusQuery.data?.years ?? []);
    if (statusYear) years.add(statusYear);
    return [...years];
  }, [statusQuery.data?.years, statusYear]);

  const checkYearOptions = useMemo(() => {
    const options = statusQuery.data?.year_options ?? [];
    if (options.length > 0) return options;
    return (statusQuery.data?.years ?? []).map((year) => ({
      value: year,
      label: `AY ${year}`,
    }));
  }, [statusQuery.data?.year_options, statusQuery.data?.years]);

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
        <h1 className="text-2xl font-semibold tracking-tight">Income Tax</h1>
        <p className="text-sm text-muted-foreground">
          Track saved return status and challans, download Income Tax documents
          and browse saved files in one workspace.
        </p>
      </div>

      <TaxWorkspaceTabs
        tabs={TABS}
        active={activeTab}
        onChange={(id) => selectTab(id as TabId)}
        ariaLabel="Income Tax sections"
      />

      {activeTab === "downloads" ? (
        <DownloadsWorkspace
          allowedDocTypes={INCOME_TAX_DOC_TYPES}
          presetDocType={docType}
          taxType="income-tax"
        />
      ) : activeTab === "documents" ? (
        <DocumentsWorkspace downloadsHref="/income-tax?tab=downloads" />
      ) : (
        <>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Quick actions</CardTitle>
          <CardDescription>
            Open a download type in the Downloads tab, or browse files already
            saved on this server.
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
          <CardTitle className="text-base">Workspaces</CardTitle>
          <CardDescription>
            e-Proceedings opens a case workspace for notices, hearings and saved
            case documents. Computation of Income reads saved ITR JSON, 26AS /
            Form 168 and AIS files to build a computation you can download.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <Button asChild variant="outline">
            <Link to="/income-tax/proceedings">Open e-Proceedings</Link>
          </Button>
          <Button asChild variant="outline">
            <Link to="/income-tax/computation">Computation of Income</Link>
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Return status</CardTitle>
          <CardDescription>
            Run a live check for selected clients, or filter status saved by
            earlier downloads and checks.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <ReturnStatusCheck yearOptions={checkYearOptions} />

          <div className="max-w-xs space-y-2">
            <Label htmlFor="return-status-year">Year</Label>
            <Select
              value={statusYear || ALL}
              onValueChange={(value) => setStatusYear(value === ALL ? "" : value)}
            >
              <SelectTrigger
                id="return-status-year"
                aria-label="Filter return status by year"
              >
                <SelectValue placeholder="All years" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>All years</SelectItem>
                {statusYears.map((year) => (
                  <SelectItem key={year} value={year}>
                    {year}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {statusQuery.isPending ? (
            <div className="space-y-2" aria-label="Loading return status">
              <p className="text-sm text-muted-foreground">Loading return status…</p>
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : statusQuery.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load return status</AlertTitle>
              <AlertDescription className="space-y-2">
                <p>
                  {errorText(
                    statusQuery.error,
                    "Something went wrong. Please try again.",
                  )}
                </p>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void statusQuery.refetch()}
                >
                  Try again
                </Button>
              </AlertDescription>
            </Alert>
          ) : rows.length === 0 ? (
            <div className="rounded-md border border-dashed p-6 text-center">
              <p className="text-sm text-muted-foreground">
                No return status has been saved yet. Use Live portal check
                above or run a filed-returns download to populate it.
              </p>
            </div>
          ) : (
            <ReturnStatusTable rows={rows} />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Saved challans</CardTitle>
          <CardDescription>
            Challan files saved on this server. Pick a client or year to narrow
            the list, then download a copy to this device.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid max-w-2xl gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="income-tax-challan-client">Client</Label>
              <Select
                value={challanClientId || ALL}
                onValueChange={(value) =>
                  setChallanClientId(value === ALL ? "" : value)
                }
              >
                <SelectTrigger
                  id="income-tax-challan-client"
                  aria-label="Filter challans by client"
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
              <Label htmlFor="income-tax-challan-year">Year</Label>
              <Select
                value={challanYear || ALL}
                onValueChange={(value) =>
                  setChallanYear(value === ALL ? "" : value)
                }
              >
                <SelectTrigger
                  id="income-tax-challan-year"
                  aria-label="Filter challans by year"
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
            <div className="space-y-2" aria-label="Loading saved challans">
              <p className="text-sm text-muted-foreground">Loading challans…</p>
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : challansQuery.isError ? (
            <Alert variant="destructive">
              <AlertTitle>Could not load saved challans</AlertTitle>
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
                No saved Income Tax challans were found.
              </p>
            </div>
          ) : (
            <ChallanTable challans={challans} />
          )}
        </CardContent>
      </Card>
        </>
      )}
    </div>
  );
}
