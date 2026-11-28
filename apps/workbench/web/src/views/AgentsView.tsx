import { Fragment, useCallback, useState, type ReactNode } from "react";
import { ChevronRight, CircleAlert, Radio, RefreshCw } from "lucide-react";
import {
  agentRunStatuses,
  type AgentEvent,
  type AgentMoney,
  type AgentOperationsAgent,
  type AgentProfile,
  type AgentRun,
  type AgentRunStatus,
} from "../api/contracts";
import {
  activityCase,
  activityOperation,
  activityStage,
  activityStatus,
  agentActivity,
  filterAgentActivity,
  humanizeActivity,
} from "../domain/agentActivity";
import {
  isAgentRunActive,
  useAgentOperations,
} from "../hooks/useAgentOperations";
import "./agents.css";

const number = (value: number | null | undefined) =>
  value == null ? "—" : value.toLocaleString();
const money = (value: AgentMoney | undefined) =>
  value == null ? "Not reported" : `$${value}`;
const title = (value: string) =>
  value.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase());
const date = (value: string | number) => new Date(value).toLocaleString();
const shortDate = (value: string) =>
  new Date(value).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
const time = (value: string | number) =>
  new Date(value).toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
const modelLabel = (model: string) =>
  model.replace(/^gpt-(.+)-sol$/, "GPT-$1 Sol");
const reasoningOrder = new Map(
  ["none", "minimal", "low", "medium", "high", "xhigh", "max"].map(
    (effort, index) => [effort, index],
  ),
);
const estimateBasis = {
  exact_categories: "Reported token categories",
  conservative_upper_bound: "Conservative upper bound",
};

function RunStatus({ status }: { status: AgentRunStatus }) {
  const tone = {
    completed: "success",
    running: "running",
    queued: "neutral",
    failed: "error",
    blocked: "error",
    interrupted: "neutral",
    cancelled: "neutral",
  }[status];
  return <span className={`status ${tone}`}>{title(status)}</span>;
}

function ModelPanel({
  agent,
  profile,
  onInspect,
  onSave,
  saving,
  online,
  message,
}: {
  agent: AgentOperationsAgent;
  profile: AgentProfile;
  onInspect: (profile: string) => void;
  onSave: () => void;
  saving: boolean;
  online: boolean;
  message: string;
}) {
  const models = [...new Set(agent.profiles.map((option) => option.model))];
  const reasoning = agent.profiles
    .filter((option) => option.model === profile.model)
    .sort(
      (left, right) =>
        (reasoningOrder.get(left.reasoning_effort ?? "") ??
          Number.MAX_SAFE_INTEGER) -
        (reasoningOrder.get(right.reasoning_effort ?? "") ??
          Number.MAX_SAFE_INTEGER),
    );
  const rates = [
    ["Input", profile.tariff?.ordinary_input],
    ["Cached input", profile.tariff?.cached_read],
    ["Cache write", profile.tariff?.cached_write],
    ["Output", profile.tariff?.output],
  ] as const;
  return (
    <section
      className="data-panel agents-panel agents-model-panel"
      aria-labelledby="agent-model-title"
    >
      <header className="agents-panel-heading">
        <h2 id="agent-model-title">{agent.display_name}</h2>
      </header>
      <div className="agents-model-fields">
        <label className="view-filter">
          Model
          <select
            className="input"
            value={profile.model}
            disabled={saving || !online}
            onChange={(event) => {
              const options = agent.profiles.filter(
                (option) => option.model === event.target.value,
              );
              const next =
                options.find(
                  (option) =>
                    option.reasoning_effort === profile.reasoning_effort,
                ) ??
                options.find((option) => option.selectable) ??
                options[0];
              if (next) onInspect(next.profile_id);
            }}
          >
            {models.map((model) => (
              <option key={model} value={model}>
                {modelLabel(model)}
              </option>
            ))}
          </select>
        </label>
        <label className="view-filter">
          Reasoning
          <select
            className="input"
            value={profile.profile_id}
            disabled={saving || !online}
            onChange={(event) => onInspect(event.target.value)}
          >
            {reasoning.map((option) => (
              <option key={option.profile_id} value={option.profile_id}>
                {title(option.reasoning_effort ?? "default")}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!profile.selectable && (
        <p className="agents-caption" role="status">
          This model and reasoning combination is unavailable for future runs.
        </p>
      )}
      {profile.profile_id !== agent.selection.profile_id && (
        <div className="agents-actions">
          <button
            className="button button-primary"
            type="button"
            onClick={onSave}
            disabled={!online || saving || !profile.selectable}
          >
            {saving ? "Saving…" : "Save selection"}
          </button>
        </div>
      )}
      {message && (
        <p className="agents-caption" role="status">
          {message}
        </p>
      )}
      <details className="agents-details">
        <summary>Model details</summary>
        <dl className="agents-facts">
          <div>
            <dt>Input limit</dt>
            <dd>{number(profile.max_estimated_input_tokens)}</dd>
          </div>
          <div>
            <dt>Output limit</dt>
            <dd>{number(profile.max_output_tokens)}</dd>
          </div>
          {profile.timeout_seconds !== null && (
            <div>
              <dt>Timeout</dt>
              <dd>{profile.timeout_seconds} s</dd>
            </div>
          )}
          {profile.reserve_usd !== null && (
            <div>
              <dt>Request reserve</dt>
              <dd>{money(profile.reserve_usd)}</dd>
            </div>
          )}
        </dl>
        <div className="agents-inline-heading agents-rate-heading">
          <h3>Token rates</h3>
          <span>USD / 1M tokens</span>
        </div>
        <dl className="agents-facts">
          {rates.map(([label, rate]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{money(rate)}</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  );
}

function RunDetails({ run }: { run: AgentRun }) {
  const restored =
    run.physical_requests === 0 &&
    run.pending_calls === 0 &&
    run.reused_cases > 0;
  const lastEvent = run.last_event_at ?? run.finished_at;
  const coverage = (value: AgentRun["usage_coverage"]) =>
    `${number(value.known_calls)} / ${number(value.total_calls)} requests`;
  const percent = (value: number | null) =>
    value === null ? "Not reported" : `${number(value)}%`;
  return (
    <div
      className="agents-history-details"
      role="region"
      aria-label="Run details"
    >
      {restored ? (
        <p className="agents-restored">
          {number(run.reused_cases)} saved results reused. No model requests
          were recorded.
        </p>
      ) : (
        <>
          <dl className="agents-run-totals" aria-label="Run totals">
            <div>
              <dt>Observed estimated cost</dt>
              <dd>{money(run.estimated_cost_usd)}</dd>
            </div>
            <div>
              <dt>Tokens in</dt>
              <dd>{number(run.usage?.input_tokens)}</dd>
            </div>
            <div>
              <dt>Tokens out</dt>
              <dd>{number(run.usage?.output_tokens)}</dd>
            </div>
          </dl>
          {run.physical_requests > 0 &&
            (run.usage_coverage.known_calls < run.usage_coverage.total_calls ||
              run.cost_coverage.known_calls <
                run.cost_coverage.total_calls) && (
              <p className="agents-caption">
                Usage or cost is missing for some requests; totals include
                reported values only.
              </p>
            )}
        </>
      )}
      {run.pending_calls > 0 && (
        <p className="agents-pending">
          <Radio size={15} />
          {isAgentRunActive(run)
            ? "Invocation pending. Usage is reported with the terminal result."
            : "Invocation outcome unavailable."}
        </p>
      )}
      {run.actual_models.some((model) => model !== run.model) && (
        <p className="agents-alert" role="status">
          <CircleAlert size={16} />
          The responding model differs from the selected model.
        </p>
      )}
      <dl className="agents-facts">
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
          <dt>Last event</dt>
          <dd>
            {lastEvent ? (
              <time dateTime={lastEvent}>{date(lastEvent)}</time>
            ) : (
              "Not reported"
            )}
          </dd>
        </div>
        <div>
          <dt>Physical requests</dt>
          <dd>{number(run.physical_requests)}</dd>
        </div>
        <div>
          <dt>Cases processed</dt>
          <dd>
            {number(run.completed_cases)}
            {run.planned_cases !== null
              ? ` / ${number(run.planned_cases)}`
              : ""}
          </dd>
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
        {run.actual_models.length > 0 && (
          <div>
            <dt>Responding model</dt>
            <dd>{run.actual_models.map(modelLabel).join(", ")}</dd>
          </div>
        )}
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
        {run.usage?.cached_read_tokens != null && (
          <div>
            <dt>Cached input tokens</dt>
            <dd>{number(run.usage.cached_read_tokens)}</dd>
          </div>
        )}
        {run.usage?.cached_write_tokens != null && (
          <div>
            <dt>Cache write tokens</dt>
            <dd>{number(run.usage.cached_write_tokens)}</dd>
          </div>
        )}
        {run.usage?.reasoning_tokens != null && (
          <div>
            <dt>Reasoning tokens</dt>
            <dd>{number(run.usage.reasoning_tokens)}</dd>
          </div>
        )}
        {run.physical_requests > 0 && (
          <>
            <div>
              <dt>Usage coverage</dt>
              <dd>{coverage(run.usage_coverage)}</dd>
            </div>
            <div>
              <dt>Cost coverage</dt>
              <dd>{coverage(run.cost_coverage)}</dd>
            </div>
            <div>
              <dt>Cache read share</dt>
              <dd>
                {percent(run.cache_read_percent)}
                {run.cache_read_share_observed_requests != null &&
                  ` · ${number(run.cache_read_share_observed_requests)} observed`}
              </dd>
            </div>
            {run.cache_write_observed_requests != null && (
              <div>
                <dt>Cache write coverage</dt>
                <dd>
                  {number(run.cache_write_observed_requests)} /{" "}
                  {number(run.physical_requests)}
                </dd>
              </div>
            )}
            <div>
              <dt>Cache hit rate</dt>
              <dd>
                {percent(run.cache_hit_percent)} ·{" "}
                {number(run.cache_observed_requests)} observed
              </dd>
            </div>
          </>
        )}
      </dl>
      {run.stage_progress?.length ? (
        <dl
          className="agents-facts agents-stage-progress"
          aria-label="Cases by operation"
        >
          {run.stage_progress.map((stage) => (
            <div key={stage.mode}>
              <dt>{activityStage(stage.mode)}</dt>
              <dd>
                {number(stage.completed_cases)} / {number(stage.planned_cases)}
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="agents-caption">Per-operation counts unavailable.</p>
      )}
      <p className="agents-caption">
        Run-level semantic summary unavailable. Reported case outcomes appear in
        Activity details.
      </p>
    </div>
  );
}

function EventTime({ timestamp }: { timestamp: string }) {
  return (
    <time dateTime={timestamp} title={date(timestamp)}>
      {time(timestamp)}
    </time>
  );
}

function eventCost(event: AgentEvent) {
  if (event.replayed || !event.call) return "—";
  if (event.kind === "call_pending") return "Pending";
  if (event.call.requests === 0) return "No request";
  return money(event.call.estimated_cost_usd);
}

function FactList({ entries }: { entries: [string, ReactNode][] }) {
  return (
    <dl className="agents-facts">
      {entries
        .filter(([, value]) => value != null)
        .map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
    </dl>
  );
}

function EventFacts({ event, run }: { event: AgentEvent; run: AgentRun }) {
  const { call, diagnostic, semantic } = event;
  const facts: [string, ReactNode][] = [
    ["Event sequence", event.sequence],
    ["Case", activityCase(event)],
    ["Language", event.language?.toUpperCase()],
    ["Call ID", call?.call_id ?? event.call_id],
    ["Provider request ID", call?.provider_request_id],
    ["Requested model", modelLabel(run.model)],
    ["Served model", call?.actual_model ? modelLabel(call.actual_model) : null],
    ["Runtime revision", run.runtime_revision],
    ["Profile", run.profile_id],
    ["Physical requests", call?.requests],
    [
      "Estimate basis",
      call?.estimated_cost_kind
        ? estimateBasis[call.estimated_cost_kind]
        : null,
    ],
    [
      "Request reserve",
      call?.reserve_usd == null ? null : money(call.reserve_usd),
    ],
    ["Tariff revision", run.tariff?.version],
    ["Cache layout", call?.cache_layout_revision],
    [
      "Request bytes on wire",
      call?.wire_request_bytes == null ? null : number(call.wire_request_bytes),
    ],
    [
      "Estimated static prefix tokens",
      call?.estimated_cache_prefix_tokens == null
        ? null
        : number(call.estimated_cache_prefix_tokens),
    ],
    ["Error code", event.reason],
    [
      "Diagnostic stage",
      diagnostic?.stage ? activityStage(diagnostic.stage) : null,
    ],
    ["Diagnostic reason", diagnostic?.reason],
    ["Diagnostic field", diagnostic?.field],
    [
      "Validation outcome",
      diagnostic?.validation ? title(diagnostic.validation) : null,
    ],
  ];
  const semantics: [string, ReactNode][] = [
    [
      "Verdict category",
      semantic?.category ? humanizeActivity(semantic.category) : null,
    ],
    [
      "Grade",
      semantic?.grade === null && semantic.category
        ? "Ungraded"
        : semantic?.grade,
    ],
    [
      "Context sufficiency",
      semantic?.sufficiency ? title(semantic.sufficiency) : null,
    ],
    [
      "Answerability",
      semantic?.answerability ? humanizeActivity(semantic.answerability) : null,
    ],
    [
      "Abstention",
      semantic?.abstention ? humanizeActivity(semantic.abstention) : null,
    ],
    [
      "Expected no answer",
      semantic?.expected_no_answer == null
        ? null
        : semantic.expected_no_answer
          ? "Yes"
          : "No",
    ],
  ];
  return (
    <div className="agents-event-facts">
      <FactList entries={facts} />
      <h3>Semantic outcome</h3>
      {semantics.some(([, value]) => value != null) ? (
        <FactList entries={semantics} />
      ) : (
        <p className="agents-caption">Unavailable for this event.</p>
      )}
    </div>
  );
}

function Timeline({
  run,
  events,
  operations,
}: {
  run: AgentRun;
  events: AgentEvent[];
  operations: ReturnType<typeof useAgentOperations>;
}) {
  const [caseQuery, setCaseQuery] = useState("");
  const [operation, setOperation] = useState("");
  const [status, setStatus] = useState("");
  const [cache, setCache] = useState("");
  const [expanded, setExpanded] = useState<number | null>(null);
  const choices = [
    ...new Set(events.map(activityOperation).filter((mode) => mode != null)),
  ].sort();
  const matching = filterAgentActivity(events, {
    operation,
    caseQuery,
    status,
    cache,
  });
  const entries = agentActivity(matching);
  const first = events[0]?.sequence;
  const last = events.at(-1)?.sequence;
  return (
    <>
      <div className="agents-activity-toolbar">
        <div className="agents-filters">
          <input
            className="input"
            aria-label="Search activity case"
            placeholder="Search case ID"
            type="search"
            value={caseQuery}
            onChange={(event) => setCaseQuery(event.target.value)}
          />
          <select
            className="input"
            aria-label="Activity operation"
            value={operation}
            onChange={(event) => setOperation(event.target.value)}
          >
            <option value="">All operations</option>
            {operation && !choices.includes(operation) && (
              <option value={operation}>{operation}</option>
            )}
            {choices.map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
          <select
            className="input"
            aria-label="Activity status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="">All statuses</option>
            <option value="attention">Needs attention</option>
            <option value="pending">Pending</option>
            {agentRunStatuses.map((value) => (
              <option key={value} value={value}>
                {title(value)}
              </option>
            ))}
          </select>
          <select
            className="input"
            aria-label="Activity cache and reuse"
            value={cache}
            onChange={(event) => setCache(event.target.value)}
          >
            <option value="">All cache states</option>
            <option value="cache_hit">Cache hit</option>
            <option value="no_cache_hit">No cache hit reported</option>
            <option value="cache_write">Cache write</option>
            <option value="reused">Checkpoint reused</option>
          </select>
        </div>
        <button
          className="button button-secondary"
          type="button"
          onClick={
            operations.following
              ? operations.pauseActivity
              : operations.followActivity
          }
        >
          {operations.following ? "Pause updates" : "Follow live"}
        </button>
      </div>
      <div className="agents-activity-toolbar agents-activity-range">
        <span>
          {first == null
            ? "No events in view"
            : `Events ${number(first)}–${number(last)} of ${number(run.last_sequence)} recorded`}
          {matching.length !== events.length &&
            ` · ${number(matching.length)} matches in view`}
          {operations.activityLoading && " · Loading…"}
        </span>
        <div className="agents-filters">
          <button
            className="button button-secondary"
            type="button"
            disabled={
              !operations.hasNewerActivity || operations.activityLoading
            }
            onClick={operations.showNewerActivity}
          >
            Newer events
          </button>
          <button
            className="button button-secondary"
            type="button"
            disabled={
              !operations.hasOlderActivity || operations.activityLoading
            }
            onClick={operations.showOlderActivity}
          >
            Older events
          </button>
        </div>
      </div>
      {operations.activityError && (
        <p className="agents-alert" role="status">
          {operations.activityError}
        </p>
      )}
      <div
        className="data-panel data-scroll agents-activity-scroll"
        tabIndex={0}
        role="region"
        aria-label="Activity event table"
      >
        {entries.length === 0 ? (
          <p className="agents-empty">
            {events.length
              ? "No matching activity on this page."
              : "No activity recorded for this run."}
          </p>
        ) : (
          <table
            className="data-table agents-activity"
            aria-label="Run activity"
          >
            <thead>
              <tr>
                <th scope="col">Time</th>
                <th scope="col">Operation / stage</th>
                <th scope="col">Case</th>
                <th scope="col">Status</th>
                <th scope="col">Elapsed</th>
                <th scope="col">
                  Tokens<small>In / out / read / write</small>
                </th>
                <th scope="col">Estimated cost</th>
              </tr>
            </thead>
            <tbody>
              {entries.map(({ event, title: label, detail, checkpoints }) => {
                const { call } = event;
                const usage = event.replayed ? null : call?.usage;
                const cost = eventCost(event);
                const outcome = activityStatus(event);
                const mode = activityOperation(event);
                const stage =
                  event.kind !== "call_pending" && event.stage
                    ? activityStage(event.stage)
                    : null;
                const operation =
                  event.kind === "call_pending" ||
                  (event.kind === "call_completed" && !event.replayed)
                    ? null
                    : mode;
                const description = [
                  ...new Set([operation, stage, detail].filter(Boolean)),
                ].join(" · ");
                const group = checkpoints.length > 1;
                const key = checkpoints[0]?.sequence ?? event.sequence;
                const open = expanded === key;
                return (
                  <Fragment key={key}>
                    <tr data-event-sequence={event.sequence}>
                      <td className="agents-event-time">
                        <EventTime timestamp={event.timestamp} />
                      </td>
                      <td>
                        <button
                          className="agents-event-expand"
                          type="button"
                          aria-expanded={open}
                          onClick={() => setExpanded(open ? null : key)}
                        >
                          <ChevronRight aria-hidden="true" size={14} />
                          <strong>{label}</strong>
                        </button>
                        {description && <small>{description}</small>}
                      </td>
                      <td className="agents-event-case">
                        <span
                          title={
                            group
                              ? undefined
                              : (activityCase(event) ?? undefined)
                          }
                        >
                          {group
                            ? "Multiple cases"
                            : (activityCase(event) ?? "—")}
                        </span>
                        {!group && event.language && (
                          <small>{event.language.toUpperCase()}</small>
                        )}
                      </td>
                      <td>
                        {outcome === "pending" ? (
                          <span className="status running">Pending</span>
                        ) : outcome ? (
                          <RunStatus status={outcome} />
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="agents-numeric">
                        {call?.elapsed_ms == null
                          ? "—"
                          : `${number(call.elapsed_ms)} ms`}
                      </td>
                      <td className="agents-numeric">
                        {usage
                          ? [
                              usage.input_tokens,
                              usage.output_tokens,
                              usage.cached_read_tokens,
                              usage.cached_write_tokens,
                            ]
                              .map(number)
                              .join(" / ")
                          : "—"}
                      </td>
                      <td
                        className="agents-numeric agents-event-cost"
                        title={cost === "—" ? undefined : cost}
                      >
                        {cost}
                      </td>
                    </tr>
                    {open && (
                      <tr className="agents-activity-detail-row">
                        <td colSpan={7}>
                          {group ? (
                            <ul
                              className="agents-checkpoints"
                              aria-label="Saved checkpoint events"
                            >
                              {[...checkpoints].reverse().map((checkpoint) => (
                                <li key={checkpoint.sequence}>
                                  <details>
                                    <summary>
                                      <EventTime
                                        timestamp={checkpoint.timestamp}
                                      />{" "}
                                      {activityCase(checkpoint) ??
                                        `Event ${checkpoint.sequence}`}
                                      {checkpoint.language &&
                                        ` · ${checkpoint.language.toUpperCase()}`}
                                    </summary>
                                    <EventFacts event={checkpoint} run={run} />
                                  </details>
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <EventFacts event={event} run={run} />
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}

export function AgentsView() {
  const [agentId, setAgentId] = useState<string>();
  const [inspected, setInspected] = useState<string>();
  const [status, setStatus] = useState<AgentRunStatus>();
  const [model, setModel] = useState<string>();
  const [cursors, setCursors] = useState<string[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const resetHistory = useCallback(() => setCursors([]), []);
  const ops = useAgentOperations(
    { agentId, status, model, cursor: cursors.at(-1) },
    selectedRunId,
    resetHistory,
  );
  const agent =
    ops.catalog?.agents.find((entry) => entry.agent_id === agentId) ??
    ops.catalog?.agents[0];
  const profile =
    agent?.profiles.find((entry) => entry.profile_id === inspected) ??
    agent?.profiles.find(
      (entry) => entry.profile_id === agent.selection.profile_id,
    );
  const candidate =
    ops.timeline?.run ??
    (selectedRunId
      ? (ops.history?.runs.find((entry) => entry.run_id === selectedRunId) ??
        null)
      : ops.currentRun);
  const run = candidate?.agent_id === agent?.agent_id ? candidate : null;
  const history = ops.history?.runs.filter(
    (entry) => entry.agent_id === agent?.agent_id,
  );
  const connectionLabels = {
    loading: "Connecting",
    connected: "Connected",
    unavailable: "Unavailable",
    disconnected: ops.updatedAt
      ? "Disconnected · showing last update"
      : "Disconnected",
  };
  return (
    <section className="view-page agents-page" aria-labelledby="agents-title">
      <header className="view-heading">
        <h1 id="agents-title">Agents</h1>
        <div className="agents-connection">
          <button
            type="button"
            className="icon-button"
            title="Refresh agent operations"
            aria-label="Refresh agent operations"
            onClick={ops.refresh}
          >
            <RefreshCw size={17} />
          </button>
          <span
            className={`status ${ops.connection === "connected" ? "success" : "neutral"}`}
            role="status"
          >
            {connectionLabels[ops.connection]}
          </span>
          {ops.updatedAt && (
            <time
              dateTime={new Date(ops.updatedAt).toISOString()}
              title={date(ops.updatedAt)}
            >
              {time(ops.updatedAt)}
            </time>
          )}
        </div>
      </header>
      {!agent || !profile ? (
        <div className="data-panel agents-empty">
          {ops.connection === "loading"
            ? "Loading agents…"
            : ops.connection === "disconnected"
              ? "Cannot reach the API. Reconnecting…"
              : ops.catalog
                ? "No agents are configured."
                : "Agent operations are unavailable. Connect an agent journal to see models and runs."}
        </div>
      ) : (
        <>
          {ops.catalog && ops.catalog.agents.length > 1 && (
            <label className="view-filter agents-registry">
              Agent
              <select
                className="input"
                value={agent.agent_id}
                onChange={(event) => {
                  setAgentId(event.target.value);
                  setInspected(undefined);
                  setStatus(undefined);
                  setModel(undefined);
                  setCursors([]);
                  setSelectedRunId(null);
                }}
              >
                {ops.catalog.agents.map((entry) => (
                  <option key={entry.agent_id} value={entry.agent_id}>
                    {entry.display_name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {(!ops.catalog?.history_available ||
            ops.connection === "unavailable") && (
            <p className="agents-alert">Run history is unavailable.</p>
          )}
          <ModelPanel
            agent={agent}
            profile={profile}
            onInspect={setInspected}
            onSave={() =>
              void ops.selectProfile(
                agent.agent_id,
                profile.profile_id,
                agent.selection,
              )
            }
            online={ops.connection === "connected"}
            saving={ops.saving}
            message={ops.selectionMessage}
          />
          <section
            className="agents-section"
            aria-labelledby="agent-activity-title"
          >
            <div className="agents-inline-heading">
              <h2 id="agent-activity-title">Activity</h2>
              {selectedRunId && (
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => setSelectedRunId(null)}
                >
                  Show latest run
                </button>
              )}
            </div>
            {run ? (
              <Timeline
                key={run.run_id}
                run={run}
                events={
                  ops.timeline?.run.run_id === run.run_id
                    ? ops.timeline.events
                    : []
                }
                operations={ops}
              />
            ) : (
              <div className="data-panel agents-empty">
                No activity recorded for this run.
              </div>
            )}
          </section>
          <section
            className="agents-section"
            aria-labelledby="agent-history-title"
          >
            <div className="agents-inline-heading">
              <h2 id="agent-history-title">Run history</h2>
              <div className="agents-filters">
                <select
                  aria-label="Run status"
                  className="input"
                  value={status ?? ""}
                  onChange={(event) => {
                    setStatus(
                      (event.target.value || undefined) as
                        AgentRunStatus | undefined,
                    );
                    setCursors([]);
                  }}
                >
                  <option value="">All statuses</option>
                  {agentRunStatuses.map((value) => (
                    <option key={value} value={value}>
                      {title(value)}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Run model"
                  className="input"
                  value={model ?? ""}
                  onChange={(event) => {
                    setModel(event.target.value || undefined);
                    setCursors([]);
                  }}
                >
                  <option value="">All models</option>
                  {[...new Set(agent.profiles.map((entry) => entry.model))].map(
                    (value) => (
                      <option key={value} value={value}>
                        {modelLabel(value)}
                      </option>
                    ),
                  )}
                </select>
              </div>
            </div>
            <div className="data-panel data-scroll">
              {!history?.length ? (
                <p className="agents-empty">
                  {ops.history
                    ? "No matching runs."
                    : "Run history is loading or unavailable."}
                </p>
              ) : (
                <table
                  className="data-table agents-table"
                  aria-label="Agent run history"
                >
                  <thead>
                    <tr>
                      <th>Started</th>
                      <th>Model</th>
                      <th>Status</th>
                      <th>Results</th>
                      <th>Estimated cost</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((item) => (
                      <Fragment key={item.run_id}>
                        <tr
                          className={
                            item.run_id === run?.run_id ? "data-selected" : ""
                          }
                        >
                          <td>
                            <button
                              type="button"
                              className="data-name"
                              aria-label={`View run from ${date(item.started_at ?? item.queued_at)}`}
                              aria-pressed={item.run_id === run?.run_id}
                              aria-expanded={selectedRunId === item.run_id}
                              onClick={() =>
                                setSelectedRunId(
                                  selectedRunId === item.run_id
                                    ? null
                                    : item.run_id,
                                )
                              }
                            >
                              <time
                                dateTime={item.started_at ?? item.queued_at}
                              >
                                {shortDate(item.started_at ?? item.queued_at)}
                              </time>
                            </button>
                          </td>
                          <td>{modelLabel(item.model)}</td>
                          <td>
                            <RunStatus status={item.status} />
                          </td>
                          <td>
                            {number(item.completed_cases)}
                            {item.reused_cases > 0 && (
                              <small>{number(item.reused_cases)} reused</small>
                            )}
                          </td>
                          <td className="agents-numeric">
                            {money(item.estimated_cost_usd)}
                          </td>
                        </tr>
                        {selectedRunId === item.run_id && (
                          <tr className="agents-history-detail-row">
                            <td colSpan={5}>
                              <RunDetails
                                run={run?.run_id === item.run_id ? run : item}
                              />
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
            {(cursors.length > 0 || ops.history?.next_cursor) && (
              <div className="agents-actions">
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={!cursors.length}
                  onClick={() => setCursors(cursors.slice(0, -1))}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={!ops.history?.next_cursor}
                  onClick={() => {
                    if (ops.history?.next_cursor)
                      setCursors([...cursors, ops.history.next_cursor]);
                  }}
                >
                  Next
                </button>
              </div>
            )}
          </section>
        </>
      )}
    </section>
  );
}
