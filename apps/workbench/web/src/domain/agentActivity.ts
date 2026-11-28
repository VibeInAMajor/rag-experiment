import type { AgentEvent } from "../api/contracts";

type ActivityEntry = {
  event: AgentEvent;
  title: string;
  detail: string | null;
  checkpoints: AgentEvent[];
};

export type ActivityFilters = {
  operation: string;
  caseQuery: string;
  status: string;
  cache: string;
};

const labels: Record<AgentEvent["kind"], string> = {
  run_queued: "Run queued",
  run_started: "Run started",
  stage_changed: "Stage updated",
  call_pending: "Invocation pending",
  call_completed: "Invocation finished",
  case_completed: "Review finished",
  checkpoint_reused: "Saved result reused",
  run_finished: "Run finished",
};

const modes: Record<string, string> = {
  derive_reference: "Reference preparation",
  judge_evidence: "Evidence review",
  judge_context: "Context review",
  judge_answer: "Answer review",
  scoring: "Scoring and reporting",
};

const stages: Record<string, string> = {
  queued: "Waiting to start",
  admission: "Admission",
  provider: "Provider invocation",
  provider_response: "Provider response",
  output_validation: "Output validation",
  evidence_validation: "Evidence validation",
  finalizing: "Saving run results",
  scoring: "Scoring and reporting",
};

export function humanizeActivity(value: string) {
  return value
    .toLowerCase()
    .replaceAll("_", " ")
    .replace(/^./, (letter) => letter.toUpperCase());
}

export function activityStage(stage: string) {
  return stages[stage] ?? modes[stage] ?? humanizeActivity(stage);
}

export function activityOperation(event: AgentEvent) {
  const mode = event.mode ?? event.call?.mode;
  return mode ? (modes[mode] ?? humanizeActivity(mode)) : null;
}

export function activityCase(event: AgentEvent) {
  return event.case_id ?? event.call?.case_id ?? null;
}

export function isAgentActivity(event: AgentEvent) {
  return Boolean(
    event.call ||
    event.case_id ||
    event.mode ||
    [
      "call_pending",
      "call_completed",
      "case_completed",
      "checkpoint_reused",
    ].includes(event.kind),
  );
}

export function activitySummary(event: AgentEvent) {
  const identity = activityCase(event);
  const caseLabel =
    identity && /^(?:case-)?[a-f\d-]{16,}$/i.test(identity)
      ? "Scoped case"
      : identity;
  return [
    ...new Set(
      [
        caseLabel,
        event.language?.toUpperCase(),
        event.stage && event.kind !== "stage_changed"
          ? activityStage(event.stage)
          : null,
        event.call?.elapsed_ms == null
          ? null
          : `${event.call.elapsed_ms.toLocaleString()} ms`,
        event.call?.usage?.cached_read_tokens ? "Cache read" : null,
        event.call?.usage?.cached_write_tokens ? "Cache write" : null,
        event.diagnostic?.reason ?? event.reason,
      ].filter(Boolean),
    ),
  ].join(" · ");
}

export function activityStatus(event: AgentEvent) {
  if (event.status) return event.status;
  switch (event.kind) {
    case "call_pending":
      return "pending";
    case "checkpoint_reused":
      return "completed";
    case "run_queued":
      return "queued";
    case "run_started":
      return "running";
    default:
      return null;
  }
}

export function filterAgentActivity(
  events: AgentEvent[],
  { operation, caseQuery, status, cache }: ActivityFilters,
) {
  const query = caseQuery.trim().toLowerCase();
  return events.filter((event) => {
    const outcome = activityStatus(event);
    const usage = event.call?.usage;
    if (operation && activityOperation(event) !== operation) return false;
    if (query && !activityCase(event)?.toLowerCase().includes(query))
      return false;
    if (status === "attention") {
      if (
        !event.diagnostic?.reason &&
        !["failed", "blocked", "cancelled", "interrupted"].includes(
          outcome ?? "",
        )
      )
        return false;
    } else if (status && outcome !== status) {
      return false;
    }
    switch (cache) {
      case "reused":
        return event.kind === "checkpoint_reused";
      case "cache_hit":
        return (usage?.cached_read_tokens ?? 0) > 0;
      case "no_cache_hit":
        return usage?.cached_read_tokens === 0;
      case "cache_write":
        return (usage?.cached_write_tokens ?? 0) > 0;
      default:
        return true;
    }
  });
}

export function agentActivity(events: AgentEvent[]): ActivityEntry[] {
  const entries: ActivityEntry[] = [];
  let checkpoints: Set<string> | null = null;
  let checkpointGroup: string | null = null;
  for (const event of [...events].sort(
    (left, right) => left.sequence - right.sequence,
  )) {
    if (event.kind === "checkpoint_reused") {
      const group = JSON.stringify([
        event.run_id,
        event.status,
        event.reason,
        activityOperation(event),
      ]);
      if (checkpoints === null || checkpointGroup !== group) {
        checkpoints = new Set();
        checkpointGroup = group;
        entries.push({
          event,
          title: labels.checkpoint_reused,
          detail: null,
          checkpoints: [],
        });
      }
      checkpoints.add(event.case_id ?? String(event.sequence));
      const entry = entries[entries.length - 1];
      entry.title = `${checkpoints.size} saved ${checkpoints.size === 1 ? "result" : "results"} reused`;
      entry.event = event;
      entry.checkpoints.push(event);
      continue;
    }
    checkpoints = null;
    checkpointGroup = null;
    const operation = activityOperation(event);
    const status = activityStatus(event);
    const callTitle = event.replayed
      ? "Terminal record replayed"
      : event.kind === "stage_changed" && event.stage
        ? [operation, activityStage(event.stage)].filter(Boolean).join(" · ")
        : event.kind === "case_completed" && operation
          ? `${operation} result ${status ?? "saved"}`
          : operation && event.kind === "call_pending"
            ? `${operation} pending`
            : operation && event.kind === "call_completed" && status
              ? `${operation} ${status}`
              : labels[event.kind];
    const reason = event.diagnostic?.reason ?? event.reason;
    entries.push({
      event,
      title: callTitle,
      detail: reason ? humanizeActivity(reason) : null,
      checkpoints: [],
    });
  }
  return entries;
}
