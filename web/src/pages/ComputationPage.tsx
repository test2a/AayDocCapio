import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Download } from "lucide-react";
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
import { ApiError, computationDownloadUrl } from "@/lib/api";
import {
  useClients,
  useComputation,
  useComputationOptions,
} from "@/lib/hooks";
import type {
  ComputationReconciliationRow,
  ComputationRow,
  ComputationYearOption,
} from "@/types";

type TabId = "a" | "b" | "c";

const TABS: { id: TabId; label: string }[] = [
  { id: "a", label: "Part A - Income" },
  { id: "b", label: "Part B - Taxes" },
  { id: "c", label: "Part C - Reconciliation" },
];

const amountFormatter = new Intl.NumberFormat("en-IN", {
  maximumFractionDigits: 0,
});

function formatAmount(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return amountFormatter.format(value);
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function yearKey(option: ComputationYearOption): string {
  return `${option.year_type}:${option.value}`;
}

function stateVariant(
  state: string,
): "success" | "warning" | "destructive" | "secondary" {
  const value = state.trim().toLowerCase();
  if (!value) return "secondary";
  if (/(match|matched|agree|agreed|ok|equal)/.test(value)) return "success";
  if (/(missing|not found|no data|unavailable)/.test(value)) return "warning";
  if (/(mismatch|differ|difference|vary|varies)/.test(value)) return "destructive";
  return "secondary";
}

function ComputationRowsTable({
  rows,
  caption,
}: {
  rows: ComputationRow[];
  caption: string;
}) {
  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No rows were produced for this part.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full min-w-[44rem] text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="bg-muted/50 text-left text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">
              Section
            </th>
            <th scope="col" className="px-3 py-2 font-medium">
              Particulars
            </th>
            <th scope="col" className="px-3 py-2 text-right font-medium">
              Amount (Rs.)
            </th>
            <th scope="col" className="px-3 py-2 font-medium">
              Source
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={`${row.section}-${row.label}-${index}`}
              className="border-t"
            >
              <td className="whitespace-nowrap px-3 py-2 font-mono text-xs">
                {row.section || "-"}
              </td>
              <td className="px-3 py-2">{row.label || "-"}</td>
              <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                {formatAmount(row.amount)}
              </td>
              <td className="px-3 py-2 text-muted-foreground">
                {row.source || "-"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ReconciliationTable({
  rows,
}: {
  rows: ComputationReconciliationRow[];
}) {
  if (rows.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No reconciliation rows were produced.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full min-w-[60rem] text-sm">
        <caption className="sr-only">
          Part C reconciliation between the return and reported sources
        </caption>
        <thead className="bg-muted/50 text-left text-muted-foreground">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">
              Kind
            </th>
            <th scope="col" className="px-3 py-2 font-medium">
              Key
            </th>
            <th scope="col" className="px-3 py-2 font-medium">
              Particulars
            </th>
            <th scope="col" className="px-3 py-2 text-right font-medium">
              Return / claimed
            </th>
            <th scope="col" className="px-3 py-2 text-right font-medium">
              Source / reported
            </th>
            <th scope="col" className="px-3 py-2 text-right font-medium">
              Difference
            </th>
            <th scope="col" className="px-3 py-2 font-medium">
              State
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={`${row.kind}-${row.key}-${row.label}-${index}`}
              className="border-t"
            >
              <td className="whitespace-nowrap px-3 py-2">{row.kind || "-"}</td>
              <td className="break-all px-3 py-2 font-mono text-xs">
                {row.key || "-"}
              </td>
              <td className="px-3 py-2">{row.label || "-"}</td>
              <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                {formatAmount(row.itr_amount)}
              </td>
              <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                {formatAmount(row.source_amount)}
              </td>
              <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                {formatAmount(row.difference)}
              </td>
              <td className="whitespace-nowrap px-3 py-2">
                {row.state ? (
                  <Badge variant={stateVariant(row.state)}>{row.state}</Badge>
                ) : (
                  "-"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ComputationPage() {
  const clientsQuery = useClients();
  const optionsQuery = useComputationOptions();

  const clients = clientsQuery.data?.clients ?? [];
  const years = useMemo(
    () => optionsQuery.data?.years ?? [],
    [optionsQuery.data],
  );

  const [clientId, setClientId] = useState("");
  const [selectedYear, setSelectedYear] = useState("");
  const [activeTab, setActiveTab] = useState<TabId>("a");
  const [submitted, setSubmitted] = useState(false);
  const [target, setTarget] = useState<{
    clientId: string;
    yearType: string;
    value: string;
  } | null>(null);

  useEffect(() => {
    if (!clientId && clients.length > 0) {
      setClientId(clients[0].id);
    }
  }, [clients, clientId]);

  useEffect(() => {
    if (years.length === 0) {
      setSelectedYear("");
      return;
    }
    if (!selectedYear || !years.some((option) => yearKey(option) === selectedYear)) {
      setSelectedYear(yearKey(years[0]));
    }
  }, [years, selectedYear]);

  const selectedYearOption =
    years.find((option) => yearKey(option) === selectedYear) ?? null;

  const computationQuery = useComputation(submitted, {
    clientId: target?.clientId ?? "",
    yearType: target?.yearType ?? "",
    value: target?.value ?? "",
  });

  const data = submitted && target ? computationQuery.data : undefined;
  const available = Boolean(data && data.available);

  function resetResult() {
    setSubmitted(false);
    setTarget(null);
  }

  function handleGenerate() {
    if (!clientId || !selectedYearOption) return;
    setTarget({
      clientId,
      yearType: selectedYearOption.year_type,
      value: selectedYearOption.value,
    });
    setActiveTab("a");
    setSubmitted(true);
  }

  const canGenerate = Boolean(clientId && selectedYearOption);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Computation of Income
          </h1>
          <p className="text-sm text-muted-foreground">
            Build a computation from the client's saved ITR JSON, 26AS/168 and
            AIS files on the server.
          </p>
        </div>
        <Button asChild variant="outline">
          <Link to="/income-tax">
            <ArrowLeft aria-hidden="true" />
            Back to Income Tax
          </Link>
        </Button>
      </div>

      {clientsQuery.isPending ? (
        <div className="space-y-3" aria-label="Loading clients">
          <p className="text-sm text-muted-foreground">Loading clients...</p>
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : clientsQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load clients</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>
              {errorText(
                clientsQuery.error,
                "Something went wrong. Please try again.",
              )}
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void clientsQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : clients.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">No clients yet</CardTitle>
            <CardDescription>
              Add a client first, then come back here to build a computation of
              income.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button asChild>
              <Link to="/clients">Open Clients</Link>
            </Button>
          </CardContent>
        </Card>
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Choose a client and year
              </CardTitle>
              <CardDescription>
                The computation reads the saved ITR JSON, 26AS/168 and AIS
                files for the selected client and year on this server.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {optionsQuery.isError ? (
                <Alert variant="destructive">
                  <AlertTitle>Could not load years</AlertTitle>
                  <AlertDescription className="space-y-2">
                    <p>
                      {errorText(
                        optionsQuery.error,
                        "Something went wrong. Please try again.",
                      )}
                    </p>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void optionsQuery.refetch()}
                    >
                      Try again
                    </Button>
                  </AlertDescription>
                </Alert>
              ) : null}

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="computation-client">Client</Label>
                  <Select
                    value={clientId}
                    onValueChange={(value) => {
                      setClientId(value);
                      resetResult();
                    }}
                  >
                    <SelectTrigger id="computation-client" aria-label="Client">
                      <SelectValue placeholder="Choose a client" />
                    </SelectTrigger>
                    <SelectContent>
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
                  <Label htmlFor="computation-year">Year</Label>
                  <Select
                    value={selectedYear}
                    onValueChange={(value) => {
                      setSelectedYear(value);
                      resetResult();
                    }}
                    disabled={
                      optionsQuery.isPending ||
                      optionsQuery.isError ||
                      years.length === 0
                    }
                  >
                    <SelectTrigger id="computation-year" aria-label="Year">
                      <SelectValue
                        placeholder={
                          optionsQuery.isPending
                            ? "Loading years..."
                            : years.length === 0
                              ? "No years available"
                              : "Choose a year"
                        }
                      />
                    </SelectTrigger>
                    <SelectContent>
                      {years.map((option) => (
                        <SelectItem key={yearKey(option)} value={yearKey(option)}>
                          {option.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </div>

              {optionsQuery.isPending ? (
                <div className="space-y-2" aria-label="Loading years">
                  <p className="text-sm text-muted-foreground">
                    Loading years...
                  </p>
                  <Skeleton className="h-8 w-full max-w-xs" />
                </div>
              ) : !optionsQuery.isError && years.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No year is enabled in desktop Settings. Enable a year in the
                  desktop app, then try again.
                </p>
              ) : null}

              <div>
                <Button
                  type="button"
                  onClick={handleGenerate}
                  disabled={!canGenerate}
                >
                  Generate
                </Button>
              </div>
            </CardContent>
          </Card>

          {submitted ? (
            computationQuery.isPending ? (
              <div className="space-y-3" aria-label="Loading computation">
                <p className="text-sm text-muted-foreground">
                  Building the computation...
                </p>
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
              </div>
            ) : computationQuery.isError ? (
              <Alert variant="destructive">
                <AlertTitle>Could not generate the computation</AlertTitle>
                <AlertDescription className="space-y-2">
                  <p>
                    {errorText(
                      computationQuery.error,
                      "Something went wrong. Please try again.",
                    )}
                  </p>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void computationQuery.refetch()}
                  >
                    Try again
                  </Button>
                </AlertDescription>
              </Alert>
            ) : data ? (
              <>
                <Card>
                  <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="space-y-1">
                      <h2 className="text-base font-semibold leading-none tracking-tight">
                        Coverage
                      </h2>
                      <p className="text-sm text-muted-foreground">
                        {data.coverage.description}
                      </p>
                    </div>
                    {available && target ? (
                      <Button asChild>
                        <a
                          href={computationDownloadUrl(
                            target.clientId,
                            target.yearType,
                            target.value,
                          )}
                          download
                        >
                          <Download aria-hidden="true" />
                          Download Excel
                        </a>
                      </Button>
                    ) : null}
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {data.client_name || data.label ? (
                      <p className="text-sm text-muted-foreground">
                        {[data.client_name, data.label]
                          .filter(Boolean)
                          .join(" - ")}
                      </p>
                    ) : null}

                    {data.coverage.gaps.length > 0 ? (
                      <div className="space-y-1">
                        <p className="text-sm font-medium">Coverage gaps</p>
                        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                          {data.coverage.gaps.map((gap, index) => (
                            <li key={`${gap}-${index}`}>{gap}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    {data.gaps.length > 0 ? (
                      <div className="space-y-1">
                        <p className="text-sm font-medium">Notes</p>
                        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                          {data.gaps.map((gap, index) => (
                            <li key={`note-${gap}-${index}`}>{gap}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    {data.ais_item_count > 0 ? (
                      <p className="text-sm text-muted-foreground">
                        {data.ais_item_count} AIS information items are included
                        in the Excel export.
                      </p>
                    ) : null}

                    {data.available === false ? (
                      <Alert variant="warning">
                        <AlertTitle>Computation not available</AlertTitle>
                        <AlertDescription>
                          {data.message ||
                            "The computation could not be built for this client and year."}
                        </AlertDescription>
                      </Alert>
                    ) : null}
                  </CardContent>
                </Card>

                {available ? (
                  <Card>
                    <CardHeader>
                      <CardTitle className="text-base">
                        Computation details
                      </CardTitle>
                      <CardDescription>
                        Review income, taxes and the reconciliation between the
                        saved return and the reported sources.
                      </CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-4">
                      <div
                        role="group"
                        aria-label="Computation sections"
                        className="flex flex-wrap gap-2"
                      >
                        {TABS.map((tab) => (
                          <Button
                            key={tab.id}
                            type="button"
                            size="sm"
                            variant={activeTab === tab.id ? "default" : "outline"}
                            aria-pressed={activeTab === tab.id}
                            onClick={() => setActiveTab(tab.id)}
                          >
                            {tab.label}
                          </Button>
                        ))}
                      </div>

                      <div role="tabpanel" aria-label="Part A - Income" hidden={activeTab !== "a"}>
                        <ComputationRowsTable
                          rows={data.rows_a}
                          caption="Part A income rows"
                        />
                      </div>
                      <div role="tabpanel" aria-label="Part B - Taxes" hidden={activeTab !== "b"}>
                        <ComputationRowsTable
                          rows={data.rows_b}
                          caption="Part B tax rows"
                        />
                      </div>
                      <div role="tabpanel" aria-label="Part C - Reconciliation" hidden={activeTab !== "c"}>
                        <ReconciliationTable rows={data.reconciliation} />
                      </div>
                    </CardContent>
                  </Card>
                ) : null}
              </>
            ) : null
          ) : (
            <p className="text-sm text-muted-foreground">
              Choose a client and year, then click Generate to build the
              computation.
            </p>
          )}
        </>
      )}
    </div>
  );
}
