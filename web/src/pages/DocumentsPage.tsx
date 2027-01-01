import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, FileJson, FileText, FolderOpen, RefreshCw } from "lucide-react";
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
import { ApiError, api, fileDownloadUrl, fileZipUrl } from "@/lib/api";
import {
  queryKeys,
  useClients,
  useFileFolders,
  useFiles,
} from "@/lib/hooks";
import type { FileEntry } from "@/types";

function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

function formatModified(value: string): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function FileIcon({ entry }: { entry: FileEntry }) {
  if (entry.ext === "json") {
    return <FileJson className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />;
  }
  return <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />;
}

export function DocumentsPage() {
  const queryClient = useQueryClient();
  const clientsQuery = useClients();
  const clients = clientsQuery.data?.clients ?? [];

  const [clientId, setClientId] = useState<string>("");
  const [folder, setFolder] = useState<string>("");
  const [notice, setNotice] = useState("");
  const [convertError, setConvertError] = useState("");

  useEffect(() => {
    if (!clientId && clients.length > 0) {
      setClientId(clients[0].id);
    }
  }, [clients, clientId]);

  const selectedClient = clients.find((client) => client.id === clientId) ?? null;

  const foldersQuery = useFileFolders(clientId || null, Boolean(clientId));
  const folders = foldersQuery.data?.folders ?? [];

  useEffect(() => {
    if (folders.length === 0) {
      setFolder("");
      return;
    }
    if (!folder || !folders.some((item) => item.id === folder)) {
      setFolder(folders[0].id);
    }
  }, [folders, folder]);

  const filesQuery = useFiles(clientId || null, folder || null, Boolean(clientId && folder));
  const files = filesQuery.data?.files ?? [];

  const convertMutation = useMutation({
    mutationFn: (entry: FileEntry) =>
      api.convertFile({ client_id: clientId, folder, path: entry.relative_path }),
    onSuccess: (result) => {
      setConvertError("");
      setNotice(result.message);
      queryClient.setQueryData(queryKeys.files(clientId, folder), {
        folder,
        files: result.files,
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.fileFolders(clientId) });
    },
    onError: (error) => {
      setNotice("");
      setConvertError(errorText(error));
    },
  });

  function refreshAll() {
    void foldersQuery.refetch();
    if (folder) void filesQuery.refetch();
  }

  const selectedFolder = folders.find((item) => item.id === folder) ?? null;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Documents</h1>
        <p className="text-sm text-muted-foreground">
          Browse files saved on the server by client and year, then download them
          to this device.
        </p>
      </div>

      {clientsQuery.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Could not load clients</AlertTitle>
          <AlertDescription>{errorText(clientsQuery.error)}</AlertDescription>
        </Alert>
      ) : null}

      {!clientsQuery.isPending && clients.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">No clients yet</CardTitle>
            <CardDescription>
              Add a client and run a download first. Saved files will appear
              here.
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
              <CardTitle className="text-base">Choose a client and folder</CardTitle>
              <CardDescription>
                Files stay in the download folder on the server. Downloading
                sends a copy to this device.
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="documents-client">Client</Label>
                <Select value={clientId} onValueChange={(value) => {
                  setClientId(value);
                  setFolder("");
                  setNotice("");
                  setConvertError("");
                }}>
                  <SelectTrigger id="documents-client" aria-label="Client">
                    <SelectValue placeholder={clientsQuery.isPending ? "Loading clients..." : "Choose a client"} />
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
                <Label htmlFor="documents-folder">Folder</Label>
                <Select value={folder} onValueChange={(value) => {
                  setFolder(value);
                  setNotice("");
                  setConvertError("");
                }} disabled={foldersQuery.isPending || folders.length === 0}>
                  <SelectTrigger id="documents-folder" aria-label="Folder">
                    <SelectValue
                      placeholder={
                        foldersQuery.isPending
                          ? "Loading folders..."
                          : folders.length === 0
                            ? "No folders"
                            : "Choose a folder"
                      }
                    />
                  </SelectTrigger>
                  <SelectContent>
                    {folders.map((item) => (
                      <SelectItem key={item.id} value={item.id}>
                        {item.label} ({item.file_count} {item.file_count === 1 ? "file" : "files"})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </CardContent>
          </Card>

          {selectedClient ? (
            <Card>
              <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <FolderOpen className="size-5 text-primary" aria-hidden="true" />
                    {selectedFolder ? selectedFolder.label : "Files"}
                  </CardTitle>
                  <CardDescription>
                    {selectedClient.name}
                    {selectedFolder
                      ? ` - ${selectedFolder.file_count} ${selectedFolder.file_count === 1 ? "file" : "files"}, ${selectedFolder.total_size_label}`
                      : ""}
                  </CardDescription>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={refreshAll}
                    aria-label="Refresh files"
                  >
                    <RefreshCw aria-hidden="true" />
                    Refresh
                  </Button>
                  {folder && files.length > 0 ? (
                    <Button asChild size="sm">
                      <a href={fileZipUrl(clientId, folder)} download>
                        <Download aria-hidden="true" />
                        Download zip
                      </a>
                    </Button>
                  ) : null}
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {notice ? (
                  <Alert>
                    <AlertTitle>File converted</AlertTitle>
                    <AlertDescription>{notice}</AlertDescription>
                  </Alert>
                ) : null}
                {convertError ? (
                  <Alert variant="destructive">
                    <AlertTitle>Could not convert this file</AlertTitle>
                    <AlertDescription>{convertError}</AlertDescription>
                  </Alert>
                ) : null}

                {foldersQuery.isError ? (
                  <Alert variant="destructive">
                    <AlertTitle>Could not load folders</AlertTitle>
                    <AlertDescription>
                      {errorText(foldersQuery.error)}{" "}
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="ml-2"
                        onClick={() => void foldersQuery.refetch()}
                      >
                        Try again
                      </Button>
                    </AlertDescription>
                  </Alert>
                ) : foldersQuery.isPending ? (
                  <div className="space-y-2" aria-label="Loading folders">
                    <Skeleton className="h-8 w-full" />
                    <Skeleton className="h-8 w-full" />
                  </div>
                ) : folders.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No downloaded files were found for this client yet. Run a
                    download from the{" "}
                    <Link to="/downloads" className="underline underline-offset-4">
                      Downloads
                    </Link>{" "}
                    page first.
                  </p>
                ) : filesQuery.isError ? (
                  <Alert variant="destructive">
                    <AlertTitle>Could not load files</AlertTitle>
                    <AlertDescription>
                      {errorText(filesQuery.error)}{" "}
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="ml-2"
                        onClick={() => void filesQuery.refetch()}
                      >
                        Try again
                      </Button>
                    </AlertDescription>
                  </Alert>
                ) : filesQuery.isPending ? (
                  <div className="space-y-2" aria-label="Loading files">
                    <Skeleton className="h-8 w-full" />
                    <Skeleton className="h-8 w-full" />
                  </div>
                ) : files.length === 0 ? (
                  <p className="text-sm text-muted-foreground">This folder is empty.</p>
                ) : (
                  <div className="overflow-x-auto rounded-md border">
                    <table className="w-full min-w-[36rem] text-sm">
                      <thead className="bg-muted/50 text-left text-muted-foreground">
                        <tr>
                          <th scope="col" className="px-3 py-2 font-medium">File</th>
                          <th scope="col" className="px-3 py-2 font-medium">Size</th>
                          <th scope="col" className="px-3 py-2 font-medium">Modified</th>
                          <th scope="col" className="px-3 py-2 font-medium">Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {files.map((entry) => (
                          <tr key={entry.relative_path} className="border-t">
                            <td className="px-3 py-2">
                              <span className="flex items-center gap-2">
                                <FileIcon entry={entry} />
                                <span className="break-all font-mono text-xs">
                                  {entry.relative_path}
                                </span>
                                {entry.can_convert ? (
                                  <Badge variant="outline">Can convert</Badge>
                                ) : null}
                              </span>
                            </td>
                            <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">
                              {entry.size_label}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">
                              {formatModified(entry.modified)}
                            </td>
                            <td className="whitespace-nowrap px-3 py-2">
                              <span className="flex flex-wrap gap-2">
                                <Button asChild variant="outline" size="sm">
                                  <a
                                    href={fileDownloadUrl(clientId, folder, entry.relative_path)}
                                    download
                                    aria-label={`Download ${entry.relative_path}`}
                                  >
                                    <Download aria-hidden="true" />
                                    Download
                                  </a>
                                </Button>
                                {entry.can_convert ? (
                                  <Button
                                    type="button"
                                    variant="outline"
                                    size="sm"
                                    disabled={convertMutation.isPending}
                                    onClick={() => convertMutation.mutate(entry)}
                                    aria-label={`Convert ${entry.relative_path}`}
                                  >
                                    {convertMutation.isPending ? "Converting..." : "Convert"}
                                  </Button>
                                ) : null}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </CardContent>
            </Card>
          ) : null}
        </>
      )}
    </div>
  );
}
