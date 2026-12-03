import type { AgentEvent, AgentInputMeasurement } from "../api/contracts";
import { humanizeActivity } from "../domain/agentActivity";
import { money, number } from "../domain/agentOperationsDisplay";

function DiagnosticFacts({
  entries,
}: {
  entries: readonly (readonly [string, string])[];
}) {
  return (
    <dl className="agents-facts">
      {entries.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Composition({ measurement }: { measurement: AgentInputMeasurement }) {
  const components = [
    "instructions",
    "schema",
    "input",
    "reference",
    "candidate",
    "context",
    "answer",
    "control",
  ] as const;
  return (
    <details className="agents-details">
      <summary>Request composition</summary>
      <DiagnosticFacts
        entries={[
          ["Serialized request bytes", number(measurement.wire_bytes)],
          [
            "Offline input estimate",
            number(measurement.estimated_input_tokens),
          ],
          [
            "Estimate method",
            measurement.token_estimate_method ?? "Not reported",
          ],
          ...components.map(
            (component) =>
              [
                humanizeActivity(component),
                `${number(measurement[`${component}_bytes`])} bytes · ${number(measurement[`${component}_tokens`])} estimated tokens`,
              ] as const,
          ),
        ]}
      />
      <p className="agents-caption">
        Estimates overlap and must not be added. They are not provider usage or
        charges.
      </p>
    </details>
  );
}

export function AgentCallDiagnostics({ call }: { call: AgentEvent["call"] }) {
  if (!call) return null;
  return (
    <>
      {call.accounting_rejection && (
        <p className="agents-caption" role="status">
          Supplementary accounting rejected:{" "}
          {humanizeActivity(call.accounting_rejection)}.
        </p>
      )}
      {call.cache && (
        <details className="agents-details">
          <summary>Prompt cache diagnostics</summary>
          <DiagnosticFacts
            entries={[
              ["Cache eligibility", humanizeActivity(call.cache.eligibility)],
              [
                "Requested layout",
                humanizeActivity(call.cache.requested_layout),
              ],
              ["Reusable prefix estimate", number(call.cache.prefix_tokens)],
              ["Dynamic suffix estimate", number(call.cache.suffix_tokens)],
              [
                "Measured cache read tokens",
                number(call.usage?.cached_read_tokens),
              ],
              [
                "Measured cache write tokens",
                number(call.usage?.cached_write_tokens),
              ],
            ]}
          />
          <p className="agents-caption">
            Eligibility is a request estimate; provider-reported reads establish
            actual reuse.
          </p>
        </details>
      )}
      {call.input_measurement && (
        <Composition measurement={call.input_measurement} />
      )}
      {call.quota && (
        <details className="agents-details">
          <summary>Provider quota diagnostics</summary>
          <DiagnosticFacts
            entries={[
              ["Request limit", number(call.quota.request_limit)],
              ["Requests remaining", number(call.quota.request_remaining)],
              ["Token limit", number(call.quota.token_limit)],
              ["Tokens remaining", number(call.quota.token_remaining)],
              [
                "Request reset",
                call.quota.reset_requests_seconds == null
                  ? "Not reported"
                  : `${number(call.quota.reset_requests_seconds)} s`,
              ],
              [
                "Token reset",
                call.quota.reset_tokens_seconds == null
                  ? "Not reported"
                  : `${number(call.quota.reset_tokens_seconds)} s`,
              ],
              [
                "Retry after",
                call.quota.retry_after_seconds == null
                  ? "Not reported"
                  : `${number(call.quota.retry_after_seconds)} s`,
              ],
            ]}
          />
        </details>
      )}
      {call.accounting && (
        <details className="agents-details">
          <summary>Cache savings diagnostics</summary>
          <DiagnosticFacts
            entries={[
              [
                "Without-cache estimate · USD",
                money(call.accounting.estimated_without_cache_usd),
              ],
              [
                "Net cache savings · USD",
                money(call.accounting.estimated_net_savings_usd),
              ],
              [
                "Savings measurement",
                humanizeActivity(call.accounting.savings_basis),
              ],
              [
                "Accounting status",
                call.accounting.unknown_reason
                  ? humanizeActivity(call.accounting.unknown_reason)
                  : "No reported issue",
              ],
            ]}
          />
          <p className="agents-caption">
            Negative savings include observed cache creation costs. Checkpoint
            reuse is not a provider cache saving.
          </p>
        </details>
      )}
    </>
  );
}
