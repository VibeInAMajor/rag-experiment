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

it("identifies checkpoint-only runs in Spend and expands individual saved records", async () => {
  render(<AgentsView />);
  await openRunDetails();
  expect(
    await screen.findByText(
      "2 saved results reused. No model requests were recorded.",
    ),
  ).toBeTruthy();
  const activity = screen.getByRole("region", { name: "Run activity" });
  expect(screen.queryByRole("table", { name: "Run activity" })).toBeNull();
  expect(within(activity).getAllByRole("button")).toHaveLength(3);
  expect(within(activity).getByText("2 saved results reused")).toBeTruthy();
  expect(activity.textContent).not.toMatch(/saved-case/);
  fireEvent.click(
    within(activity).getByRole("button", { name: /2 saved results reused/ }),
  );
  const group = within(activity).getByRole("list", {
    name: "Saved checkpoint events",
  });
  expect(group.textContent).toContain("saved-case-one");
  expect(group.textContent).toContain("saved-case-two");
  fireEvent.click(screen.getByText("Filters", { exact: true }));
  fireEvent.change(
    screen.getByRole("searchbox", { name: "Search activity case" }),
    {
      target: { value: "saved-case-one" },
    },
  );
  expect(within(activity).getByText("1 saved result reused")).toBeTruthy();
  expect(within(activity).getByText(/saved-case-one/)).toBeTruthy();
  expect(within(activity).queryByText("saved-case-two")).toBeNull();
  expect(screen.queryByText(fixture.run.run_id)).toBeNull();
  expect(screen.getByLabelText("Run totals").textContent).toContain(
    "Not reported",
  );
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
  const totals = screen.getByRole("complementary", { name: "Spend" });
  expect(totals.textContent).toContain("$0.010400");
  expect(totals.textContent).toContain((1200).toLocaleString());
  expect(totals.textContent).toContain("400");
  const details = screen.getByRole("region", { name: "Run details" });
  expect(within(totals).getByText("Cache write tokens")).toBeTruthy();
  expect(within(details).getByText("2 / 4")).toBeTruthy();
  const activity = screen.getByRole("region", { name: "Run activity" });
  expect(
    within(activity).getByText(/53 ms/, {
      selector: "li[data-event-sequence='2'] .agents-event-copy > span",
    }),
  ).toBeTruthy();
  expect(within(activity).queryByText("$0.010400")).toBeNull();
  expect(within(activity).queryByText("req_scoped")).toBeNull();
  fireEvent.click(
    within(activity).getByRole("button", { name: /Context review completed/ }),
  );
  expect(within(activity).queryByText("$0.010400")).toBeNull();
  for (const label of [
    "Event sequence",
    "Case",
    "Requested model",
    "Runtime revision",
    "Profile",
    "Tariff revision",
    "Estimated cost",
    "Served model",
    "Call ID",
    "Estimate basis",
  ]) {
    expect(within(activity).queryByText(label, { exact: true })).toBeNull();
  }
  expect(within(activity).getByText("Input tokens")).toBeTruthy();
  expect(within(activity).getByText("req_scoped")).toBeTruthy();
  expect(within(activity).getByText("Insufficient")).toBeTruthy();
  expect(within(activity).getByText("Expected no answer")).toBeTruthy();
  fireEvent.click(screen.getByText("Filters", { exact: true }));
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
    within(activity).getByRole("button", { name: /Context review failed/ }),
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

it("exposes cache bypass, request composition and quota in collapsed diagnostics while Spend uses backend savings", async () => {
  fixture.run.physical_requests = 2;
  fixture.run.cache_savings = {
    estimated_without_cache_usd: "0.00003220",
    estimated_net_savings_usd: "-0.00000055",
    coverage: { known_calls: 1, total_calls: 2 },
  };
  fixture.events[1] = {
    ...fixture.events[1],
    kind: "call_completed",
    call: {
      call_id: "observed-call",
      case_id: "observed-case",
      mode: "judge_evidence",
      actual_model: "gpt-6.1-sol",
      provider_request_id: null,
      requests: 1,
      elapsed_ms: 50,
      usage: null,
      estimated_cost_usd: null,
      reserve_usd: null,
      cache: {
        schema_version: 1,
        policy_revision: "explicit-30m/v3",
        policy_fingerprint: "a".repeat(64),
        requested_layout: "scoped-reference",
        layout_revision: "no-breakpoint/v1",
        eligibility: "prefix_too_short",
        scope_hash: null,
        key_hash: null,
        prefix_tokens: 800,
        suffix_tokens: 100,
        estimate_method: "o200k_base/offline/v1",
      },
      input_measurement: {
        schema_version: 1,
        wire_bytes: 9000,
        instructions_bytes: 900,
        schema_bytes: 2000,
        input_bytes: 4000,
        reference_bytes: 1500,
        candidate_bytes: 1000,
        context_bytes: null,
        answer_bytes: null,
        control_bytes: null,
        instructions_tokens: 200,
        schema_tokens: 600,
        input_tokens: 1000,
        reference_tokens: 400,
        candidate_tokens: 250,
        context_tokens: null,
        answer_tokens: null,
        control_tokens: null,
        estimated_input_tokens: 1800,
        token_estimate_method: "o200k_base/offline/v1",
        estimates_additive: false,
        billable: false,
      },
      quota: {
        schema_version: 1,
        source: "provider_headers/v1",
        request_limit: 5,
        request_remaining: 0,
        token_limit: null,
        token_remaining: null,
        reset_requests_seconds: 2.5,
        reset_tokens_seconds: null,
        retry_after_seconds: null,
      },
    },
  };
  render(<AgentsView />);
  const spend = await screen.findByRole("complementary", { name: "Spend" });
  expect(within(spend).getByText("$-0.00000055")).toBeTruthy();
  const activity = screen.getByRole("region", { name: "Run activity" });
  fireEvent.click(
    within(activity).getByRole("button", { name: /Evidence review completed/ }),
  );
  for (const summary of [
    "Prompt cache diagnostics",
    "Request composition",
    "Provider quota diagnostics",
  ]) {
    const toggle = within(activity).getByText(summary, { exact: true });
    expect((toggle.closest("details") as HTMLDetailsElement).open).toBe(false);
    fireEvent.click(toggle);
  }
  expect(within(activity).getByText("Prefix too short")).toBeTruthy();
  expect(
    within(activity).getByText("Requests remaining").nextElementSibling
      ?.textContent,
  ).toBe("0");
  expect(
    within(activity).getByText("Token limit").nextElementSibling?.textContent,
  ).toBe("—");
  expect(within(activity).getByText(/Estimates overlap/)).toBeTruthy();
  expect(
    within(activity).queryByText("Requested model", { exact: true }),
  ).toBeNull();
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
  expect(screen.queryByRole("region", { name: "Run activity" })).toBeNull();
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
  expect(screen.queryByRole("region", { name: "Run activity" })).toBeNull();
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

it("keeps Spend visible and updating while the chronological stream is paused or filtered", async () => {
  fixture.run = {
    ...fixture.run,
    status: "running",
    pending_calls: 1,
    reused_cases: 0,
    physical_requests: 1,
    estimated_cost_usd: "0.0000",
    pending_reserve_usd: "0.04",
  };
  render(<AgentsView />);
  const spend = await screen.findByRole("complementary", { name: "Spend" });
  expect(within(spend).getByText("$0.0000")).toBeTruthy();
  expect(within(spend).getByText("$0.04")).toBeTruthy();
  expect(screen.queryByRole("region", { name: "Run details" })).toBeNull();
  const activity = screen.getByRole("region", { name: "Run activity" });
  expect(
    Array.from(activity.querySelectorAll("[data-event-sequence]")).map((row) =>
      row.getAttribute("data-event-sequence"),
    ),
  ).toEqual(["1", "3", "4"]);
  fireEvent.click(screen.getByRole("button", { name: "Tail: on" }));
  await screen.findByRole("button", { name: "Tail: off" });
  fixture.run = {
    ...fixture.run,
    last_sequence: 5,
    estimated_cost_usd: "0.0300",
  };
  fixture.events.push({ ...fixture.events[3], sequence: 5 });
  fireEvent.click(
    screen.getByRole("button", { name: "Refresh agent operations" }),
  );
  await within(spend).findByText("$0.0300");
  expect(activity.querySelector('[data-event-sequence="5"]')).toBeNull();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Event filters" })).getByRole(
      "button",
      { name: "Errors" },
    ),
  );
  expect(
    within(activity).getByText("No matching activity on this page."),
  ).toBeTruthy();
  expect(within(spend).getByText("$0.0300")).toBeTruthy();
  fireEvent.click(
    within(screen.getByRole("group", { name: "Event filters" })).getByRole(
      "button",
      { name: /^All$/ },
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Tail: off" }));
  await waitFor(() =>
    expect(activity.querySelector('[data-event-sequence="5"]')).not.toBeNull(),
  );
});

it("switches stream and Spend together without showing the previous run during a delayed detail response", async () => {
  const older = agentOperationsFixture();
  older.run = {
    ...older.run,
    run_id: "22222222222222222222222222222222",
    model: "gpt-6.2-sol",
    started_at: "2026-11-27T00:00:01Z",
    estimated_cost_usd: "0.2222",
  };
  older.events = older.events.map((event) => ({
    ...event,
    run_id: older.run.run_id,
  }));
  let release: (() => void) | undefined;
  fetchMock.mockImplementation(async (input, init) => {
    const path = new URL(String(input), "http://localhost").pathname;
    if (path.endsWith(`/runs/${older.run.run_id}`)) {
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      return agentOperationsResponse(older, input, init);
    }
    const response = agentOperationsResponse(fixture, input, init);
    if (path.endsWith("/runs")) {
      const data = await response.json();
      return Response.json({ ...data, runs: [fixture.run, older.run] });
    }
    return response;
  });
  render(<AgentsView />);
  const history = await screen.findByRole("table", {
    name: "Agent run history",
  });
  await screen.findByRole("region", { name: "Run activity" });
  fireEvent.click(within(history).getAllByRole("button")[1]);
  const spend = screen.getByRole("complementary", { name: "Spend" });
  expect(within(spend).getByText("$0.2222")).toBeTruthy();
  expect(spend.textContent).toContain("GPT-6.2 Sol");
  expect(
    screen.getByRole("region", { name: "Run activity" }).textContent,
  ).not.toContain("Run started");
  await waitFor(() => expect(release).toBeDefined());
  release!();
  await screen.findByText("Run started", {
    selector: ".agents-event-copy strong",
  });
  expect(within(spend).getByText("$0.2222")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Show latest run" }));
  await waitFor(() => expect(spend.textContent).toContain("GPT-6.1 Sol"));
  expect(spend.textContent).not.toContain("$0.2222");
});

it("pauses tail on keyboard history navigation and exposes system and agent filters", async () => {
  render(<AgentsView />);
  const activity = await screen.findByRole("region", { name: "Run activity" });
  fireEvent.keyDown(activity, { key: "PageUp" });
  await screen.findByRole("button", { name: "Tail: off" });
  const filters = within(screen.getByRole("group", { name: "Event filters" }));
  fireEvent.click(filters.getByRole("button", { name: "System" }));
  expect(within(activity).getByText("Run started")).toBeTruthy();
  expect(within(activity).queryByText("2 saved results reused")).toBeNull();
  fireEvent.click(filters.getByRole("button", { name: /^Agent$/ }));
  expect(within(activity).queryByText("Run started")).toBeNull();
  expect(within(activity).getByText("2 saved results reused")).toBeTruthy();
});
