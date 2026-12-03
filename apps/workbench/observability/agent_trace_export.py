"""Project canonical agent accounting to metadata-only, immutable OTLP spans."""

import json
import re
from collections.abc import Mapping
from contextlib import suppress
from datetime import UTC, datetime
from hashlib import sha256
from ipaddress import ip_address
from math import isfinite
from typing import Literal
from urllib.parse import urlsplit

import httpx

from apps.workbench.agents.journal import _decode
from apps.workbench.contracts.schemas import AgentCall, AgentEvent, AgentRunItem

_TRACE_METADATA = "langfuse.trace.metadata."
_OBSERVATION_METADATA = "langfuse.observation.metadata."
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MAX_BATCH_SPANS = 256
_MAX_BATCH_BYTES = 1024 * 1024
_MAX_RESPONSE_BYTES = 16 * 1024
_CACHE_FIELDS = (
    "schema_version",
    "policy_revision",
    "policy_fingerprint",
    "requested_layout",
    "layout_revision",
    "eligibility",
    "scope_hash",
    "key_hash",
    "prefix_tokens",
    "suffix_tokens",
    "estimate_method",
)
_MEASUREMENT_FIELDS = (
    "schema_version",
    "wire_bytes",
    "estimated_input_tokens",
    "token_estimate_method",
    "estimates_additive",
    "billable",
    *(
        f"{component}_{unit}"
        for component in ("instructions", "schema", "input", "reference", "candidate", "context", "answer", "control")
        for unit in ("bytes", "tokens")
    ),
)
_QUOTA_FIELDS = (
    "schema_version",
    "source",
    "request_limit",
    "request_remaining",
    "token_limit",
    "token_remaining",
    "reset_requests_seconds",
    "reset_tokens_seconds",
    "retry_after_seconds",
)
_ACCOUNTING_FIELDS = (
    "schema_version",
    "policy_revision",
    "tariff_fingerprint",
    "currency",
    "regional_allowance",
    "cost_is_invoice",
    "estimated_without_cache_usd",
    "estimated_net_savings_usd",
    "savings_basis",
    "unknown_reason",
)
_QUEUE_ACK_FIELDS = frozenset(
    {
        "name",
        "data",
        "opts",
        "id",
        "progress",
        "returnvalue",
        "stacktrace",
        "priority",
        "attemptsStarted",
        "attemptsMade",
        "stalledCounter",
        "timestamp",
        "queueQualifiedName",
    }
)


class AgentTraceExportFailure(Exception):
    """A bounded safe failure code without collector URLs, credentials or response text."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _digest(*parts: str) -> str:
    return sha256(json.dumps(parts, separators=(",", ":")).encode("utf-8")).hexdigest()


def _nanoseconds(timestamp: str) -> int:
    delta = datetime.fromisoformat(timestamp) - _EPOCH
    value = ((delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds) * 1000
    if not 0 <= value <= 2**64 - 1:
        raise AgentTraceExportFailure("INVALID_TRACE_TIMELINE")
    return value


def _attribute(key: str, value: str | int | float | bool) -> dict[str, object]:
    if isinstance(value, bool):
        encoded: dict[str, object] = {"boolValue": value}
    elif isinstance(value, int):
        encoded = {"intValue": str(value)}
    elif isinstance(value, float):
        encoded = {"doubleValue": value}
    else:
        encoded = {"stringValue": value}
    return {"key": key, "value": encoded}


def _metadata(values: Mapping[str, str | int | float | bool | None], *, prefix: str) -> list[dict[str, object]]:
    return [_attribute(prefix + key, value) for key, value in values.items() if value is not None]


def _trace_attributes(item: AgentRunItem) -> list[dict[str, object]]:
    # Schema-checked opaque strings can still contain private text; never export them verbatim.
    identity = {
        "run_id": item.run_id,
        "agent_id": item.agent_id,
        "profile_id": item.profile_id,
        "model": item.model,
        "provider": item.provider,
        "runtime_revision": item.runtime_revision,
        "prompt_revision": item.prompt_revision,
        "schema_revision": item.schema_revision,
        "cache_mode": item.cache_mode,
        "selection_revision": item.selection_revision,
    }
    hashed: dict[str, str | int | bool | None] = {
        f"{key}_hash": _digest(key, value) for key, value in identity.items() if value is not None
    }
    hashed.update({"origin": item.origin, "schema_version": 1})
    return [
        _attribute("langfuse.trace.name", "run-agent"),
        _attribute("langfuse.trace.public", False),
        *_metadata(hashed, prefix=_TRACE_METADATA),
    ]


def _span(
    item: AgentRunItem,
    *,
    identity: str,
    name: str,
    observation_type: Literal["agent", "generation", "event"],
    started: int,
    finished: int,
    status: str | None,
    metadata: Mapping[str, str | int | float | bool | None],
    root: bool = False,
) -> dict[str, object]:
    if started > finished:
        raise AgentTraceExportFailure("INVALID_TRACE_TIMELINE")
    result: dict[str, object] = {
        "traceId": _digest("agent-trace/v1", item.run_id)[:32],
        "spanId": _digest("agent-span/v1", item.run_id, identity)[:16],
        "name": name,
        "kind": 1,
        "startTimeUnixNano": str(started),
        "endTimeUnixNano": str(finished),
        "attributes": [
            *_trace_attributes(item),
            _attribute("langfuse.observation.type", observation_type),
            *_metadata(metadata, prefix=_OBSERVATION_METADATA),
        ],
        "status": {"code": 0 if status is None else 1 if status == "completed" else 2},
    }
    if not root:
        result["parentSpanId"] = _digest("agent-span/v1", item.run_id, "root")[:16]
    return result


def _event_metadata(event: AgentEvent) -> dict[str, str | int | float | bool | None]:
    values: dict[str, str | int | float | bool | None] = {
        "kind": event.kind,
        "sequence": event.sequence,
        "status": event.status,
        "stage": event.stage,
        "reason": event.reason,
        "mode": event.mode,
        "language": event.language,
        "replayed": event.replayed,
    }
    for key, value in (("case_id", event.case_id), ("call_id", event.call_id)):
        if value is not None:
            values[f"{key}_hash"] = _digest(key, value)
    if event.diagnostic is not None:
        values.update({f"diagnostic_{key}": value for key, value in event.diagnostic.model_dump().items()})
    return values


def _call_metadata(call: AgentCall) -> dict[str, str | int | float | bool | None]:
    metadata: dict[str, str | int | float | bool | None] = {
        "call_id_hash": _digest("call_id", call.call_id),
        "case_id_hash": _digest("case_id", call.case_id),
        "requests": call.requests,
        "elapsed_ms": call.elapsed_ms,
        "duration_known": call.elapsed_ms is not None,
        "estimated_cost_usd": call.estimated_cost_usd,
        "estimated_cost_kind": call.estimated_cost_kind,
        "cache_layout_revision": call.cache_layout_revision,
        "wire_request_bytes": call.wire_request_bytes,
        "estimated_cache_prefix_tokens": call.estimated_cache_prefix_tokens,
    }
    if call.accounting_rejection is not None:
        metadata["accounting_rejection"] = call.accounting_rejection
    if call.actual_model is not None:
        metadata["actual_model_hash"] = _digest("model", call.actual_model)
    if call.provider_request_id is not None:
        metadata["provider_request_id_hash"] = _digest("provider_request_id", call.provider_request_id)
    if call.usage is not None:
        metadata.update({f"usage_{key}": value for key, value in call.usage.model_dump().items()})
    for name, observation, allowed in (
        ("cache", call.cache, _CACHE_FIELDS),
        ("input_measurement", call.input_measurement, _MEASUREMENT_FIELDS),
        ("quota", call.quota, _QUOTA_FIELDS),
        ("accounting", call.accounting, _ACCOUNTING_FIELDS),
    ):
        if observation is None:
            continue
        values = observation.model_dump(mode="json", exclude_none=True)
        for key in allowed:
            value = values.get(key)
            if value is not None:
                metadata[f"{name}_{key}"] = value
    if call.accounting is not None:
        metadata["accounting_pricing_version_hash"] = _digest("pricing_version", call.accounting.pricing_version)
    # Deliberately omit model/usage/cost semantic attributes: Langfuse must not infer a
    # second price or turn unknown/conservative local accounting into a known charge.
    return metadata


def project_agent_trace(item: AgentRunItem, events: tuple[AgentEvent, ...]) -> list[dict[str, object]]:
    """
    Return complete OTLP spans for one terminal, canonically projected journal run.

    Consume the existing operations projection, not raw disk events: that owner validates
    usage, cost eligibility and duplicate physical calls. Active runs stay in the local UI
    until their durable terminal event makes immutable export possible. Arbitrary identity
    strings are hashed; usage and exact decimal estimates remain metadata, never a second
    billing source. No prompts, outputs, source bytes, reasoning or tariff URLs are emitted.
    """
    if item.finished_at is None:
        return []
    if not events or events[-1].kind != "run_finished" or any(event.run_id != item.run_id for event in events):
        raise AgentTraceExportFailure("INVALID_TRACE_RUN")
    spans = [
        _span(
            item,
            identity="root",
            name="run-agent",
            observation_type="agent",
            started=_nanoseconds(item.queued_at),
            finished=_nanoseconds(item.finished_at),
            status=item.status,
            metadata={
                "status": item.status,
                "physical_requests": item.physical_requests,
                "completed_cases": item.completed_cases,
                "failed_cases": item.failed_cases,
                "blocked_cases": item.blocked_cases,
                "unknown_cases": item.unknown_cases,
                "reused_cases": item.reused_cases,
                "usage_known_calls": item.usage_coverage.known_calls,
                "usage_total_calls": item.usage_coverage.total_calls,
                "cost_known_calls": item.cost_coverage.known_calls,
                "cost_total_calls": item.cost_coverage.total_calls,
            },
            root=True,
        )
    ]
    spans.extend(_project_agent_events(item, events))
    return spans


def project_closed_agent_trace(item: AgentRunItem, events: tuple[AgentEvent, ...]) -> list[dict[str, object]]:
    """Project immutable closed observations now, appending the root only after durable completion."""
    if not events or any(event.run_id != item.run_id for event in events):
        raise AgentTraceExportFailure("INVALID_TRACE_RUN")
    spans = _project_agent_events(item, events)
    if item.finished_at is not None:
        spans.append(project_agent_trace(item, events)[0])
    return spans


def _project_agent_events(item: AgentRunItem, events: tuple[AgentEvent, ...]) -> list[dict[str, object]]:
    spans: list[dict[str, object]] = []
    seen_calls: set[str] = set()
    for event in events:
        if event.kind in {"run_queued", "run_started", "run_finished", "call_pending"}:
            continue
        metadata = _event_metadata(event)
        finished = _nanoseconds(event.timestamp)
        call = event.call
        physical = event.kind == "call_completed" and call is not None and call.requests == 1 and not event.replayed
        if physical and call is not None:
            if call.call_id in seen_calls:
                continue
            seen_calls.add(call.call_id)
            metadata.update(_call_metadata(call))
            started = finished - (call.elapsed_ms or 0) * 1_000_000
            if started < 0:
                raise AgentTraceExportFailure("INVALID_TRACE_TIMELINE")
            spans.append(
                _span(
                    item,
                    identity=f"call:{call.call_id}",
                    name="call-agent-provider",
                    observation_type="generation",
                    started=started,
                    finished=finished,
                    status=event.status,
                    metadata=metadata,
                )
            )
        else:
            if call is not None:
                metadata["call_id_hash"] = _digest("call_id", call.call_id)
                metadata["case_id_hash"] = _digest("case_id", call.case_id)
                metadata["requests"] = call.requests
            spans.append(
                _span(
                    item,
                    identity=f"event:{event.sequence}",
                    name=event.kind.replace("_", "-"),
                    observation_type="event",
                    started=finished,
                    finished=finished,
                    status=event.status,
                    metadata=metadata,
                )
            )
    return spans


def _collector_url(base_url: str) -> str:
    try:
        parsed = urlsplit(base_url)
        hostname = parsed.hostname
        loopback = hostname == "localhost"
        if hostname is not None and not loopback:
            with suppress(ValueError):
                loopback = ip_address(hostname).is_loopback
        invalid = (
            hostname is None
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.path not in {"", "/"}
            or parsed.scheme not in {"http", "https"}
            or parsed.scheme == "http"
            and not loopback
            or parsed.port == 0
        )
    except ValueError:
        raise AgentTraceExportFailure("INVALID_TRACE_COLLECTOR") from None
    if invalid:
        raise AgentTraceExportFailure("INVALID_TRACE_COLLECTOR")
    return base_url.rstrip("/") + "/api/public/otel/v1/traces"


def _queued_langfuse_ack(value: dict[str, object], *, public_key: str) -> bool:
    # Langfuse v4.59.0 returns its newly queued BullMQ job rather than ExportTraceServiceResponse:
    # web/src/server/otel/processOtelIngestion.ts and shared/server/otel/OtelIngestionProcessor.ts.
    # Validate only the known queue receipt. Never retain or log its credential-bearing payload.
    if set(value) not in (_QUEUE_ACK_FIELDS, _QUEUE_ACK_FIELDS | {"delay"}):
        return False
    if (
        value["name"] != "otel-ingestion-job"
        or value["returnvalue"] is not None
        or value["stacktrace"] is not None
        or not isinstance(value["id"], str)
        or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value["id"]) is None
        or not isinstance(value["opts"], dict)
        or len(value["opts"]) > 32
        or not isinstance(value["queueQualifiedName"], str)
        or re.fullmatch(r"[^\r\n]{1,200}:otel-ingestion-queue(?:-[0-9]{1,4})?", value["queueQualifiedName"]) is None
        or type(value["timestamp"]) is not int
        or not 0 < value["timestamp"] <= 2**53 - 1
    ):
        return False
    if any(
        type(value.get(key, 0)) is not int or value.get(key, 0) != 0
        for key in ("progress", "priority", "attemptsStarted", "attemptsMade", "stalledCounter", "delay")
    ):
        return False
    data = value["data"]
    if not isinstance(data, dict) or set(data) != {"id", "timestamp", "name", "payload"}:
        return False
    if (
        data["name"] != "otel-ingestion-job"
        or not isinstance(data["id"], str)
        or re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", data["id"]) is None
        or not isinstance(data["timestamp"], str)
        or len(data["timestamp"]) > 40
    ):
        return False
    try:
        timestamp = datetime.fromisoformat(data["timestamp"])
    except ValueError:
        return False
    return timestamp.utcoffset() == _EPOCH.utcoffset() and _queued_langfuse_payload(
        data["payload"], public_key=public_key
    )


def _queued_langfuse_payload(payload: object, *, public_key: str) -> bool:
    if not isinstance(payload, dict) or set(payload) != {
        "data",
        "authCheck",
        "sdkName",
        "sdkVersion",
        "ingestionVersion",
    }:
        return False
    if payload["ingestionVersion"] != "4" or any(
        not isinstance(payload[key], str) or len(payload[key]) > 128 for key in ("sdkName", "sdkVersion")
    ):
        return False
    receipt = payload["data"]
    auth = payload["authCheck"]
    if (
        not isinstance(receipt, dict)
        or set(receipt) != {"fileKey", "publicKey"}
        or receipt["publicKey"] != public_key
        or not isinstance(receipt["fileKey"], str)
        or not 1 <= len(receipt["fileKey"]) <= 2048
        or not isinstance(auth, dict)
        or set(auth) != {"validKey", "scope"}
        or auth["validKey"] is not True
    ):
        return False
    scope = auth["scope"]
    if not isinstance(scope, dict) or set(scope) not in (
        {"projectId", "accessLevel"},
        {"projectId", "accessLevel", "orgId"},
    ):
        return False
    return (
        scope["accessLevel"] == "project"
        and all(isinstance(scope[key], str) and 1 <= len(scope[key]) <= 128 for key in scope if key != "accessLevel")
        and f"otel/{scope['projectId']}/" in receipt["fileKey"]
        and receipt["fileKey"].endswith(".json")
    )


class LangfuseTraceSink:
    """
    Send bounded immutable OTLP/HTTP JSON batches to an explicitly selected collector.

    The independent mirror worker owns scheduling and durable progress; this transport
    performs no retry, SDK initialization, automatic instrumentation or model invocation.
    """

    def __init__(
        self,
        *,
        base_url: str,
        public_key: str,
        secret_key: str,
        timeout_seconds: float = 5.0,
        transport: httpx.BaseTransport | None = None,
        service_name: Literal["workbench-agent-journal", "workbench-runtime"] = "workbench-agent-journal",
    ) -> None:
        self._url = _collector_url(base_url)
        self._service_name = service_name
        self._public_key = public_key
        if (
            not public_key
            or not secret_key
            or not isfinite(timeout_seconds)
            or not 0 < timeout_seconds <= 30
            or service_name not in {"workbench-agent-journal", "workbench-runtime"}
        ):
            raise AgentTraceExportFailure("INVALID_TRACE_CONFIGURATION")
        self._client = httpx.Client(
            auth=httpx.BasicAuth(username=public_key, password=secret_key),
            timeout=httpx.Timeout(timeout=timeout_seconds),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    def send(self, spans: list[dict[str, object]]) -> None:
        """
        Export one bounded batch, distinguishing retryable outage from uncertain acceptance.

        A partial response must not be retried automatically: accepted spans cannot safely
        be sent again to Langfuse v4. The worker freezes permanent or ambiguous responses
        for operator investigation without marking their cursor as acknowledged.
        """
        if not spans:
            return
        if len(spans) > _MAX_BATCH_SPANS:
            raise AgentTraceExportFailure("TRACE_BATCH_LIMIT")
        body = {
            "resourceSpans": [
                {
                    "resource": {"attributes": [_attribute("service.name", self._service_name)]},
                    "scopeSpans": [
                        {
                            "scope": {
                                "name": (
                                    "workbench.agent-journal"
                                    if self._service_name == "workbench-agent-journal"
                                    else "workbench.runtime"
                                ),
                                "version": "1",
                            },
                            "spans": spans,
                        }
                    ],
                }
            ]
        }
        try:
            encoded = json.dumps(body, separators=(",", ":"), allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, RecursionError):
            raise AgentTraceExportFailure("INVALID_TRACE_BATCH") from None
        if len(encoded) > _MAX_BATCH_BYTES:
            raise AgentTraceExportFailure("TRACE_BATCH_LIMIT")
        try:
            with self._client.stream(
                method="POST",
                url=self._url,
                content=encoded,
                headers={"Content-Type": "application/json", "x-langfuse-ingestion-version": "4"},
            ) as response:
                if response.status_code in {429, 502, 503, 504}:
                    raise AgentTraceExportFailure("TRACE_COLLECTOR_UNAVAILABLE")
                if response.status_code == 207:
                    raise AgentTraceExportFailure("TRACE_PARTIAL_ACCEPTANCE")
                if response.status_code != 200:
                    raise AgentTraceExportFailure("TRACE_COLLECTOR_REJECTED")
                raw = bytearray()
                for chunk in response.iter_bytes(chunk_size=_MAX_RESPONSE_BYTES + 1):
                    raw.extend(chunk)
                    if len(raw) > _MAX_RESPONSE_BYTES:
                        raise AgentTraceExportFailure("INVALID_TRACE_RESPONSE")
        except (httpx.HTTPError, httpx.InvalidURL):
            raise AgentTraceExportFailure("TRACE_COLLECTOR_UNAVAILABLE") from None
        try:
            result = _decode(bytes(raw)) if raw else {}
        except (ValueError, RecursionError):
            raise AgentTraceExportFailure("INVALID_TRACE_RESPONSE") from None
        if not isinstance(result, dict):
            raise AgentTraceExportFailure("INVALID_TRACE_RESPONSE")
        if _queued_langfuse_ack(result, public_key=self._public_key):
            return
        if set(result) - {"partialSuccess"}:
            raise AgentTraceExportFailure("INVALID_TRACE_RESPONSE")
        partial = result.get("partialSuccess")
        if partial is not None and (not isinstance(partial, dict) or set(partial) - {"rejectedSpans", "errorMessage"}):
            raise AgentTraceExportFailure("INVALID_TRACE_RESPONSE")
        if isinstance(partial, dict):
            rejected = partial.get("rejectedSpans", "0")
            if (
                type(rejected) not in {int, str}
                or not str(rejected).isascii()
                or not str(rejected).isdecimal()
                or not isinstance(partial.get("errorMessage", ""), str)
            ):
                raise AgentTraceExportFailure("INVALID_TRACE_RESPONSE")
            if partial:
                raise AgentTraceExportFailure("TRACE_PARTIAL_ACCEPTANCE")

    def close(self) -> None:
        """Release HTTP resources without changing local journal or accounting state."""
        self._client.close()
