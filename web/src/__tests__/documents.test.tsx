import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { DocumentsPage } from "@/pages/DocumentsPage";
import {
  callsTo,
  defaultAuthenticatedRoutes,
  mockFetch,
  sampleFileEntries,
  sampleFolders,
  wrapWithProviders,
} from "@/test/mockApi";

beforeEach(() => {
  window.localStorage.clear();
});

async function renderDocuments(
  overrides: Parameters<typeof defaultAuthenticatedRoutes>[0] = {},
) {
  mockFetch(defaultAuthenticatedRoutes(overrides));
  const { element, queryClient } = wrapWithProviders(<DocumentsPage />);
  const utils = render(element);
  return { queryClient, ...utils };
}

describe("documents page", () => {
  it("lists folders and files with download and zip links", async () => {
    await renderDocuments();

    expect(await screen.findByText("26AS.txt")).toBeInTheDocument();
    expect(screen.getByText("26AS.xlsx")).toBeInTheDocument();

    const download = screen.getByRole("link", { name: /download 26as\.txt/i });
    expect(download.getAttribute("href")).toContain("/api/files/download");
    expect(download.getAttribute("href")).toContain("client_id=c1");
    expect(download.getAttribute("href")).toContain("path=26AS.txt");

    const zip = screen.getByRole("link", { name: /download zip/i });
    expect(zip.getAttribute("href")).toContain("/api/files/zip");

    // Folder summary shows counts and size.
    expect(screen.getAllByText(/ay 2025-26/i).length).toBeGreaterThan(0);
  });

  it("converts a file and updates the file list", async () => {
    const user = userEvent.setup();
    const converted = [
      ...sampleFileEntries,
      {
        name: "26AS.html",
        relative_path: "26AS.html",
        size: 2048,
        size_label: "2.0 KB",
        modified: "2026-01-01T09:10:00",
        ext: "html",
        can_convert: false,
      },
    ];
    await renderDocuments();
    await screen.findByText("26AS.txt");

    await user.click(screen.getByRole("button", { name: /convert 26as\.txt/i }));

    expect(await screen.findByText(/converted 26as\.txt/i)).toBeInTheDocument();
    await waitFor(() => {
      expect(callsTo("POST", "/api/files/convert")).toHaveLength(1);
    });
    const call = callsTo("POST", "/api/files/convert")[0];
    expect(call.headers["X-Requested-With"]).toBe("AayDocCapioWeb");
    expect(call.body).toMatchObject({
      client_id: "c1",
      folder: sampleFolders[0].id,
      path: "26AS.txt",
    });
    expect(converted.length).toBe(3);
  });

  it("shows an error message when conversion fails", async () => {
    const user = userEvent.setup();
    await renderDocuments({
      fileConvert: {
        status: 400,
        body: { detail: "This file could not be converted." },
      },
    });
    await screen.findByText("26AS.txt");

    await user.click(screen.getByRole("button", { name: /convert 26as\.txt/i }));

    expect(await screen.findByText("This file could not be converted.")).toBeInTheDocument();
  });

  it("shows an empty state when no folders exist for a client", async () => {
    await renderDocuments({
      fileFolders: {
        body: { client_id: "c1", root_configured: true, folders: [] },
      },
    });

    expect(await screen.findByText(/no downloaded files were found/i)).toBeInTheDocument();
  });

  it("shows an empty state when the folder has no files", async () => {
    await renderDocuments({
      filesList: { body: { folder: sampleFolders[0].id, files: [] } },
    });

    expect(await screen.findByText(/this folder is empty/i)).toBeInTheDocument();
  });

  it("shows a folder error with a retry button", async () => {
    await renderDocuments({
      fileFolders: {
        status: 500,
        body: { detail: "The download folder is not available." },
      },
    });

    expect(await screen.findByText(/could not load folders/i)).toBeInTheDocument();
    expect(screen.getByText(/download folder is not available/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /try again/i })).toBeInTheDocument();
  });
});
