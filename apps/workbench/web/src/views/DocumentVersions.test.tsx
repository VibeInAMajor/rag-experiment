// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { WorkbenchApiError, type WorkbenchApiClient } from "../api/client";
import type { DocumentVersion, DocumentVersionPage } from "../api/contracts";
import { DocumentVersions } from "./DocumentVersions";

const NativeURL = URL;
const saved: Array<{ name: string; href: string }> = [];
const current: DocumentVersion = {
  version_id: "current-version",
  status: "active",
  created_at: "2026-12-03T12:00:00Z",
  content_sha256: "a".repeat(64),
  original_available: true,
  original_byte_length: 123,
};
const previous: DocumentVersion = {
  ...current,
  version_id: "previous-version",
  status: "superseded",
  created_at: "2026-12-02T12:00:00Z",
};
const legacy: DocumentVersion = {
  ...previous,
  version_id: "legacy-version",
  content_sha256: null,
  original_available: false,
  original_byte_length: null,
};
function page(
  items: DocumentVersion[] = [current, previous, legacy],
): DocumentVersionPage {
  return {
    contract_revision: "rag-api-v1.0",
    request_id: "request",
    trace_id: "trace",
    workspace_id: "development",
    source_id: "source",
    items,
    next_after_version_id: null,
  };
}
function client() {
  return {
    listDocumentVersions: vi
      .fn<WorkbenchApiClient["listDocumentVersions"]>()
      .mockResolvedValue(page()),
    downloadDocumentOriginal: vi
      .fn<WorkbenchApiClient["downloadDocumentOriginal"]>()
      .mockResolvedValue({
        blob: new Blob(["original"]),
        filename: "original-name.md",
      }),
  };
}
function deferred<T>() {
  let resolve: (value: T) => void = () => {};
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}
beforeEach(() => {
  saved.length = 0;
  vi.stubGlobal(
    "URL",
    class extends NativeURL {
      static createObjectURL = vi.fn(() => "blob:verified-original");
      static revokeObjectURL = vi.fn();
    },
  );
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push({ name: this.download, href: this.href });
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("lists current, previous and legacy versions and downloads the exact selected versions", async () => {
  const api = client();
  render(
    <DocumentVersions
      workspaceId="development"
      sourceId="source"
      activeVersionId="current-version"
      client={api}
    />,
  );
  const currentCard = await screen.findByRole("article", {
    name: "Version current-version",
  });
  const previousCard = screen.getByRole("article", {
    name: "Version previous-version",
  });
  expect(within(currentCard).getByText("Current")).toBeTruthy();
  expect(within(previousCard).getByText("Previous")).toBeTruthy();
  expect(currentCard.querySelector("code")?.title).toBe("current-version");
  fireEvent.click(
    within(previousCard).getByRole("button", { name: "Download original" }),
  );
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(api.downloadDocumentOriginal.mock.calls[0].slice(0, 3)).toEqual([
    "development",
    "source",
    "previous-version",
  ]);
  expect(api.downloadDocumentOriginal.mock.calls[0][3]).toMatchObject({
    expectedSha256: previous.content_sha256,
    expectedByteLength: 123,
  });
  expect(saved[0]).toEqual({
    name: "original-name.md",
    href: "blob:verified-original",
  });
  fireEvent.click(
    within(currentCard).getByRole("button", { name: "Download original" }),
  );
  await waitFor(() => expect(saved).toHaveLength(2));
  expect(api.downloadDocumentOriginal.mock.calls[1][2]).toBe("current-version");
  const unavailable = screen.getByRole("article", {
    name: "Version legacy-version",
  });
  expect(within(unavailable).getByText("Original unavailable")).toBeTruthy();
  expect(
    within(unavailable).queryByRole("button", { name: "Download original" }),
  ).toBeNull();
});

it("shows safe errors and retries version history without fixture fallback", async () => {
  const api = client();
  api.listDocumentVersions
    .mockRejectedValueOnce(
      new WorkbenchApiError("Version history is unavailable.", {
        kind: "http",
        code: "DEPENDENCY_UNAVAILABLE",
        requestId: "request-safe",
        retryable: true,
      }),
    )
    .mockResolvedValueOnce(page([]));
  render(
    <DocumentVersions
      workspaceId="development"
      sourceId="source"
      activeVersionId={null}
      client={api}
    />,
  );
  expect(screen.getByText("Loading versions…")).toBeTruthy();
  expect((await screen.findByRole("alert")).textContent).toContain(
    "request-safe",
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Retry version history" }),
  );
  expect(
    await screen.findByText(
      "No published versions were returned for this document.",
    ),
  ).toBeTruthy();
  expect(screen.queryAllByRole("article")).toHaveLength(0);
  expect(api.listDocumentVersions).toHaveBeenCalledTimes(2);
});

it("loads older pages by the confirmed version cursor", async () => {
  const api = client();
  api.listDocumentVersions
    .mockResolvedValueOnce({
      ...page([current]),
      next_after_version_id: current.version_id,
    })
    .mockResolvedValueOnce(page([previous]));
  render(
    <DocumentVersions
      workspaceId="development"
      sourceId="source"
      activeVersionId={current.version_id}
      client={api}
    />,
  );
  fireEvent.click(
    await screen.findByRole("button", { name: "Load older versions" }),
  );
  await screen.findByRole("article", { name: "Version previous-version" });
  expect(api.listDocumentVersions.mock.calls[1][2]).toMatchObject({
    afterVersionId: current.version_id,
    limit: 25,
  });
  expect(screen.getAllByRole("article")).toHaveLength(2);
  expect(
    screen.queryByRole("button", { name: "Load older versions" }),
  ).toBeNull();
});

it("aborts an old source read and ignores its late page after selection changes", async () => {
  const api = client();
  const pending = deferred<DocumentVersionPage>();
  api.listDocumentVersions
    .mockImplementationOnce(() => pending.promise)
    .mockResolvedValueOnce({
      ...page([{ ...current, version_id: "other-version" }]),
      source_id: "other",
    });
  const view = render(
    <DocumentVersions
      workspaceId="development"
      sourceId="source"
      activeVersionId={current.version_id}
      client={api}
    />,
  );
  view.rerender(
    <DocumentVersions
      workspaceId="development"
      sourceId="other"
      activeVersionId="other-version"
      client={api}
    />,
  );
  await screen.findByRole("article", { name: "Version other-version" });
  expect(api.listDocumentVersions.mock.calls[0][2]?.signal?.aborted).toBe(true);
  await act(async () => pending.resolve(page()));
  expect(
    screen.queryByRole("article", { name: "Version current-version" }),
  ).toBeNull();
});

it("cancels a pending original download across a workspace change and never creates its file URL", async () => {
  const api = client();
  const pending =
    deferred<
      Awaited<ReturnType<WorkbenchApiClient["downloadDocumentOriginal"]>>
    >();
  api.downloadDocumentOriginal.mockImplementationOnce(() => pending.promise);
  const view = render(
    <DocumentVersions
      workspaceId="development"
      sourceId="source"
      activeVersionId={current.version_id}
      client={api}
    />,
  );
  fireEvent.click(
    within(
      await screen.findByRole("article", { name: "Version current-version" }),
    ).getByRole("button", { name: "Download original" }),
  );
  await waitFor(() =>
    expect(api.downloadDocumentOriginal).toHaveBeenCalledOnce(),
  );
  view.rerender(
    <DocumentVersions
      workspaceId="another-workspace"
      sourceId="source"
      activeVersionId={current.version_id}
      client={api}
    />,
  );
  expect(api.downloadDocumentOriginal.mock.calls[0][3].signal?.aborted).toBe(
    true,
  );
  await act(async () =>
    pending.resolve({ blob: new Blob(["old"]), filename: "old.md" }),
  );
  expect(URL.createObjectURL).not.toHaveBeenCalled();
  expect(saved).toHaveLength(0);
});

it("aborts download on leaving Versions and keeps download failures visible for retry", async () => {
  const api = client();
  api.downloadDocumentOriginal.mockRejectedValueOnce(
    new WorkbenchApiError("The saved original could not be verified.", {
      kind: "http",
      code: "ASSET_INTEGRITY_ERROR",
      retryable: true,
    }),
  );
  const view = render(
    <DocumentVersions
      workspaceId="development"
      sourceId="source"
      activeVersionId={current.version_id}
      client={api}
    />,
  );
  const card = await screen.findByRole("article", {
    name: "Version current-version",
  });
  fireEvent.click(
    within(card).getByRole("button", { name: "Download original" }),
  );
  expect((await screen.findByRole("alert")).textContent).toContain(
    "ASSET_INTEGRITY_ERROR",
  );
  const pending =
    deferred<
      Awaited<ReturnType<WorkbenchApiClient["downloadDocumentOriginal"]>>
    >();
  api.downloadDocumentOriginal.mockImplementationOnce(() => pending.promise);
  fireEvent.click(
    within(card).getByRole("button", { name: "Download original" }),
  );
  await waitFor(() =>
    expect(api.downloadDocumentOriginal).toHaveBeenCalledTimes(2),
  );
  view.unmount();
  expect(api.downloadDocumentOriginal.mock.calls[1][3].signal?.aborted).toBe(
    true,
  );
  await act(async () =>
    pending.resolve({ blob: new Blob(["old"]), filename: "old.md" }),
  );
  expect(saved).toHaveLength(0);
});
