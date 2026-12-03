import { describe, expect, it } from "vitest";
import { agentOperationsFixture } from "../test/agentOperations";
import { decodeAgentCatalog, decodeAgentRunDetail } from "./decode";

function observedDetail(observations: Record<string, unknown> = {}) {
  const fixture = agentOperationsFixture();
  return {
    contract_revision: fixture.catalog.contract_revision,
    request_id: fixture.catalog.request_id,
    trace_id: fixture.catalog.trace_id,
    scope: "local-operator",
    run: fixture.run,
    events: [
      {
        ...fixture.events[1],
        schema_version: 1,
        scope: "local-operator",
        kind: "call_completed",
        call: {
          call_id: "call-observed",
          case_id: "case-observed",
          mode: "judge_evidence",
          actual_model: "gpt-6.1-sol",
          provider_request_id: null,
          requests: 1,
          elapsed_ms: 20,
          usage: null,
          estimated_cost_usd: null,
          estimated_cost_kind: null,
          cache_layout_revision: "scoped-reference/v1",
          wire_request_bytes: null,
          estimated_cache_prefix_tokens: null,
          reserve_usd: null,
          ...observations,
        },
      },
    ],
    next_cursor: "cursor-next",
    older_cursor: null,
    has_more: false,
  };
}

const measurement = {
  schema_version: 1,
  wire_bytes: 1500,
  instructions_bytes: 200,
  schema_bytes: 100,
  input_bytes: 900,
  reference_bytes: 800,
  estimated_input_tokens: 350,
  token_estimate_method: "utf8-upper-bound/v1",
  estimates_additive: false,
  billable: false,
};
const cache = {
  schema_version: 1,
  policy_revision: "explicit-30m/v2",
  policy_fingerprint: "a".repeat(64),
  requested_layout: "scoped-reference",
  layout_revision: "scoped-reference/v1",
  eligibility: "eligible",
  scope_hash: "b".repeat(64),
  key_hash: "c".repeat(64),
  prefix_tokens: 1300,
  suffix_tokens: 20,
  estimate_method: "o200k_base/offline/v1",
};
const quota = {
  schema_version: 1,
  source: "provider_headers/v1",
  request_remaining: 7,
  retry_after_seconds: 2.5,
};
const accounting = {
  schema_version: 1,
  policy_revision: "usage-accounting/v2",
  tariff_fingerprint: "d".repeat(64),
  pricing_version: "openai-standard-2026-11-27",
  currency: "USD",
  regional_allowance: "1.10",
  cost_is_invoice: false,
  estimated_net_savings_usd: "-0.00000055",
  savings_basis: "exact_categories",
};

describe("versioned agent resource observations", () => {
  it("decodes backend savings without combining filtered event data or losing signed precision", () => {
    const payload = observedDetail();
    payload.run.physical_requests = 2;
    payload.run.cache_savings = {
      estimated_without_cache_usd: "0.00003220",
      estimated_net_savings_usd: "-0.00000055",
      coverage: { known_calls: 1, total_calls: 2 },
    };
    const run = decodeAgentRunDetail(payload, payload.run.run_id).run;
    expect(run.cache_savings).toEqual(payload.run.cache_savings);
    delete payload.run.cache_savings;
    expect(
      decodeAgentRunDetail(payload, payload.run.run_id).run.cache_savings,
    ).toBeUndefined();
  });

  it("keeps a bounded aggregate unavailable without rejecting its observed coverage", () => {
    const payload = observedDetail();
    payload.run.physical_requests = 2;
    payload.run.cache_savings = {
      estimated_without_cache_usd: null,
      estimated_net_savings_usd: null,
      coverage: { known_calls: 2, total_calls: 2 },
      unavailable_reason: "aggregate_limit",
    };
    expect(
      decodeAgentRunDetail(payload, payload.run.run_id).run.cache_savings,
    ).toEqual(payload.run.cache_savings);
  });

  it.each([
    {
      estimated_without_cache_usd: "1",
      estimated_net_savings_usd: "-1",
      coverage: { known_calls: 0, total_calls: 1 },
    },
    {
      estimated_without_cache_usd: "1",
      estimated_net_savings_usd: "oops",
      coverage: { known_calls: 1, total_calls: 1 },
    },
    {
      estimated_without_cache_usd: null,
      estimated_net_savings_usd: "0",
      coverage: { known_calls: 1, total_calls: 1 },
    },
    {
      estimated_without_cache_usd: "1",
      estimated_net_savings_usd: "0",
      coverage: { known_calls: 1, total_calls: 2 },
    },
  ])("refuses contradictory or malformed aggregate savings", (savings) => {
    const payload = observedDetail();
    payload.run.physical_requests = 1;
    expect(() =>
      decodeAgentRunDetail(
        { ...payload, run: { ...payload.run, cache_savings: savings } },
        payload.run.run_id,
      ),
    ).toThrow();
  });
  it("preserves signed savings, measured cache eligibility and nullable quota independently", () => {
    const payload = observedDetail({
      cache,
      input_measurement: measurement,
      quota,
      accounting,
    });
    const call = decodeAgentRunDetail(payload, payload.run.run_id).events[0]
      .call;
    expect(call?.cache?.requested_layout).toBe("scoped-reference");
    expect(call?.cache?.prefix_tokens).toBe(1300);
    expect(call?.input_measurement?.reference_bytes).toBe(800);
    expect(call?.input_measurement?.candidate_tokens).toBeNull();
    expect(call?.input_measurement?.billable).toBe(false);
    expect(call?.quota?.retry_after_seconds).toBe(2.5);
    expect(call?.quota?.token_limit).toBeNull();
    expect(call?.accounting?.estimated_net_savings_usd).toBe("-0.00000055");
    expect(call?.accounting?.cost_is_invoice).toBe(false);
    expect(call?.estimated_cost_usd).toBeNull();
  });

  it("accepts legacy calls and catalogs without new observations or selection metadata", () => {
    const payload = observedDetail();
    const call = decodeAgentRunDetail(payload, payload.run.run_id).events[0]
      .call;
    expect(call?.cache).toBeUndefined();
    expect(call?.input_measurement).toBeUndefined();
    expect(call?.quota).toBeUndefined();
    expect(call?.accounting).toBeUndefined();
    const fixture = agentOperationsFixture();
    expect(
      decodeAgentCatalog(fixture.catalog).agents[0].selection_policy_revision,
    ).toBeUndefined();
    fixture.catalog.agents[0].selection_policy_revision =
      "configured-capabilities/v1";
    const catalog = decodeAgentCatalog(fixture.catalog);
    expect(catalog.agents[0].selection_policy_revision).toBe(
      "configured-capabilities/v1",
    );
    expect(catalog.agents[0].profiles[1].qualification.state).toBe(
      "unqualified",
    );
    expect(catalog.agents[0].profiles[1].selectable).toBe(true);
  });

  it.each([
    { input_measurement: { ...measurement, schema_version: true } },
    { input_measurement: { ...measurement, billable: true } },
    { input_measurement: { ...measurement, wire_bytes: -1 } },
    { input_measurement: { ...measurement, raw_prompt: "private-sentinel" } },
    { quota: { ...quota, retry_after_seconds: 86401 } },
    { quota: { ...quota, request_remaining: Number.NaN } },
    { quota: { ...quota, raw_headers: "private-sentinel" } },
    { cache: { ...cache, scope_hash: "private-sentinel" } },
    { cache: { ...cache, layout_revision: "unknown-layout" } },
    { cache: { ...cache, raw_scope: "private-sentinel" } },
    { accounting: { ...accounting, cost_is_invoice: true } },
    { accounting: { ...accounting, regional_allowance: "0.5" } },
    {
      accounting: {
        ...accounting,
        estimated_net_savings_usd: "private-sentinel",
      },
    },
  ])("refuses malformed or raw telemetry %#", (observations) => {
    const payload = observedDetail(observations);
    expect(() => decodeAgentRunDetail(payload, payload.run.run_id)).toThrow();
  });
});
