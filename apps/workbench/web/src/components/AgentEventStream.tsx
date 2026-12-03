import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import {
  agentRunStatuses,
  type AgentEvent,
  type AgentRun,
} from "../api/contracts";
import {
  activityCase,
  activityOperation,
  activityStage,
  activityStatus,
  activitySummary,
  agentActivity,
  filterAgentActivity,
  humanizeActivity,
  isAgentActivity,
} from "../domain/agentActivity";
import {
  date,
  money,
  number,
  time,
  title,
} from "../domain/agentOperationsDisplay";
import type { useAgentOperations } from "../hooks/useAgentOperations";
import { AgentCallDiagnostics } from "./AgentCallDiagnostics";
function EventTime({ timestamp }: { timestamp: string }) {
  return (
    <time dateTime={timestamp} title={date(timestamp)}>
      {time(timestamp)}
    </time>
  );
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

function EventFacts({ event }: { event: AgentEvent }) {
  const { call, diagnostic, semantic } = event;
  const facts: [string, ReactNode][] = [
    ["Language", event.language?.toUpperCase()],
    ["Provider request ID", call?.provider_request_id],
    ["Physical requests", call?.requests],
    [
      "Elapsed",
      call?.elapsed_ms == null ? null : `${number(call.elapsed_ms)} ms`,
    ],
    ["Input tokens", call?.usage?.input_tokens],
    ["Output tokens", call?.usage?.output_tokens],
    ["Cache read tokens", call?.usage?.cached_read_tokens],
    ["Cache write tokens", call?.usage?.cached_write_tokens],
    ["Ordinary input tokens", call?.usage?.ordinary_input_tokens],
    ["Reasoning tokens (in output)", call?.usage?.reasoning_tokens],
    ["Total tokens", call?.usage?.total_tokens],
    [
      "Estimated cache savings",
      call?.accounting?.estimated_net_savings_usd == null
        ? null
        : money(call.accounting.estimated_net_savings_usd),
    ],
    [
      "Request reserve",
      call?.reserve_usd == null ? null : money(call.reserve_usd),
    ],
    ["Cache layout", call?.cache_layout_revision],
    [
      "Request bytes on wire",
      call?.wire_request_bytes == null ? null : number(call.wire_request_bytes),
    ],
    [
      "Estimated reusable prefix tokens",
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
      <AgentCallDiagnostics call={call} />
    </div>
  );
}

export function AgentEventStream({
  run,
  events,
  operations,
}: {
  run: AgentRun;
  events: AgentEvent[];
  operations: ReturnType<typeof useAgentOperations>;
}) {
  const [filter, setFilter] = useState("All");
  const [caseQuery, setCaseQuery] = useState("");
  const [operation, setOperation] = useState("");
  const [status, setStatus] = useState("");
  const [cache, setCache] = useState("");
  const [expanded, setExpanded] = useState<number | null>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const choices = [
    ...new Set(events.map(activityOperation).filter((mode) => mode != null)),
  ].sort();
  const matching = filterAgentActivity(events, {
    operation,
    caseQuery,
    status,
    cache,
  }).filter((event) => {
    if (filter === "Agent") return isAgentActivity(event);
    if (filter === "System") return !isAgentActivity(event);
    if (filter === "Errors")
      return (
        filterAgentActivity([event], {
          operation: "",
          caseQuery: "",
          cache: "",
          status: "attention",
        }).length > 0
      );
    return true;
  });
  const entries = agentActivity(matching);
  const first = events[0]?.sequence;
  const last = events.at(-1)?.sequence;
  const lastVisible = entries.at(-1)?.event.sequence;
  useEffect(() => {
    if (operations.following && scroll.current)
      scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [
    lastVisible,
    operations.following,
    filter,
    caseQuery,
    operation,
    status,
    cache,
  ]);
  const connected = operations.connection === "connected";
  return (
    <section
      className="data-panel agents-stream"
      aria-labelledby="agent-stream-title"
    >
      <header className="agents-stream-heading">
        <div className="agents-stream-title">
          <h3 id="agent-stream-title">Event stream</h3>
          <span>{number(run.last_sequence)} events</span>
        </div>
        <div className="agents-stream-controls">
          <span className="agents-stream-connection">
            {connected ? "Connected" : "Last observation"}
          </span>
          <div
            className="agents-event-filters"
            role="group"
            aria-label="Event filters"
          >
            {["All", "Agent", "System", "Errors"].map((value) => (
              <button
                className="button button-secondary"
                key={value}
                type="button"
                aria-pressed={filter === value}
                onClick={() => setFilter(value)}
              >
                {value}
              </button>
            ))}
          </div>
          <button
            className="button button-secondary"
            type="button"
            aria-pressed={operations.following}
            onClick={
              operations.following
                ? operations.pauseActivity
                : operations.followActivity
            }
          >
            Tail: {operations.following ? "on" : "off"}
          </button>
        </div>
      </header>
      <details className="agents-stream-search">
        <summary>
          Filters{(caseQuery || operation || status || cache) && " · active"}
        </summary>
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
      </details>
      {operations.activityError && (
        <p className="agents-alert" role="status">
          {operations.activityError}
        </p>
      )}
      <div
        ref={scroll}
        className="agents-event-scroll"
        tabIndex={0}
        role="region"
        aria-label="Run activity"
        onWheel={(event) => {
          if (event.deltaY < 0 && operations.following)
            operations.pauseActivity();
        }}
        onPointerDown={(event) => {
          if (event.target === event.currentTarget && operations.following)
            operations.pauseActivity();
        }}
        onTouchMove={() => {
          if (operations.following) operations.pauseActivity();
        }}
        onKeyDown={(event) => {
          if (
            ["ArrowUp", "PageUp", "Home"].includes(event.key) &&
            operations.following
          )
            operations.pauseActivity();
        }}
      >
        {!entries.length ? (
          <p className="agents-empty">
            {events.length
              ? "No matching activity on this page."
              : "No activity recorded for this run."}
          </p>
        ) : (
          <ol className="agents-events" aria-label="Chronological events">
            {entries.map(({ event, title: label, checkpoints }) => {
              const key = checkpoints[0]?.sequence ?? event.sequence;
              const open = expanded === key;
              const group = checkpoints.length > 1;
              const outcome = activityStatus(event);
              const tone =
                ["failed", "blocked", "cancelled", "interrupted"].includes(
                  outcome ?? "",
                ) || event.diagnostic?.reason
                  ? "error"
                  : outcome === "pending" || outcome === "running"
                    ? "running"
                    : outcome === "completed"
                      ? "success"
                      : "neutral";
              return (
                <li
                  key={key}
                  className="agents-event"
                  data-event-sequence={event.sequence}
                  data-tone={tone}
                >
                  <button
                    type="button"
                    className="agents-event-expand"
                    aria-expanded={open}
                    onClick={() => {
                      if (operations.following) operations.pauseActivity();
                      setExpanded(open ? null : key);
                    }}
                  >
                    <span className="agents-event-sequence">
                      {group
                        ? `${number(key)}–${number(event.sequence)}`
                        : number(event.sequence)}
                    </span>
                    <span className="agents-event-time">
                      <EventTime timestamp={event.timestamp} />
                    </span>
                    <span className="agents-event-copy">
                      <strong
                        className={
                          tone === "neutral" ? undefined : `status ${tone}`
                        }
                      >
                        {label}
                      </strong>
                      <span>
                        {group
                          ? [
                              activityOperation(event),
                              "Saved checkpoints · no new requests",
                            ]
                              .filter(Boolean)
                              .join(" · ")
                          : activitySummary(event)}
                      </span>
                    </span>
                    <ChevronRight aria-hidden="true" size={14} />
                  </button>
                  {open && (
                    <div className="agents-event-expanded">
                      {group ? (
                        <ul
                          className="agents-checkpoints"
                          aria-label="Saved checkpoint events"
                        >
                          {checkpoints.map((checkpoint) => (
                            <li key={checkpoint.sequence}>
                              <details>
                                <summary>
                                  <EventTime timestamp={checkpoint.timestamp} />{" "}
                                  {activityCase(checkpoint) ??
                                    `Event ${checkpoint.sequence}`}
                                  {checkpoint.language &&
                                    ` · ${checkpoint.language.toUpperCase()}`}
                                </summary>
                                <EventFacts event={checkpoint} />
                              </details>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <>
                          {activityCase(event) && (
                            <button
                              className="button button-secondary"
                              type="button"
                              onClick={() =>
                                setCaseQuery(activityCase(event) ?? "")
                              }
                            >
                              Show case events
                            </button>
                          )}
                          <EventFacts event={event} />
                        </>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        )}
      </div>
      <footer className="agents-activity-range">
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
              !operations.hasOlderActivity || operations.activityLoading
            }
            onClick={operations.showOlderActivity}
          >
            Older events
          </button>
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
        </div>
      </footer>
    </section>
  );
}
