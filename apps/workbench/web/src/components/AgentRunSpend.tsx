import type { AgentRun } from "../api/contracts";
import { activityStage } from "../domain/agentActivity";
import {
  modelLabel,
  money,
  number,
  percent,
  shortDate,
  title,
} from "../domain/agentOperationsDisplay";
import { isAgentRunActive } from "../hooks/useAgentOperations";

export function AgentRunSpend({ run }: { run: AgentRun }) {
  const usage = run.usage;
  const partial =
    run.usage_coverage.known_calls < run.usage_coverage.total_calls ||
    run.cost_coverage.known_calls < run.cost_coverage.total_calls;
  const checkpointOnly =
    run.physical_requests === 0 &&
    run.pending_calls === 0 &&
    run.reused_cases > 0;
  const counts = [
    ["Input tokens", usage?.input_tokens],
    ["Output tokens", usage?.output_tokens],
    ["Cache read tokens", usage?.cached_read_tokens],
    ["Cache write tokens", usage?.cached_write_tokens],
    ["Ordinary input tokens", usage?.ordinary_input_tokens],
    ["Reasoning tokens (in output)", usage?.reasoning_tokens],
    ["Total tokens", usage?.total_tokens],
  ] as const;
  return (
    <aside
      className="data-panel agents-spend"
      aria-labelledby="agent-spend-title"
    >
      <header className="agents-spend-heading">
        <h2 id="agent-spend-title">Spend</h2>
        <span>{title(run.status)}</span>
      </header>
      <div className="agents-spend-body">
        <p className="agents-spend-context">
          {modelLabel(run.model)} ·{" "}
          <time dateTime={run.started_at ?? run.queued_at}>
            {shortDate(run.started_at ?? run.queued_at)}
          </time>
        </p>
        <dl className="agents-spend-total" aria-label="Run totals">
          <dt>Estimated cost · USD</dt>
          <dd>{money(run.estimated_cost_usd)}</dd>
        </dl>
        {run.actual_models.some((model) => model !== run.model) && (
          <p className="agents-alert" role="status">
            The responding model differs from the selected model.
          </p>
        )}
        {checkpointOnly && (
          <p className="agents-caption">
            {number(run.reused_cases)} saved results reused. No model requests
            were recorded.
          </p>
        )}
        {partial && (
          <p className="agents-caption">
            Usage or cost is missing for some requests; totals include reported
            values only.
          </p>
        )}
        {run.pending_calls > 0 && (
          <p className="agents-pending">
            {isAgentRunActive(run)
              ? "Invocation pending. Usage is reported with the terminal result."
              : "Invocation outcome unavailable."}
          </p>
        )}
        <section className="agents-spend-section" aria-label="Token usage">
          <h3>Token usage</h3>
          <dl className="agents-spend-facts">
            {counts.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{number(value)}</dd>
              </div>
            ))}
          </dl>
        </section>
        <section
          className="agents-spend-section"
          aria-label="Cache and coverage"
        >
          <h3>Cache &amp; coverage</h3>
          <dl className="agents-spend-facts">
            <div>
              <dt>Cache hit rate</dt>
              <dd>{percent(run.cache_hit_percent)}</dd>
            </div>
            <div>
              <dt>Cache read share</dt>
              <dd>{percent(run.cache_read_percent)}</dd>
            </div>
            {run.cache_savings && (
              <>
                <div>
                  <dt>Net cache savings · USD</dt>
                  <dd>{money(run.cache_savings.estimated_net_savings_usd)}</dd>
                </div>
                <div>
                  <dt>Savings coverage</dt>
                  <dd>
                    {number(run.cache_savings.coverage.known_calls)} /{" "}
                    {number(run.cache_savings.coverage.total_calls)} requests
                  </dd>
                </div>
              </>
            )}
            <div>
              <dt>Usage coverage</dt>
              <dd>
                {number(run.usage_coverage.known_calls)} /{" "}
                {number(run.usage_coverage.total_calls)} requests
              </dd>
            </div>
            <div>
              <dt>Cost coverage</dt>
              <dd>
                {number(run.cost_coverage.known_calls)} /{" "}
                {number(run.cost_coverage.total_calls)} requests
              </dd>
            </div>
            <div>
              <dt>Cache observed</dt>
              <dd>{number(run.cache_observed_requests)} requests</dd>
            </div>
            {run.cache_read_share_observed_requests != null && (
              <div>
                <dt>Read share observed</dt>
                <dd>
                  {number(run.cache_read_share_observed_requests)} requests
                </dd>
              </div>
            )}
            {run.cache_write_observed_requests != null && (
              <div>
                <dt>Write coverage</dt>
                <dd>
                  {number(run.cache_write_observed_requests)} /{" "}
                  {number(run.physical_requests)} requests
                </dd>
              </div>
            )}
          </dl>
          {run.cache_savings?.unavailable_reason === "aggregate_limit" && (
            <p className="agents-caption">
              Aggregate cache savings exceed the supported amount range.
            </p>
          )}
        </section>
        <section className="agents-spend-section" aria-label="Run progress">
          <h3>Run progress</h3>
          <dl className="agents-spend-facts">
            <div>
              <dt>Current stage</dt>
              <dd>
                {[
                  ...new Set(
                    [run.operation, run.stage]
                      .filter((stage) => stage != null)
                      .map(activityStage),
                  ),
                ].join(" · ") || "Not reported"}
              </dd>
            </div>
            <div>
              <dt>Cases processed</dt>
              <dd>
                {number(run.completed_cases)}
                {run.planned_cases !== null &&
                  ` / ${number(run.planned_cases)}`}
              </dd>
            </div>
            <div>
              <dt>Physical requests</dt>
              <dd>{number(run.physical_requests)}</dd>
            </div>
            <div>
              <dt>Checkpoints reused</dt>
              <dd>{number(run.reused_cases)}</dd>
            </div>
            <div>
              <dt>Failed / blocked / unknown</dt>
              <dd>
                {number(run.failed_cases)} / {number(run.blocked_cases)} /{" "}
                {number(run.unknown_cases)}
              </dd>
            </div>
            <div>
              <dt>Pending requests</dt>
              <dd>{number(run.pending_calls)}</dd>
            </div>
            {run.pending_calls > 0 && (
              <div>
                <dt>Pending reserve</dt>
                <dd>{money(run.pending_reserve_usd)}</dd>
              </div>
            )}
            {run.budget_usd !== null && (
              <div>
                <dt>Budget</dt>
                <dd>{money(run.budget_usd)}</dd>
              </div>
            )}
          </dl>
        </section>
        <p className="agents-caption">
          Estimates use this run’s recorded tariff.
        </p>
      </div>
    </aside>
  );
}
