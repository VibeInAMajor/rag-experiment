import { afterEach, describe, expect, it, vi } from "vitest";
import { createWorkbenchApiClient } from "./client";
import { decodeDocumentVersions } from "./decode";

const hash = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824";
const meta = {
  contract_revision: "rag-api-v1.0",
  request_id: "request",
  trace_id: "trace",
};
const current = {
  version_id: "current",
  status: "active",
  created_at: "2026-12-03T12:00:00Z",
  content_sha256: hash,
  original_available: true,
  original_byte_length: 5,
};
const legacy = {
  version_id: "legacy",
  status: "superseded",
  created_at: "2026-12-02T12:00:00Z",
  content_sha256: null,
  original_available: false,
  original_byte_length: null,
};
const page = {
  ...meta,
  workspace_id: "development",
  source_id: "source",
  items: [current, legacy],
  next_after_version_id: null,
};
function json(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "Content-Type": "application/json", "X-Request-ID": "request" },
  });
}
function original(
  content = "hello",
  headers: Record<string, string> = {},
  status = 200,
) {
  return new Response(content, {
    status,
    headers: {
      "Content-Type": "application/octet-stream",
      ETag: `"${hash}"`,
      "Content-Disposition":
        "attachment; filename=\"original.bin\"; filename*=UTF-8''%D0%9D%D0%BE%D1%82%D0%B0%D1%82%D0%BA%D0%B8.md",
      ...headers,
    },
  });
}
afterEach(() => vi.useRealTimers());

describe("document version contracts", () => {
  it("keeps legacy unknowns and enforces scoped newest-first version pages", () => {
    expect(decodeDocumentVersions(page, "development", "source").items).toEqual(
      [current, legacy],
    );
    for (const invalid of [
      { ...page, workspace_id: "foreign" },
      { ...page, source_id: "another" },
      { ...page, items: [current, current] },
      { ...page, items: [legacy, current] },
      { ...page, items: [{ ...legacy, original_available: true }] },
      { ...page, items: [{ ...current, content_sha256: "not-a-hash" }] },
      { ...page, items: [{ ...current, original_byte_length: 8388609 }] },
      { ...page, next_after_version_id: "unknown" },
    ])
      expect(() =>
        decodeDocumentVersions(invalid, "development", "source"),
      ).toThrow();
    expect(() =>
      decodeDocumentVersions(page, "development", "source", "legacy"),
    ).toThrow();
  });

  it("uses bounded version keyset requests through the shared transport", async () => {
    const fetchImpl = vi
      .fn<typeof fetch>()
      .mockResolvedValue(json({ ...page, items: [legacy] }));
    const client = createWorkbenchApiClient({ fetchImpl });
    await client.listDocumentVersions("development", "source", {
      afterVersionId: "current",
    });
    expect(fetchImpl.mock.calls[0][0]).toBe(
      "/api/v1/workspaces/development/sources/source/versions?limit=25&after_version_id=current",
    );
    expect(fetchImpl.mock.calls[0][1]).toMatchObject({
      credentials: "omit",
      cache: "no-store",
      redirect: "error",
    });
    await expect(
      client.listDocumentVersions("development", "source", { limit: 101 }),
    ).rejects.toMatchObject({ code: "INVALID_PAGE_LIMIT" });
  });

  it("downloads exact historical bytes, verifies the hash and preserves the version filename", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(original());
    const client = createWorkbenchApiClient({ fetchImpl });
    const result = await client.downloadDocumentOriginal(
      "development",
      "source",
      "legacy",
      { expectedSha256: hash, expectedByteLength: 5 },
    );
    expect(await result.blob.text()).toBe("hello");
    expect(result.filename).toBe("Нотатки.md");
    expect(fetchImpl.mock.calls[0][0]).toBe(
      "/api/v1/workspaces/development/sources/source/versions/legacy/original",
    );
    expect(fetchImpl.mock.calls[0][1]).toMatchObject({
      headers: { Accept: "application/octet-stream" },
      credentials: "omit",
      cache: "no-store",
      redirect: "error",
    });
  });

  it("refuses incorrect bytes, identity headers, content types, partial responses and oversized streams", async () => {
    for (const response of [
      original("other"),
      original("hello", { ETag: '"wrong"' }),
      original("hello", { "Content-Length": "6" }),
      original("hello", { "Content-Type": "text/html" }),
      original("hello", {}, 206),
      original("helloo"),
    ]) {
      const client = createWorkbenchApiClient({
        fetchImpl: vi.fn<typeof fetch>().mockResolvedValue(response),
      });
      await expect(
        client.downloadDocumentOriginal("development", "source", "current", {
          expectedSha256: hash,
          expectedByteLength: 5,
        }),
      ).rejects.toMatchObject({ code: "INVALID_RESPONSE" });
    }
  });

  it("preserves safe original error codes and correlation without echoing a server payload", async () => {
    const response = json(
      {
        ...meta,
        error: {
          code: "EVIDENCE_NOT_AVAILABLE",
          message: "private server detail",
          http_status: 404,
          retryable: false,
        },
      },
      404,
    );
    const client = createWorkbenchApiClient({
      fetchImpl: vi.fn<typeof fetch>().mockResolvedValue(response),
    });
    await expect(
      client.downloadDocumentOriginal("development", "source", "legacy", {
        expectedSha256: hash,
        expectedByteLength: 5,
      }),
    ).rejects.toMatchObject({
      code: "EVIDENCE_NOT_AVAILABLE",
      requestId: "request",
      traceId: "trace",
      message: "This version has no saved original file.",
    });
  });

  it("aborts a stalled byte stream locally without producing a download", async () => {
    const body = new ReadableStream<Uint8Array>({ start() {} });
    const response = new Response(body, {
      headers: {
        "Content-Type": "application/octet-stream",
        ETag: `"${hash}"`,
      },
    });
    const client = createWorkbenchApiClient({
      fetchImpl: vi.fn<typeof fetch>().mockResolvedValue(response),
    });
    const controller = new AbortController();
    const work = client.downloadDocumentOriginal(
      "development",
      "source",
      "current",
      {
        expectedSha256: hash,
        expectedByteLength: 5,
        signal: controller.signal,
      },
    );
    controller.abort();
    await expect(work).rejects.toMatchObject({ code: "CANCELLED" });
  });
});
