import { expect, it } from "vitest";
import { agentOperationsFixture } from "../test/agentOperations";
import {
  activityStatus,
  activitySummary,
  agentActivity,
  filterAgentActivity,
} from "./agentActivity";

it("groups contiguous checkpoint reuse using distinct saved cases and preserves the original time", () => {
  const { events } = agentOperationsFixture();
  const duplicate = { ...events[2], sequence: 4 };
  const rows = agentActivity([
    ...events.slice(0, 3),
    duplicate,
    { ...events[3], sequence: 5 },
  ]);
  expect(rows.map((row) => row.title)).toEqual([
    "Run started",
    "2 saved results reused",
    "Run finished",
  ]);
  expect(rows[1].event).toBe(duplicate);
  expect(rows[1].checkpoints).toEqual([events[1], events[2], duplicate]);
  expect(events).toHaveLength(4);
});

it("keeps separate checkpoint groups on either side of a real model event", () => {
  const { events } = agentOperationsFixture();
  expect(
    agentActivity([
      events[1],
      { ...events[0], sequence: 3 },
      { ...events[2], sequence: 4 },
    ]).map((row) => row.title),
  ).toEqual(["1 saved result reused", "Run started", "1 saved result reused"]);
});

it("keeps failed checkpoint outcomes separate from successful restored results", () => {
  const { events } = agentOperationsFixture();
  const rows = agentActivity([
    events[1],
    { ...events[2], status: "failed", reason: "CONFIGURATION_ERROR" },
  ]);
  expect(rows).toHaveLength(2);
  expect(rows.map((row) => row.event.status)).toEqual(["completed", "failed"]);
});

it("orders events by stable sequence and describes real stages instead of generic updates", () => {
  const { events } = agentOperationsFixture();
  const input = [
    {
      ...events[0],
      sequence: 7,
      kind: "stage_changed" as const,
      stage: "provider_response",
      mode: "judge_context" as const,
    },
    { ...events[0], sequence: 3 },
  ];
  const rows = agentActivity(input);
  expect(rows.map((row) => row.event.sequence)).toEqual([3, 7]);
  expect(rows[1].title).toBe("Context review · Provider response");
  expect(input[0].sequence).toBe(7);
});

it("keeps opaque case identity in details and public labels in concise summaries", () => {
  const { events } = agentOperationsFixture();
  const event = {
    ...events[0],
    case_id: "case-112233aabbccddffeebb009988776655",
    language: "uk" as const,
  };
  expect(activitySummary(event)).toBe("Scoped case · UK · Admission");
  expect(activitySummary({ ...event, case_id: "public-case-7" })).toContain(
    "public-case-7",
  );
  expect(event.case_id).toBe("case-112233aabbccddffeebb009988776655");
});

it("describes the actual mode and failure reason without generating usage or identifiers", () => {
  const { events } = agentOperationsFixture();
  const rows = agentActivity([
    {
      ...events[0],
      kind: "call_completed",
      status: "blocked",
      reason: "BUDGET_EXCEEDED",
      call: {
        call_id: "private-call",
        case_id: "private-case",
        mode: "judge_evidence",
        actual_model: null,
        provider_request_id: null,
        requests: 0,
        elapsed_ms: null,
        usage: null,
        estimated_cost_usd: null,
        reserve_usd: null,
      },
    },
  ]);
  expect(rows[0].title).toBe("Evidence review blocked");
  expect(rows[0].detail).toBe("Budget exceeded");
  expect(agentActivity([])).toEqual([]);
});

it("filters on case, mode, operational status and reported cache or checkpoint state", () => {
  const { events } = agentOperationsFixture();
  const pending = {
    ...events[0],
    kind: "call_pending" as const,
    stage: "provider",
    mode: "judge_context" as const,
    case_id: "case-stable",
  };
  const reused = {
    ...events[1],
    mode: "judge_context" as const,
    case_id: "case-stable",
  };
  const blocked = {
    ...pending,
    kind: "case_completed" as const,
    status: "blocked" as const,
  };
  const activity = [pending, reused, blocked];
  const filters = {
    caseQuery: "CASE-stable",
    operation: "Context review",
    status: "",
    cache: "",
  };
  expect(
    filterAgentActivity(activity, { ...filters, cache: "reused" }),
  ).toEqual([reused]);
  expect(
    filterAgentActivity(activity, { ...filters, cache: "no_cache_hit" }),
  ).toEqual([]);
  expect(
    filterAgentActivity(activity, { ...filters, status: "attention" }),
  ).toEqual([blocked]);
  expect(activityStatus(pending)).toBe("pending");
  expect(agentActivity([pending])[0].title).toBe("Context review pending");
});
