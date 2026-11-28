import { Fragment, useCallback, useState } from "react";
import { CircleAlert, RefreshCw } from "lucide-react";
import {
  agentRunStatuses,
  type AgentOperationsAgent,
  type AgentProfile,
  type AgentRun,
  type AgentRunStatus,
} from "../api/contracts";
import { activityStage } from "../domain/agentActivity";
import { useAgentOperations } from "../hooks/useAgentOperations";
import { AgentEventStream } from "../components/AgentEventStream";
import { AgentRunSpend } from "../components/AgentRunSpend";
import {
  date,
  modelLabel,
  money,
  number,
  shortDate,
  time,
  title,
} from "../domain/agentOperationsDisplay";
import "./agents.css";

const reasoningOrder = new Map(
  ["none", "minimal", "low", "medium", "high", "xhigh", "max"].map(
    (effort, index) => [effort, index],
  ),
);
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
  const lastEvent = run.last_event_at ?? run.finished_at;
  return (
    <div
      className="agents-history-details"
      role="region"
      aria-label="Run details"
    >
      {run.actual_models.some((model) => model !== run.model) && (
        <p className="agents-alert" role="status">
          <CircleAlert size={16} />
          The responding model differs from the selected model.
        </p>
      )}
      <dl className="agents-facts">
        <div>
          <dt>Requested model</dt>
          <dd>{modelLabel(run.model)}</dd>
        </div>
        <div>
          <dt>Responding model</dt>
          <dd>
            {run.actual_models.length
              ? run.actual_models.map(modelLabel).join(", ")
              : "Not reported"}
          </dd>
        </div>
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
              <div className="agents-activity-workspace">
                <AgentEventStream
                  key={run.run_id}
                  run={run}
                  events={
                    ops.timeline?.run.run_id === run.run_id
                      ? ops.timeline.events
                      : []
                  }
                  operations={ops}
                />
                <AgentRunSpend run={run} />
              </div>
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
