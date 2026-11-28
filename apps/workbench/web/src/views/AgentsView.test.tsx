// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { AgentsView } from "./AgentsView";
import {
  agentOperationsFixture,
  agentOperationsResponse,
} from "../test/agentOperations";

let fixture: ReturnType<typeof agentOperationsFixture>;
let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>;
beforeEach(() => {
  fixture = agentOperationsFixture();
  fetchMock = vi.fn<typeof fetch>(async (input, init) =>
    agentOperationsResponse(fixture, input, init),
  );
  vi.stubGlobal("fetch", fetchMock);
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function openRunDetails() {
  fireEvent.click(
    await screen.findByRole("button", { name: /^View run from/ }),
  );
}

it("shows only catalog models/reasoning, collapses details, and removes service metadata", async () => {
  const { container } = render(<AgentsView />);
  const model = await screen.findByRole("combobox", {
    name: "Model",
  });
  expect(
    within(model)
      .getAllByRole("option")
      .map((option) => option.textContent),
  ).toEqual(["GPT-6.1 Sol", "GPT-6.2 Sol"]);
  expect(
    within(screen.getByRole("combobox", { name: "Reasoning" }))
      .getAllByRole("option")
      .map((option) => option.textContent),
  ).toEqual(["Medium"]);
  expect(container.querySelector("details")?.open).toBe(false);
  expect(container.textContent).not.toMatch(
    /Runtime|Qualification revision|Official tariff|Local metadata|Preview and Live|semantic-review|semantic-judge|4 modes/i,
  );
  expect(
    screen.getAllByRole("heading", { name: "Semantic Judge" }),
  ).toHaveLength(1);
  expect(screen.queryByRole("heading", { name: "Latest run" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Run details" })).toBeNull();
  expect(
    fetchMock.mock.calls.every(
      ([, init]) => !init?.method || init.method === "GET",
    ),
  ).toBe(true);
});

it("identifies checkpoint-only history and groups activity without pretending new model requests occurred", async () => {
  render(<AgentsView />);
  await openRunDetails();
  expect(
    await screen.findByText(
      "2 saved results reused. No model requests were recorded.",
    ),
  ).toBeTruthy();
  const activity = screen.getByRole("table", { name: "Run activity" });
  expect(
    within(activity)
      .getAllByRole("columnheader")
      .map((header) => header.textContent),
  ).toEqual([
    "Time",
    "Operation / stage",
    "Case",
    "Status",
    "Elapsed",
    "TokensIn / out / read / write",
    "Estimated cost",
  ]);
  expect(within(activity).getAllByRole("row")).toHaveLength(4);
  expect(within(activity).getByText("2 saved results reused")).toBeTruthy();
  expect(activity.textContent).not.toMatch(/saved-case/);
  fireEvent.click(
    within(activity).getByRole("button", { name: "2 saved results reused" }),
  );
  const group = within(activity).getByRole("list", {
    name: "Saved checkpoint events",
  });
  expect(group.textContent).toContain("saved-case-one");
  expect(group.textContent).toContain("saved-case-two");
  fireEvent.change(
    screen.getByRole("searchbox", { name: "Search activity case" }),
    {
      target: { value: "saved-case-one" },
    },
  );
  expect(within(activity).getByText("1 saved result reused")).toBeTruthy();
  expect(within(activity).getAllByText("saved-case-one")).not.toHaveLength(0);
  expect(within(activity).queryByText("saved-case-two")).toBeNull();
  expect(screen.queryByText(fixture.run.run_id)).toBeNull();
  expect(screen.queryByLabelText("Run totals")).toBeNull();
  await openRunDetails();
  expect(screen.queryByRole("region", { name: "Run details" })).toBeNull();
});

it("shows per-call measured data, run coverage and semantic diagnostics separately", async () => {
  fixture.run = {
    ...fixture.run,
    physical_requests: 1,
    reused_cases: 0,
    estimated_cost_usd: "0.010400",
    usage: {
      input_tokens: 1200,
      output_tokens: 400,
      total_tokens: 1600,
      ordinary_input_tokens: null,
      cached_read_tokens: 200,
      cached_write_tokens: 17,
      reasoning_tokens: null,
    },
    usage_coverage: { known_calls: 1, total_calls: 1 },
    cost_coverage: { known_calls: 1, total_calls: 1 },
    cache_observed_requests: 1,
    cache_hit_percent: 100,
    cache_read_percent: 16.67,
    last_event_at: fixture.events[3].timestamp,
    operation: "judge_context",
    unknown_cases: 1,
    stage_progress: [
      { mode: "judge_context", planned_cases: 4, completed_cases: 2 },
    ],
  };
  const base = fixture.events[0];
  fixture.events[1] = {
    ...base,
    sequence: 2,
    kind: "call_completed",
    stage: "evidence_validation",
    mode: "judge_context",
    language: "uk",
    status: "completed",
    call: {
      call_id: "case-attempt-a",
      case_id: "scope-case-one",
      mode: "judge_context",
      provider_request_id: "req_scoped",
      actual_model: "gpt-6.1-sol",
      requests: 1,
      elapsed_ms: 53,
      usage: fixture.run.usage,
      estimated_cost_usd: "0.010400",
      estimated_cost_kind: "conservative_upper_bound",
      reserve_usd: "0.04",
    },
    diagnostic: { validation: "passed" },
    semantic: { sufficiency: "insufficient", expected_no_answer: true },
  };
  fixture.events[2] = {
    ...fixture.events[1],
    sequence: 3,
    status: "failed",
    reason: "INVALID_OUTPUT",
    diagnostic: {
      stage: "output_schema",
      reason: "invalid_output_json",
      validation: "failed",
    },
    semantic: null,
    call: {
      ...fixture.events[1].call!,
      call_id: "case-attempt-b",
      usage: null,
      estimated_cost_usd: null,
      estimated_cost_kind: null,
    },
  };
  render(<AgentsView />);
  await openRunDetails();
  const totals = await screen.findByLabelText("Run totals");
  expect(totals.textContent).toContain("$0.010400");
  expect(totals.textContent).toContain((1200).toLocaleString());
  expect(totals.textContent).toContain("400");
  const details = screen.getByRole("region", { name: "Run details" });
  expect(within(details).getByText("Cache write tokens")).toBeTruthy();
  expect(within(details).getByText("2 / 4")).toBeTruthy();
  const activity = screen.getByRole("table", { name: "Run activity" });
  expect(
    within(activity).getByText("53 ms", {
      exact: true,
      selector: "tr[data-event-sequence='2'] td",
    }),
  ).toBeTruthy();
  expect(within(activity).getByText("$0.010400")).toBeTruthy();
  expect(
    within(activity).getByText(`${(1200).toLocaleString()} / 400 / 200 / 17`),
  ).toBeTruthy();
  expect(within(activity).queryByText("req_scoped")).toBeNull();
  fireEvent.click(
    within(activity).getByRole("button", { name: "Context review completed" }),
  );
  expect(within(activity).getByText("req_scoped")).toBeTruthy();
  expect(within(activity).getByText("Conservative upper bound")).toBeTruthy();
  expect(within(activity).getByText("Insufficient")).toBeTruthy();
  expect(within(activity).getByText("Expected no answer")).toBeTruthy();
  fireEvent.change(
    screen.getByRole("combobox", { name: "Activity cache and reuse" }),
    { target: { value: "cache_write" } },
  );
  expect(within(activity).queryByText("Context review failed")).toBeNull();
  fireEvent.change(
    screen.getByRole("combobox", { name: "Activity cache and reuse" }),
    { target: { value: "" } },
  );
  fireEvent.click(
    within(activity).getByRole("button", { name: "Context review failed" }),
  );
  expect(within(activity).getByText("INVALID_OUTPUT")).toBeTruthy();
  expect(within(activity).getByText("invalid_output_json")).toBeTruthy();
});

it("does not turn missing usage or cost into zero or an estimate", async () => {
  fixture.run = {
    ...fixture.run,
    physical_requests: 1,
    reused_cases: 0,
    usage_coverage: { known_calls: 0, total_calls: 1 },
    cost_coverage: { known_calls: 0, total_calls: 1 },
  };
  render(<AgentsView />);
  await openRunDetails();
  const totals = await screen.findByLabelText("Run totals");
  expect(totals.textContent).toContain("Not reported");
  expect(totals.textContent).not.toContain("$0");
  expect(
    await screen.findByText(/totals include reported values only/),
  ).toBeTruthy();
});

it("honors server eligibility and persists a compatible alternate without a qualification gate", async () => {
  fixture.catalog.agents[0].profiles[1].selectable = false;
  render(<AgentsView />);
  const model = await screen.findByRole("combobox", {
    name: "Model",
  });
  fireEvent.change(model, { target: { value: "gpt-6.2-sol" } });
  expect(
    (
      screen.getByRole("button", {
        name: "Save selection",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  expect(screen.getByText(/unavailable for future runs/)).toBeTruthy();
  fixture.catalog.agents[0].profiles[1].selectable = true;
  fireEvent.click(
    screen.getByRole("button", { name: "Refresh agent operations" }),
  );
  await waitFor(() =>
    expect(
      (
        screen.getByRole("button", {
          name: "Save selection",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save selection" }));
  await screen.findByText("Saved for the next eligible run.");
  const writes = fetchMock.mock.calls.filter(
    ([, init]) => init?.method === "PUT",
  );
  expect(writes).toHaveLength(1);
  expect(JSON.parse(String(writes[0][1]?.body))).toEqual({
    profile_id: "semantic-review-6.2",
    expected_revision: "selection-test",
  });
  expect(
    screen.getByRole("table", { name: "Agent run history" }).textContent,
  ).toContain("GPT-6.1 Sol");
});

it("offers only the reasoning profiles registered for the chosen model, including a provider default", async () => {
  const primary = fixture.catalog.agents[0].profiles[0];
  fixture.catalog.agents[0].profiles.push({
    ...primary,
    profile_id: "semantic-review-default",
    reasoning_effort: null,
    selectable: false,
  });
  render(<AgentsView />);
  const reasoning = await screen.findByRole("combobox", { name: "Reasoning" });
  expect(
    within(reasoning)
      .getAllByRole("option")
      .map((option) => option.textContent),
  ).toEqual(["Medium", "Default"]);
  fireEvent.change(reasoning, { target: { value: "semantic-review-default" } });
  expect(
    (
      screen.getByRole("button", {
        name: "Save selection",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
  fireEvent.change(screen.getByRole("combobox", { name: "Model" }), {
    target: { value: "gpt-6.2-sol" },
  });
  expect(within(reasoning).getAllByRole("option")).toHaveLength(1);
});

it("renders an empty history from an empty backend without demonstration activity", async () => {
  fixture.runsAvailable = false;
  render(<AgentsView />);
  await screen.findByText("No matching runs.");
  expect(screen.queryByRole("table", { name: "Run activity" })).toBeNull();
  expect(screen.queryByLabelText("Run totals")).toBeNull();
});

it("lists all backend reasoning levels for both models and preserves the inspected effort across model changes", async () => {
  const agent = fixture.catalog.agents[0];
  const base = agent.profiles[0];
  const other = agent.profiles[1];
  for (const profile of [base, other]) {
    for (const effort of ["low", "high", "xhigh", "max"]) {
      agent.profiles.push({
        ...profile,
        profile_id: `${profile.profile_id}-${effort}`,
        reasoning_effort: effort,
        selectable: true,
        qualification: {
          state: "unqualified",
          revision: null,
          verified_at: null,
          reason: "offline_only",
        },
      });
    }
  }
  render(<AgentsView />);
  const reasoning = await screen.findByRole("combobox", { name: "Reasoning" });
  expect(
    within(reasoning)
      .getAllByRole("option")
      .map((option) => option.textContent),
  ).toEqual(["Low", "Medium", "High", "Xhigh", "Max"]);
  fireEvent.change(reasoning, { target: { value: "semantic-review-max" } });
  expect((reasoning as HTMLSelectElement).value).toBe("semantic-review-max");
  fireEvent.change(screen.getByRole("combobox", { name: "Model" }), {
    target: { value: other.model },
  });
  expect((reasoning as HTMLSelectElement).value).toBe(
    "semantic-review-6.2-max",
  );
  expect(
    within(reasoning)
      .getAllByRole("option")
      .map((option) => option.textContent),
  ).toEqual(["Low", "Medium", "High", "Xhigh", "Max"]);
  expect(
    (
      screen.getByRole("button", {
        name: "Save selection",
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(false);
});

it("withholds a run and activity belonging to a different agent", async () => {
  fixture.run.agent_id = "another-agent";
  render(<AgentsView />);
  await screen.findByText("No matching runs.");
  expect(screen.queryByRole("table", { name: "Run activity" })).toBeNull();
  expect(screen.queryByText(/saved results reused\. No model/)).toBeNull();
});

it("reports an unavailable API without inventing an agent, run or event", async () => {
  fixture.offline = true;
  render(<AgentsView />);
  await screen.findByText("Cannot reach the API. Reconnecting…");
  expect(screen.queryByRole("combobox", { name: "Model" })).toBeNull();
  expect(screen.queryByRole("table")).toBeNull();
});

it("marks retained observations as disconnected and disables model selection", async () => {
  render(<AgentsView />);
  await openRunDetails();
  await screen.findByText(
    "2 saved results reused. No model requests were recorded.",
  );
  fixture.offline = true;
  fireEvent.click(
    screen.getByRole("button", { name: "Refresh agent operations" }),
  );
  await screen.findByText("Disconnected · showing last update");
  expect(
    (
      screen.getByRole("combobox", {
        name: "Model",
      }) as HTMLSelectElement
    ).disabled,
  ).toBe(true);
  expect(
    screen.getByText(
      "2 saved results reused. No model requests were recorded.",
    ),
  ).toBeTruthy();
});
