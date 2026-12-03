import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Copy, Download, RefreshCw } from "lucide-react";
import {
  createWorkbenchApiClient,
  WorkbenchApiError,
  type WorkbenchApiClient,
} from "../api/client";
import type { DocumentVersion } from "../api/contracts";
import { documentError, type DocumentError } from "../domain/liveDocuments";
import { DocumentsError } from "./LiveDocumentDetails";
import { documentTimestamp } from "./documentPresentation";

type VersionsClient = Pick<
  WorkbenchApiClient,
  "listDocumentVersions" | "downloadDocumentOriginal"
>;
type VersionState = {
  scope: string;
  items: DocumentVersion[];
  next: string | null;
  busy: boolean;
  error: DocumentError | null;
  failedAfter?: string;
};

function initialState(scope: string): VersionState {
  return { scope, items: [], next: null, busy: true, error: null };
}

function downloadName(filename: string | null, versionId: string): string {
  const fallback = `original-${versionId}.bin`;
  if (!filename || filename === "original.bin") return fallback;
  const safe = filename
    .replace(/[/\\:\u0000-\u001f\u007f]/gu, "_")
    .trim()
    .replace(/[. ]+$/u, "")
    .slice(0, 240);
  return safe && safe !== "." && safe !== ".." ? safe : fallback;
}

export function DocumentVersions({
  workspaceId,
  sourceId,
  activeVersionId,
  client,
}: {
  workspaceId: string;
  sourceId: string;
  activeVersionId: string | null;
  client?: VersionsClient;
}) {
  const api = useMemo(() => client ?? createWorkbenchApiClient(), [client]);
  const scope = JSON.stringify([workspaceId, sourceId, activeVersionId]);
  const currentScope = useRef(scope);
  currentScope.current = scope;
  const readGeneration = useRef(0);
  const downloadGeneration = useRef(0);
  const readController = useRef<AbortController | null>(null);
  const downloadController = useRef<AbortController | null>(null);
  const urls = useRef(new Map<string, number>());
  const [state, setState] = useState<VersionState>(() => initialState(scope));
  const [download, setDownload] = useState<{
    scope: string;
    versionId: string | null;
    error: DocumentError | null;
  }>({ scope, versionId: null, error: null });
  const [notice, setNotice] = useState({ scope, message: "" });

  const load = useCallback(
    (afterVersionId?: string) => {
      readController.current?.abort();
      const controller = new AbortController();
      readController.current = controller;
      const generation = ++readGeneration.current;
      const owns = () =>
        currentScope.current === scope &&
        readGeneration.current === generation &&
        !controller.signal.aborted;
      setState((previous) => ({
        ...(previous.scope === scope ? previous : initialState(scope)),
        busy: true,
        error: null,
        failedAfter: undefined,
      }));
      void api
        .listDocumentVersions(workspaceId, sourceId, {
          limit: 25,
          afterVersionId,
          signal: controller.signal,
        })
        .then((page) => {
          if (!owns()) return;
          setState((previous) => {
            const existing =
              afterVersionId && previous.scope === scope ? previous.items : [];
            const seen = new Set(existing.map((item) => item.version_id));
            if (page.items.some((item) => seen.has(item.version_id)))
              return {
                ...previous,
                busy: false,
                failedAfter: afterVersionId,
                error: documentError(
                  new WorkbenchApiError(
                    "Version history changed. Refresh versions before continuing.",
                    {
                      kind: "protocol",
                      code: "VERSION_HISTORY_CHANGED",
                      retryable: true,
                    },
                  ),
                ),
              };
            return {
              scope,
              items: [...existing, ...page.items],
              next: page.next_after_version_id,
              busy: false,
              error: null,
            };
          });
        })
        .catch((error: unknown) => {
          if (owns())
            setState((previous) => ({
              ...previous,
              busy: false,
              error: documentError(error),
              failedAfter: afterVersionId,
            }));
        });
    },
    [api, workspaceId, sourceId, scope],
  );

  useEffect(() => {
    load();
    return () => {
      readGeneration.current++;
      downloadGeneration.current++;
      readController.current?.abort();
      downloadController.current?.abort();
      for (const [url, timer] of urls.current) {
        window.clearTimeout(timer);
        URL.revokeObjectURL(url);
      }
      urls.current.clear();
    };
  }, [load]);

  const saveOriginal = async (version: DocumentVersion) => {
    if (
      !version.original_available ||
      !version.content_sha256 ||
      !version.original_byte_length
    )
      return;
    downloadController.current?.abort();
    const controller = new AbortController();
    downloadController.current = controller;
    const generation = ++downloadGeneration.current;
    const owns = () =>
      currentScope.current === scope &&
      downloadGeneration.current === generation &&
      !controller.signal.aborted;
    setDownload({ scope, versionId: version.version_id, error: null });
    setNotice({ scope, message: "" });
    try {
      const result = await api.downloadDocumentOriginal(
        workspaceId,
        sourceId,
        version.version_id,
        {
          expectedSha256: version.content_sha256,
          expectedByteLength: version.original_byte_length,
          signal: controller.signal,
        },
      );
      if (!owns()) return;
      const url = URL.createObjectURL(result.blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = downloadName(result.filename, version.version_id);
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      const timer = window.setTimeout(() => {
        URL.revokeObjectURL(url);
        urls.current.delete(url);
      }, 1000);
      urls.current.set(url, timer);
      setNotice({
        scope,
        message: `Download started for version ${version.version_id.slice(0, 12)}.`,
      });
      setDownload({ scope, versionId: null, error: null });
    } catch (error: unknown) {
      if (owns())
        setDownload({ scope, versionId: null, error: documentError(error) });
    }
  };

  const copyId = async (versionId: string) => {
    try {
      await navigator.clipboard.writeText(versionId);
      if (currentScope.current === scope)
        setNotice({ scope, message: "Version ID copied." });
    } catch {
      if (currentScope.current === scope)
        setNotice({
          scope,
          message: "Could not copy. Select the version ID to copy it manually.",
        });
    }
  };

  const visible = state.scope === scope ? state : initialState(scope);
  const pending = download.scope === scope ? download.versionId : null;
  return (
    <section
      className="document-versions"
      aria-label="Document versions"
      aria-busy={visible.busy}
    >
      <div className="document-versions-toolbar">
        <p className="detail-caption">
          {visible.items.length} versions loaded · Newest first
        </p>
        <button
          type="button"
          className="button"
          disabled={visible.busy}
          onClick={() => load()}
        >
          <RefreshCw size={14} aria-hidden="true" /> Refresh versions
        </button>
      </div>
      <p className="detail-caption">
        Download retained original files for each version. Earlier versions
        remain unchanged when a file is replaced.
      </p>
      <DocumentsError error={visible.error} />
      {visible.error && (
        <button
          type="button"
          className="button"
          onClick={() => load(visible.failedAfter)}
        >
          Retry version history
        </button>
      )}
      {download.scope === scope && <DocumentsError error={download.error} />}
      <div role="status" aria-live="polite">
        {visible.busy && <p className="detail-caption">Loading versions…</p>}
        {notice.scope === scope && notice.message && (
          <p className="detail-caption">{notice.message}</p>
        )}
      </div>
      {visible.items.map((version) => (
        <article
          className="detail-chunk document-version"
          key={version.version_id}
          aria-label={`Version ${version.version_id}`}
        >
          <header className="document-version-heading">
            <span
              className={`status ${version.status === "active" ? "success" : "neutral"}`}
            >
              {version.status === "active" ? "Current" : "Previous"}
            </span>
            <time className="detail-caption" dateTime={version.created_at}>
              {documentTimestamp(version.created_at)}
            </time>
          </header>
          <div className="document-version-identity">
            <code className="mono" title={version.version_id}>
              {version.version_id.slice(0, 12)}
            </code>
            <button
              type="button"
              className="icon-button"
              aria-label={`Copy version ID ${version.version_id}`}
              onClick={() => void copyId(version.version_id)}
            >
              <Copy size={13} aria-hidden="true" />
            </button>
          </div>
          <div className="document-version-download">
            <span className="detail-caption">
              {version.original_byte_length == null
                ? "Original size unavailable"
                : `${version.original_byte_length.toLocaleString("en-GB")} bytes`}
            </span>
            {version.original_available ? (
              <button
                type="button"
                className="button"
                disabled={pending !== null}
                onClick={() => void saveOriginal(version)}
              >
                <Download size={14} aria-hidden="true" />{" "}
                {pending === version.version_id
                  ? "Downloading…"
                  : "Download original"}
              </button>
            ) : (
              <span className="detail-caption">Original unavailable</span>
            )}
          </div>
        </article>
      ))}
      {!visible.busy && !visible.error && !visible.items.length && (
        <p className="view-muted">
          No published versions were returned for this document.
        </p>
      )}
      {visible.next && (
        <button
          type="button"
          className="button document-versions-more"
          disabled={visible.busy}
          onClick={() => load(visible.next ?? undefined)}
        >
          Load older versions
        </button>
      )}
    </section>
  );
}
