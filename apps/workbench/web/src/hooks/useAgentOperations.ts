import { useEffect, useRef, useState } from "react";
import {
  createWorkbenchApiClient,
  WorkbenchApiError,
  type AgentRunOptions,
} from "../api/client";
import type {
  AgentCatalog,
  AgentEvent,
  AgentRun,
  AgentRunDetail,
  AgentRunPage,
  AgentSelection,
} from "../api/contracts";

export function isAgentRunActive(run: AgentRun): boolean {
  return run.status === "queued" || run.status === "running";
}

type Timeline = {
  run: AgentRun;
  events: AgentEvent[];
  cursor: string | null;
  olderCursor: string | null | undefined;
  hasMore: boolean;
};

type ActivityPage = { cursor: string; direction?: "older" };
type ActivityPause = {
  runId: string;
  selectedRunId: string | null;
  page?: ActivityPage;
};

type OperationsState = {
  connection: "loading" | "connected" | "unavailable" | "disconnected";
  catalog: AgentCatalog | null;
  currentRun: AgentRun | null;
  history: AgentRunPage | null;
  historyKey: string;
  timeline: Timeline | null;
  activityPage: ActivityPage | null;
  activityError: string | null;
  updatedAt: number | null;
};

const initialState: OperationsState = {
  connection: "loading",
  catalog: null,
  currentRun: null,
  history: null,
  historyKey: "",
  timeline: null,
  activityPage: null,
  activityError: null,
  updatedAt: null,
};

const detailLimit = 50;

function activityWindow(detail: AgentRunDetail): Timeline {
  return {
    run: detail.run,
    events: detail.events,
    cursor: detail.next_cursor,
    olderCursor: detail.older_cursor,
    hasMore: detail.has_more,
  };
}

export function useAgentOperations(
  { agentId, model, status, cursor }: AgentRunOptions,
  selectedRunId: string | null,
  onHistoryReset: () => void,
) {
  const [client] = useState(createWorkbenchApiClient);
  const [state, setState] = useState(initialState);
  const [refreshId, setRefreshId] = useState(0);
  const [activityPause, setActivityPause] = useState<ActivityPause | null>(
    null,
  );
  const [saving, setSaving] = useState(false);
  const [selectionMessage, setSelectionMessage] = useState("");
  const selectionRequest = useRef<AbortController | null>(null);
  const activePoll = useRef<AbortController | null>(null);
  const cache = useRef<OperationsState>(initialState);
  const historyKey = JSON.stringify([agentId, model, status, cursor]);
  const paused =
    activityPause?.selectedRunId === selectedRunId ? activityPause : null;
  if (activityPause && !paused) setActivityPause(null);
  const refresh = () => setRefreshId((value) => value + 1);

  useEffect(() => {
    return () => selectionRequest.current?.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    activePoll.current = controller;
    const { signal } = controller;
    let timer: ReturnType<typeof setTimeout>;
    let delay = 0;
    let catalogAt = 0;
    let errors = 0;

    const publish = (next: OperationsState) => {
      if (signal.aborted) return;
      cache.current = next;
      setState(next);
    };

    async function poll() {
      if (document.hidden) return;
      const prior = cache.current;
      let catalog = prior.catalog;
      try {
        if (!catalog || Date.now() - catalogAt > 30_000) {
          catalog = await client.getAgentCatalog({ signal });
          catalogAt = Date.now();
        }
        if (!catalog.history_available) {
          publish({
            ...initialState,
            connection: "connected",
            catalog,
            updatedAt: Date.now(),
          });
          delay = 5000;
          return;
        }
        const effectiveAgentId = agentId ?? catalog.agents[0]?.agent_id;
        const head = await client.listAgentRuns({
          agentId: effectiveAgentId,
          limit: 20,
          signal,
        });
        const currentRun =
          head.runs.find(isAgentRunActive) ?? head.runs[0] ?? null;
        const history =
          model || status || cursor
            ? await client.listAgentRuns({
                agentId: effectiveAgentId,
                model,
                status,
                cursor,
                limit: 20,
                signal,
              })
            : head;
        const selected = selectedRunId ?? paused?.runId ?? currentRun?.run_id;
        let candidate = [...head.runs, ...history.runs].find(
          (run) => run.run_id === selected,
        );
        let timeline =
          prior.timeline?.run.run_id === selected ? prior.timeline : null;
        // A selected active run can fall outside both bounded history pages.
        // Refresh its snapshot in this poll even when its event anchor is paused.
        if (
          selected &&
          timeline &&
          !candidate &&
          isAgentRunActive(timeline.run)
        ) {
          const snapshot = await client.getAgentRun(selected, {
            signal,
            direction: "latest",
            limit: 1,
          });
          candidate = snapshot.run;
        }
        const requestedPage = paused?.page;
        let activityPage = paused ? prior.activityPage : null;
        let activityError = paused ? prior.activityError : null;
        const olderServer = timeline?.olderCursor === undefined;
        const legacyForward = olderServer
          ? (timeline?.cursor ?? undefined)
          : undefined;
        const latestRequired =
          !timeline ||
          prior.activityPage !== null ||
          (olderServer && timeline.hasMore) ||
          (candidate?.last_sequence ?? timeline.run.last_sequence) >
            (timeline.events.at(-1)?.sequence ?? 0) ||
          (!candidate && isAgentRunActive(timeline.run));
        if (selected && requestedPage && activityPage !== requestedPage) {
          try {
            const page = await client.getAgentRun(selected, {
              ...requestedPage,
              signal,
              limit: detailLimit,
            });
            if (page.events.length) {
              timeline = activityWindow(page);
              activityError = null;
            } else {
              activityError = "No events were available on that page.";
            }
          } catch (error) {
            if (signal.aborted) return;
            activityError =
              error instanceof WorkbenchApiError && error.httpStatus === 400
                ? "The activity cursor expired. Follow live to refresh the history."
                : "Could not load that activity page. Try again.";
          }
          activityPage = requestedPage;
        } else if (selected && (!timeline || (!paused && latestRequired))) {
          try {
            const update = await client.getAgentRun(selected, {
              signal,
              direction: legacyForward ? undefined : "latest",
              cursor: legacyForward,
              limit: detailLimit,
            });
            if (update.events.length || !timeline)
              timeline = activityWindow(update);
          } catch (error) {
            if (
              !(error instanceof WorkbenchApiError) ||
              (error.code !== "AGENT_RUN_NOT_FOUND" && error.httpStatus !== 400)
            )
              throw error;
            timeline = null;
          }
        }
        if (
          timeline &&
          candidate &&
          candidate.last_sequence >= timeline.run.last_sequence
        )
          timeline = { ...timeline, run: candidate };
        errors = 0;
        publish({
          connection: "connected",
          catalog,
          currentRun,
          history,
          historyKey,
          timeline,
          activityPage,
          activityError,
          updatedAt: Date.now(),
        });
        delay =
          !paused && olderServer && timeline?.hasMore
            ? 30
            : (currentRun && isAgentRunActive(currentRun)) ||
                (timeline && isAgentRunActive(timeline.run))
              ? 1000
              : 3500;
      } catch (error) {
        if (signal.aborted) return;
        errors += 1;
        catalogAt = 0;
        if (
          error instanceof WorkbenchApiError &&
          error.code === "INVALID_AGENT_CURSOR" &&
          cursor
        ) {
          onHistoryReset();
        } else if (
          error instanceof WorkbenchApiError &&
          (error.code === "AGENT_OPERATIONS_UNAVAILABLE" ||
            error.code === "AGENT_HISTORY_UNAVAILABLE" ||
            error.code === "AGENT_OPERATIONS_SAME_ORIGIN_REQUIRED" ||
            error.httpStatus === 404)
        ) {
          const availableCatalog =
            error.code === "AGENT_HISTORY_UNAVAILABLE" ? catalog : null;
          publish({
            ...initialState,
            connection: "unavailable",
            catalog: availableCatalog,
          });
        } else {
          publish({ ...prior, catalog, connection: "disconnected" });
        }
        delay = Math.min(15_000, 1000 * 2 ** Math.min(errors, 4));
      } finally {
        if (!signal.aborted && !document.hidden)
          timer = setTimeout(() => void poll(), delay);
      }
    }

    const reconnect = () => {
      if (!document.hidden) setRefreshId((value) => value + 1);
    };
    const visibilityChanged = () => setRefreshId((value) => value + 1);
    document.addEventListener("visibilitychange", visibilityChanged);
    window.addEventListener("online", reconnect);
    if (!document.hidden && !selectionRequest.current) void poll();
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", visibilityChanged);
      window.removeEventListener("online", reconnect);
    };
  }, [
    client,
    refreshId,
    agentId,
    model,
    status,
    cursor,
    selectedRunId,
    paused,
    historyKey,
    onHistoryReset,
  ]);

  const timeline =
    state.timeline?.run.run_id ===
    (selectedRunId ?? paused?.runId ?? state.currentRun?.run_id)
      ? state.timeline
      : null;
  const activityLoading =
    paused?.page != null && paused.page !== state.activityPage;
  const hasNewerActivity = Boolean(
    paused &&
    timeline?.cursor &&
    (timeline.hasMore ||
      (timeline.events.at(-1)?.sequence ?? 0) < timeline.run.last_sequence),
  );

  function pauseActivity(page?: ActivityPage) {
    if (!timeline || activityLoading) return;
    setActivityPause({ runId: timeline.run.run_id, selectedRunId, page });
  }

  async function selectProfile(
    agent: string,
    profile: string,
    current: AgentSelection,
  ) {
    if (selectionRequest.current || profile === current.profile_id) return;
    activePoll.current?.abort();
    const controller = new AbortController();
    selectionRequest.current = controller;
    setSaving(true);
    setSelectionMessage("");
    try {
      await client.saveAgentSelection(agent, profile, current.revision, {
        signal: controller.signal,
      });
      if (!controller.signal.aborted)
        setSelectionMessage("Saved for the next eligible run.");
    } catch (error) {
      if (!controller.signal.aborted) {
        setSelectionMessage(
          error instanceof WorkbenchApiError && error.httpStatus === 409
            ? "The selection changed or is unavailable. Review the refreshed profiles."
            : "Could not confirm the selection. The saved profile will be refreshed.",
        );
      }
    } finally {
      selectionRequest.current = null;
      if (!controller.signal.aborted) {
        setSaving(false);
        refresh();
      }
    }
  }

  return {
    ...state,
    history: state.historyKey === historyKey ? state.history : null,
    timeline,
    following: !paused,
    pauseActivity: () => pauseActivity(),
    followActivity: () => setActivityPause(null),
    showOlderActivity: () => {
      if (timeline?.olderCursor)
        pauseActivity({ cursor: timeline.olderCursor, direction: "older" });
    },
    showNewerActivity: () => {
      if (hasNewerActivity && timeline?.cursor)
        pauseActivity({ cursor: timeline.cursor });
    },
    hasOlderActivity: Boolean(timeline?.olderCursor),
    hasNewerActivity,
    activityLoading,
    activityError:
      paused?.page === state.activityPage ? state.activityError : null,
    refresh,
    saving,
    selectionMessage,
    selectProfile,
  };
}
