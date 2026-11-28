// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { contractRevision } from "../api/contracts";
import { useAgentOperations } from "./useAgentOperations";
import {
  agentOperationsFixture,
  agentOperationsResponse,
} from "../test/agentOperations";

beforeEach(() => {
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("scopes the default history to the agent returned by the real catalog response", async () => {
  const fixture = agentOperationsFixture();
  fixture.catalog.agents[0].agent_id = "catalog-agent";
  fixture.run.agent_id = "catalog-agent";
  const fetchMock = vi.fn<typeof fetch>(async (input, init) =>
    agentOperationsResponse(fixture, input, init),
  );
  vi.stubGlobal("fetch", fetchMock);
  const { result } = renderHook(() => useAgentOperations({}, null, () => {}));
  await waitFor(() => expect(result.current.connection).toBe("connected"));
  const requests = fetchMock.mock.calls.map(
    ([input]) => new URL(String(input), "http://localhost"),
  );
  expect(
    requests
      .find((url) => url.pathname.endsWith("/runs"))
      ?.searchParams.get("agent_id"),
  ).toBe("catalog-agent");
  expect(result.current.timeline?.events).toEqual(fixture.events);
});

it("does not populate any catalog, usage or activity when the API is offline", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(async () => {
      throw new TypeError("Offline test API");
    }),
  );
  const { result } = renderHook(() => useAgentOperations({}, null, () => {}));
  await waitFor(() => expect(result.current.connection).toBe("disconnected"));
  expect(result.current.catalog).toBeNull();
  expect(result.current.currentRun).toBeNull();
  expect(result.current.timeline).toBeNull();
});

it("aborts an outstanding catalog request when leaving Agents", async () => {
  const fetchMock = vi.fn<typeof fetch>(() => new Promise(() => {}));
  vi.stubGlobal("fetch", fetchMock);
  const { unmount } = renderHook(() => useAgentOperations({}, null, () => {}));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
  const signal = fetchMock.mock.calls[0][1]?.signal;
  expect(signal?.aborted).toBe(false);
  unmount();
  expect(signal?.aborted).toBe(true);
});

it("keeps the recorded event list unchanged across a refresh without new events", async () => {
  const fixture = agentOperationsFixture();
  const fetchMock = vi.fn<typeof fetch>(async (input, init) =>
    agentOperationsResponse(fixture, input, init),
  );
  vi.stubGlobal("fetch", fetchMock);
  const reset = vi.fn();
  const { result } = renderHook(() => useAgentOperations({}, null, reset));
  await waitFor(() => expect(result.current.timeline?.events).toHaveLength(4));
  const previous = result.current.updatedAt;
  act(() => result.current.refresh());
  await waitFor(() => expect(result.current.updatedAt).not.toBe(previous));
  expect(result.current.timeline?.events).toEqual(fixture.events);
  expect(
    fetchMock.mock.calls.filter(([input]) =>
      String(input).includes(`/runs/${fixture.run.run_id}`),
    ),
  ).toHaveLength(1);
});

it("reaches older retained events in bounded windows and returns to the live edge", async () => {
  const fixture = agentOperationsFixture();
  fixture.run.last_sequence = 375;
  fixture.events = Array.from({ length: 375 }, (_, index) => ({
    ...fixture.events[0],
    sequence: index + 1,
  }));
  const fetchMock = vi.fn<typeof fetch>(async (input, init) =>
    agentOperationsResponse(fixture, input, init),
  );
  vi.stubGlobal("fetch", fetchMock);
  const reset = vi.fn();
  const { result } = renderHook(() => useAgentOperations({}, null, reset));
  const firstSequence = () => result.current.timeline?.events[0].sequence;
  await waitFor(() => expect(firstSequence()).toBe(326));
  expect(result.current.following).toBe(true);

  for (const start of [276, 226, 176, 126, 76, 26, 1]) {
    act(() => result.current.showOlderActivity());
    await waitFor(() => expect(firstSequence()).toBe(start));
    expect(result.current.timeline?.events.length).toBeLessThanOrEqual(50);
  }
  expect(result.current.following).toBe(false);
  expect(result.current.hasOlderActivity).toBe(false);
  expect(result.current.hasNewerActivity).toBe(true);

  act(() => result.current.showNewerActivity());
  await waitFor(() => expect(firstSequence()).toBe(26));
  act(() => result.current.followActivity());
  await waitFor(() => expect(firstSequence()).toBe(326));
  expect(result.current.following).toBe(true);
  expect(result.current.hasNewerActivity).toBe(false);
});

it("keeps the activity snapshot while paused and still refreshes the run", async () => {
  const fixture = agentOperationsFixture();
  fixture.run.status = "running";
  const fetchMock = vi.fn<typeof fetch>(async (input, init) =>
    agentOperationsResponse(fixture, input, init),
  );
  vi.stubGlobal("fetch", fetchMock);
  const reset = vi.fn();
  const { result } = renderHook(() => useAgentOperations({}, null, reset));
  await waitFor(() => expect(result.current.timeline?.events).toHaveLength(4));
  const snapshot = result.current.timeline?.events;

  act(() => result.current.pauseActivity());
  fixture.events.push({ ...fixture.events[3], sequence: 5 });
  fixture.run.last_sequence = 5;
  act(() => result.current.refresh());
  await waitFor(() =>
    expect(result.current.timeline?.run.last_sequence).toBe(5),
  );
  expect(result.current.timeline?.events).toBe(snapshot);
  expect(result.current.hasNewerActivity).toBe(true);

  act(() => result.current.followActivity());
  await waitFor(() => expect(result.current.timeline?.events).toHaveLength(5));
  expect(result.current.following).toBe(true);
});

it("refreshes an expired activity cursor while preserving the visible window", async () => {
  const fixture = agentOperationsFixture();
  fixture.run.last_sequence = 51;
  fixture.events = Array.from({ length: 51 }, (_, index) => ({
    ...fixture.events[0],
    sequence: index + 1,
  }));
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const url = new URL(String(input), "http://localhost");
    if (url.searchParams.get("direction") === "older")
      return Response.json(
        {
          contract_revision: contractRevision,
          request_id: "expired-request",
          trace_id: "expired-trace",
          error: {
            http_status: 400,
            code: "INVALID_AGENT_CURSOR",
            message: "The cursor expired.",
            retryable: false,
          },
        },
        { status: 400 },
      );
    return agentOperationsResponse(fixture, input, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  const reset = vi.fn();
  const { result } = renderHook(() => useAgentOperations({}, null, reset));
  await waitFor(() => expect(result.current.hasOlderActivity).toBe(true));
  const snapshot = result.current.timeline?.events;

  act(() => result.current.showOlderActivity());
  await waitFor(() =>
    expect(result.current.activityError).toMatch(/activity cursor expired/),
  );
  expect(result.current.timeline?.events).toBe(snapshot);
  expect(result.current.connection).toBe("connected");

  act(() => result.current.followActivity());
  await waitFor(() =>
    expect(result.current.timeline?.events).not.toBe(snapshot),
  );
  expect(result.current.timeline?.events).toEqual(snapshot);
  expect(result.current.activityError).toBeNull();
  expect(result.current.following).toBe(true);
});

it("updates a paused run outside the bounded run pages without replacing its anchored events", async () => {
  const fixture = agentOperationsFixture();
  fixture.run.status = "running";
  let hideRun = false;
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    if (
      hideRun &&
      new URL(String(input), "http://localhost").pathname.endsWith("/runs")
    ) {
      return agentOperationsResponse(
        { ...fixture, runsAvailable: false },
        input,
        init,
      );
    }
    return agentOperationsResponse(fixture, input, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  const reset = vi.fn();
  const { result } = renderHook(() =>
    useAgentOperations({}, fixture.run.run_id, reset),
  );
  await waitFor(() => expect(result.current.timeline?.events).toHaveLength(4));
  const anchor = result.current.timeline?.events;
  act(() => result.current.pauseActivity());
  await waitFor(() => expect(result.current.following).toBe(false));
  hideRun = true;
  fixture.run = {
    ...fixture.run,
    physical_requests: 2,
    estimated_cost_usd: "0.1234",
    last_sequence: 5,
  };
  fixture.events.push({ ...fixture.events[3], sequence: 5 });
  act(() => result.current.refresh());
  await waitFor(() =>
    expect(result.current.timeline?.run.estimated_cost_usd).toBe("0.1234"),
  );
  expect(result.current.timeline?.events).toBe(anchor);
  expect(result.current.hasNewerActivity).toBe(true);
  expect(
    fetchMock.mock.calls.some(([input]) => String(input).includes("limit=1")),
  ).toBe(true);
});
