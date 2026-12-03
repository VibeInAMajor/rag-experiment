"""Bounded metadata-only application traces, independent of optional collectors."""

import asyncio
import json
import re
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from hashlib import sha256
from math import isfinite
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
from time import monotonic
from typing import Literal, Protocol, get_args
from uuid import uuid4

from apps.workbench.contracts.schemas import AgentCall
from apps.workbench.observability.decisions import StageDecision
from apps.workbench.observability.provider_usage import ProviderUsageObservation

StageName = Literal[
    "http_request",
    "search",
    "sql",
    "haystack_pipeline",
    "lexical_retrieval",
    "query_embedding",
    "vector_retrieval",
    "source_parse",
    "source_chunk",
    "embedding_reserve",
    "embedding_provider",
    "embedding_finish",
    "vector_upsert",
    "queue_job",
    "source_publish",
    "evidence_lookup",
    "query_analysis",
    "candidate_fusion",
    "context_selection",
    "answer_generation",
]
StageStatus = Literal["ok", "error", "cancelled"]
RetrievalStrategy = Literal["postgres_fts", "exact_dense"]
RetrievalReason = Literal[
    "returned_candidates_complete",
    "returned_by_rank",
    "candidate_limit",
    "invalid_diagnostic_metadata",
    "diagnostic_unavailable",
]
RetrievalScore = Literal["postgres_ts_rank_cd", "cosine_distance"]
StageError = Literal[
    "TIMEOUT",
    "CANCELLED",
    "UNAVAILABLE",
    "INVALID_REQUEST",
    "DENIED",
    "INCOMPLETE",
    "INTERNAL_ERROR",
    "RATE_LIMITED",
    "CAPACITY_BUSY",
    "NOT_QUALIFIED",
    "IDENTITY_MISMATCH",
    "TOKENIZER_MISMATCH",
    "INVALID_DIMENSION",
    "INVALID_RESPONSE",
    "REQUEST_TOO_LARGE",
    "MODEL_UNAVAILABLE",
]
_STAGES = frozenset(get_args(StageName))
_ERRORS: dict[str, StageError] = {value: value for value in get_args(StageError)}
_HEX_ID = re.compile(r"[a-f0-9]{32}")
_HASH = re.compile(r"[a-f0-9]{64}")
_MAX_COUNT = 2**53 - 1
_DEFAULT: "TraceRecorder | None" = None
_DEFAULT_LOCK = Lock()
_RETRIEVAL_STRATEGIES = frozenset(get_args(RetrievalStrategy))
_RETRIEVAL_REASONS = frozenset(get_args(RetrievalReason))
_RETRIEVAL_SCORES = frozenset(get_args(RetrievalScore))


def _hash(value: str) -> str:
    return sha256(value.encode("utf-8", errors="replace")).hexdigest()


def _identity(value: str | int | None) -> str | None:
    return _hash(str(value)) if value is not None else None


def _trace_id(value: str | None) -> str:
    if value is None:
        return uuid4().hex
    return value if _HEX_ID.fullmatch(value) else _hash(value)[:32]


@dataclass(frozen=True)
class TraceContext:
    """Inherited metadata contains safe opaque identities, never private source values."""

    trace_id: str
    span_id: str | None = None
    workspace_hash: str | None = None
    run_id: str | None = None
    job_id: str | None = None
    profile_id_hash: str | None = None
    profile_revision_hash: str | None = None
    index_generation_hash: str | None = None
    model_revision_hash: str | None = None


@dataclass(frozen=True)
class StageEvent:
    """Versioned completed stage with an explicit finite taxonomy and no free-text fields."""

    trace_id: str
    span_id: str
    parent_span_id: str | None
    stage: StageName
    status: StageStatus
    started_at: str
    finished_at: str
    duration_ms: float
    workspace_hash: str | None = None
    run_id: str | None = None
    job_id: str | None = None
    profile_id_hash: str | None = None
    profile_revision_hash: str | None = None
    index_generation_hash: str | None = None
    model_revision_hash: str | None = None
    error_code: StageError | None = None
    chunk_count: int | None = None
    token_count: int | None = None
    reserved_tokens: int | None = None
    token_provenance: Literal["provider_reported", "tokenizer_counted_proxy", "unknown"] | None = None
    schema_version: Literal[1] = 1
    retrieval_strategy: RetrievalStrategy | None = None
    retrieval_filter: Literal["workspace_active_version"] | None = None
    retrieval_reason: RetrievalReason | None = None
    requested_top_k: int | None = None
    candidate_id_hash: str | None = None
    candidate_rank_original: int | None = None
    candidate_rank_returned: int | None = None
    candidate_score: float | None = None
    candidate_score_type: RetrievalScore | None = None
    decision: StageDecision | None = None
    provider_response_hash: str | None = None
    provider_usage: ProviderUsageObservation | None = None
    provider_usage_status: Literal["observed", "unavailable"] | None = None

    def __post_init__(self) -> None:
        if (
            self.stage not in _STAGES
            or self.status not in {"ok", "error", "cancelled"}
            or self.error_code is not None
            and self.error_code not in _ERRORS
            or not isfinite(self.duration_ms)
            or self.duration_ms < 0
            or type(self.schema_version) is not int
            or self.schema_version != 1
        ):
            raise ValueError("Invalid stage telemetry")
        if self.decision is not None and not isinstance(self.decision, StageDecision):
            raise ValueError("Invalid structured stage decision")
        if self.decision is not None and self.decision.stage != self.stage:
            raise ValueError("Structured decision belongs to another stage")
        if (
            self.provider_usage is not None
            and not isinstance(self.provider_usage, ProviderUsageObservation)
            or self.provider_usage_status not in {None, "observed", "unavailable"}
            or self.provider_usage_status is not None
            and self.stage != "answer_generation"
            or (self.provider_usage is not None) != (self.provider_usage_status == "observed")
        ):
            raise ValueError("Invalid physical generation usage observation")
        for value in (self.trace_id, self.span_id, self.parent_span_id):
            if value is not None and _HEX_ID.fullmatch(value) is None:
                raise ValueError("Telemetry requires opaque trace identifiers")
        for value in (
            self.workspace_hash,
            self.run_id,
            self.job_id,
            self.profile_id_hash,
            self.profile_revision_hash,
            self.index_generation_hash,
            self.model_revision_hash,
            self.candidate_id_hash,
            self.provider_response_hash,
        ):
            if value is not None and _HASH.fullmatch(value) is None:
                raise ValueError("Telemetry requires hashed context")
        for count in (self.chunk_count, self.token_count, self.reserved_tokens):
            if count is not None and (type(count) is not int or not 0 <= count <= _MAX_COUNT):
                raise ValueError("Telemetry count exceeds its bound")
        if self.token_provenance not in {None, "provider_reported", "tokenizer_counted_proxy", "unknown"}:
            raise ValueError("Invalid token evidence provenance")
        if (
            self.retrieval_strategy is not None
            and self.retrieval_strategy not in _RETRIEVAL_STRATEGIES
            or self.retrieval_reason is not None
            and self.retrieval_reason not in _RETRIEVAL_REASONS
            or self.retrieval_filter not in {None, "workspace_active_version"}
            or self.candidate_score_type is not None
            and self.candidate_score_type not in _RETRIEVAL_SCORES
        ):
            raise ValueError("Invalid retrieval diagnostic category")
        for rank in (self.requested_top_k, self.candidate_rank_original, self.candidate_rank_returned):
            if rank is not None and (type(rank) is not int or not 1 <= rank <= 50):
                raise ValueError("Retrieval diagnostic rank exceeds its bound")
        candidate = (
            self.candidate_id_hash,
            self.candidate_rank_original,
            self.candidate_rank_returned,
            self.candidate_score,
            self.candidate_score_type,
        )
        if any(value is not None for value in candidate) and any(value is None for value in candidate):
            raise ValueError("Incomplete retrieval candidate diagnostic")
        if self.candidate_score is not None and (
            type(self.candidate_score) not in {int, float}
            or not isfinite(self.candidate_score)
            or self.candidate_score < 0
            or self.candidate_score_type == "cosine_distance"
            and self.candidate_score > 2
        ):
            raise ValueError("Invalid retrieval diagnostic score")
        for value in (self.started_at, self.finished_at):
            parsed = datetime.fromisoformat(value)
            offset = parsed.utcoffset()
            if parsed.tzinfo is None or offset is None or offset.total_seconds() != 0:
                raise ValueError("Telemetry requires UTC timestamps")

    def to_dict(self) -> dict[str, object]:
        """Return the frozen versioned safe schema for local reports."""
        return asdict(self)


class StageExporter(Protocol):
    """Transport boundary invoked exclusively by a bounded background worker."""

    def export(self, events: tuple[StageEvent, ...]) -> None:
        """Export completed immutable stages or raise without affecting their operation."""
        ...


@dataclass(frozen=True)
class TraceCounters:
    """Telemetry coverage is distinct from application traffic and model accounting."""

    enqueued: int
    retained: int
    exported: int
    dropped: int
    sampled_out: int
    export_failures: int
    queue_depth: int


class TraceRecorder:
    """
    Retain a bounded local window and optionally export asynchronously.

    Slow or unavailable subscribers consume only their daemon worker and bounded queue.
    Saturation drops telemetry rather than delaying source publication or retrieval.
    """

    def __init__(
        self,
        *,
        queue_size: int = 256,
        retention: int = 2048,
        sample_rate: float = 1.0,
        retention_seconds: float = 3600.0,
        exporter: StageExporter | None = None,
    ) -> None:
        if (
            type(queue_size) is not int
            or not 1 <= queue_size <= 65_536
            or type(retention) is not int
            or not 1 <= retention <= 65_536
            or not isfinite(sample_rate)
            or not 0 <= sample_rate <= 1
            or not isfinite(retention_seconds)
            or not 1 <= retention_seconds <= 30 * 86_400
        ):
            raise ValueError("Invalid bounded trace configuration")
        self._queue: Queue[StageEvent] = Queue(maxsize=queue_size)
        self._records: deque[tuple[float, StageEvent]] = deque(maxlen=retention)
        self._retention_seconds = retention_seconds
        self._sample_rate = sample_rate
        self._exporter = exporter
        self._lock = Lock()
        self._stopping = Event()
        self._enqueued = self._exported = self._dropped = self._sampled_out = self._export_failures = 0
        self._thread: Thread | None = None

    def emit(self, event: StageEvent) -> None:
        """Accept metadata without waiting for collector or queue capacity."""
        sampled = int(event.trace_id, 16) / 2**128 < self._sample_rate
        with self._lock:
            if self._stopping.is_set():
                self._dropped += 1
                return
            if not sampled:
                self._sampled_out += 1
                return
            try:
                self._queue.put_nowait(event)
            except Full:
                self._dropped += 1
            else:
                self._enqueued += 1
                if self._thread is None:
                    self._thread = Thread(target=self._consume, name="workbench-trace", daemon=True)
                    self._thread.start()

    def _prune(self) -> None:
        cutoff = monotonic() - self._retention_seconds
        while self._records and self._records[0][0] < cutoff:
            self._records.popleft()

    def _consume(self) -> None:
        while not self._stopping.is_set() or not self._queue.empty():
            try:
                first = self._queue.get(timeout=0.05)
            except Empty:
                continue
            batch = [first]
            while len(batch) < 32:
                try:
                    batch.append(self._queue.get_nowait())
                except Empty:
                    break
            with self._lock:
                self._prune()
                self._records.extend((monotonic(), item) for item in batch)
            if self._exporter is not None:
                try:
                    self._exporter.export(tuple(batch))
                except Exception:
                    with self._lock:
                        self._export_failures += len(batch)
                else:
                    with self._lock:
                        self._exported += len(batch)
            for _item in batch:
                self._queue.task_done()

    def snapshot(self) -> tuple[StageEvent, ...]:
        """Read the current bounded local window, expiring records by retention policy."""
        with self._lock:
            self._prune()
            return tuple(item for _recorded_at, item in self._records)

    def counters(self) -> TraceCounters:
        """Report observed coverage and overload without inventing missing observations."""
        with self._lock:
            self._prune()
            return TraceCounters(
                enqueued=self._enqueued,
                retained=len(self._records),
                exported=self._exported,
                dropped=self._dropped,
                sampled_out=self._sampled_out,
                export_failures=self._export_failures,
                queue_depth=self._queue.qsize(),
            )

    def flush(self, timeout: float = 0.25) -> bool:
        """Wait at most the caller's bounded timeout; never use this on a request path."""
        deadline = monotonic() + min(max(timeout, 0.0), 30.0)
        while self._queue.unfinished_tasks:
            if monotonic() >= deadline:
                return False
            self._stopping.wait(min(0.005, max(0.0, deadline - monotonic())))
        return True

    def close(self, timeout: float = 0.25) -> None:
        """Stop accepting new metadata and wait a bounded time for the daemon worker."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(timeout=min(max(timeout, 0.0), 30.0))


@dataclass(frozen=True)
class _ActiveTrace:
    context: TraceContext
    recorder: TraceRecorder


_ACTIVE: ContextVar[_ActiveTrace | None] = ContextVar("workbench_trace", default=None)


def default_trace_recorder() -> TraceRecorder:
    """Use a lazy bounded local recorder for independently invoked workers and tools."""
    global _DEFAULT
    with _DEFAULT_LOCK:
        if _DEFAULT is None:
            _DEFAULT = TraceRecorder()
        return _DEFAULT


def current_trace_context() -> TraceContext | None:
    """Return inherited safe metadata for explicit worker handoff."""
    active = _ACTIVE.get()
    return active.context if active is not None else None


def _context(
    current: TraceContext | None,
    *,
    trace_id: str | None = None,
    workspace_id: str | None = None,
    run_id: str | None = None,
    job_id: str | None = None,
    profile_id: str | None = None,
    profile_revision: str | None = None,
    index_generation: str | int | None = None,
    model_revision: str | None = None,
) -> TraceContext:
    context = current if current is not None else TraceContext(trace_id=_trace_id(trace_id))
    if trace_id is not None:
        identifier = _trace_id(trace_id)
        if identifier != context.trace_id:
            context = TraceContext(trace_id=identifier)
    return replace(
        context,
        workspace_hash=_identity(workspace_id) if workspace_id is not None else context.workspace_hash,
        run_id=_identity(run_id) if run_id is not None else context.run_id,
        job_id=_identity(job_id) if job_id is not None else context.job_id,
        profile_id_hash=_identity(profile_id) if profile_id is not None else context.profile_id_hash,
        profile_revision_hash=_identity(profile_revision)
        if profile_revision is not None
        else context.profile_revision_hash,
        index_generation_hash=_identity(index_generation)
        if index_generation is not None
        else context.index_generation_hash,
        model_revision_hash=_identity(model_revision) if model_revision is not None else context.model_revision_hash,
    )


@contextmanager
def trace_scope(
    *,
    recorder: TraceRecorder | None = None,
    trace_id: str | None = None,
    workspace_id: str | None = None,
    run_id: str | None = None,
    job_id: str | None = None,
    profile_id: str | None = None,
    profile_revision: str | None = None,
    index_generation: str | int | None = None,
    model_revision: str | None = None,
) -> Iterator[TraceContext]:
    """Bind safe correlation metadata to the current async task and its copied contexts."""
    active = _ACTIVE.get()
    context = _context(
        active.context if active is not None else None,
        trace_id=trace_id,
        workspace_id=workspace_id,
        run_id=run_id,
        job_id=job_id,
        profile_id=profile_id,
        profile_revision=profile_revision,
        index_generation=index_generation,
        model_revision=model_revision,
    )
    selected = recorder or (active.recorder if active is not None else default_trace_recorder())
    token = _ACTIVE.set(_ActiveTrace(context=context, recorder=selected))
    try:
        yield context
    finally:
        _ACTIVE.reset(token)


class StageSpan:
    """Mutable in-flight metadata; only the completed safe StageEvent leaves the task."""

    def __init__(self, *, stage: StageName, context: TraceContext) -> None:
        self.stage = stage
        self.context = context
        self.status: StageStatus = "ok"
        self.error_code: StageError | None = None
        self.chunk_count: int | None = None
        self.token_count: int | None = None
        self.reserved_tokens: int | None = None
        self.token_provenance: Literal["provider_reported", "tokenizer_counted_proxy", "unknown"] | None = None
        self.retrieval_strategy: RetrievalStrategy | None = None
        self.retrieval_filter: Literal["workspace_active_version"] | None = None
        self.retrieval_reason: RetrievalReason | None = None
        self.requested_top_k: int | None = None
        self.candidate_id_hash: str | None = None
        self.candidate_rank_original: int | None = None
        self.candidate_rank_returned: int | None = None
        self.candidate_score: float | None = None
        self.candidate_score_type: RetrievalScore | None = None
        self.decision: StageDecision | None = None
        self.provider_response_hash: str | None = None
        self.provider_usage: ProviderUsageObservation | None = None
        self.provider_usage_status: Literal["observed", "unavailable"] | None = None

    def set_provider_response(self, response_id: str | None) -> None:
        """Correlate an actual provider response without exporting its identifier or response body."""
        if isinstance(response_id, str) and 1 <= len(response_id) <= 192 and response_id.isprintable():
            self.provider_response_hash = _hash(response_id)

    def set_provider_usage(self, *, call: AgentCall, requested_model: str, pricing_version: str | None = None) -> None:
        """Project one actual generation's canonical usage without retaining raw call identities."""
        if self.stage != "answer_generation":
            return
        try:
            self.provider_usage = ProviderUsageObservation(
                call=call, requested_model=requested_model, pricing_version=pricing_version
            )
            self.provider_usage_status = "observed"
        except Exception:
            self.provider_usage = None
            self.provider_usage_status = "unavailable"

    def set_retrieval(self, *, strategy: RetrievalStrategy, top_k: int, reason: RetrievalReason) -> None:
        """Attach only the implemented strategy and actual workspace/active-version filter."""
        if (
            strategy not in _RETRIEVAL_STRATEGIES
            or reason not in _RETRIEVAL_REASONS
            or type(top_k) is not int
            or not 1 <= top_k <= 50
        ):
            self.retrieval_reason = "invalid_diagnostic_metadata"
            return
        self.retrieval_strategy = strategy
        self.retrieval_filter = "workspace_active_version"
        self.retrieval_reason = reason
        self.requested_top_k = top_k

    def set_retrieval_candidate(
        self, *, candidate_id: str, rank: int, score: float, score_type: RetrievalScore
    ) -> None:
        """Hash a returned identity within its workspace; preserve the native rank and score."""
        if (
            not isinstance(candidate_id, str)
            or not 1 <= len(candidate_id) <= 512
            or self.context.workspace_hash is None
            or type(rank) is not int
            or not 1 <= rank <= 50
            or score_type not in _RETRIEVAL_SCORES
            or type(score) not in {int, float}
            or not isfinite(score)
            or score < 0
            or score_type == "cosine_distance"
            and score > 2
        ):
            self.retrieval_reason = "invalid_diagnostic_metadata"
            return
        self.candidate_id_hash = _hash(f"{self.context.workspace_hash}:{candidate_id}")
        self.candidate_rank_original = self.candidate_rank_returned = rank
        self.candidate_score = score
        self.candidate_score_type = score_type

    def set_status(self, status: StageStatus, *, error_code: StageError | None = None) -> None:
        """Set only finite outcomes; unknown error values become a generic safe code."""
        self.status = status if status in {"ok", "error", "cancelled"} else "error"
        self.error_code = error_code if error_code in _ERRORS or error_code is None else "INTERNAL_ERROR"

    def set_counts(
        self,
        *,
        chunk_count: int | None = None,
        token_count: int | None = None,
        reserved_tokens: int | None = None,
        token_provenance: Literal["provider_reported", "tokenizer_counted_proxy", "unknown"] | None = None,
    ) -> None:
        """Record measured bounded counts; invalid optional telemetry is simply omitted."""
        if type(chunk_count) is int and 0 <= chunk_count <= _MAX_COUNT:
            self.chunk_count = chunk_count
        if type(token_count) is int and 0 <= token_count <= _MAX_COUNT:
            self.token_count = token_count
        if type(reserved_tokens) is int and 0 <= reserved_tokens <= _MAX_COUNT:
            self.reserved_tokens = reserved_tokens
        if token_provenance in {"provider_reported", "tokenizer_counted_proxy", "unknown"}:
            self.token_provenance = token_provenance

    def set_identity(
        self,
        *,
        profile_id: str | None = None,
        profile_revision: str | None = None,
        index_generation: str | int | None = None,
        model_revision: str | None = None,
    ) -> None:
        """Attach the actual qualified profile and generation after the owner returns them."""
        self.context = _context(
            self.context,
            profile_id=profile_id,
            profile_revision=profile_revision,
            index_generation=index_generation,
            model_revision=model_revision,
        )
        active = _ACTIVE.get()
        if active is not None and active.context.span_id == self.context.span_id:
            _ACTIVE.set(_ActiveTrace(context=self.context, recorder=active.recorder))


def _exception_code(error: BaseException) -> StageError:
    if isinstance(error, asyncio.CancelledError):
        return "CANCELLED"
    if isinstance(error, TimeoutError):
        return "TIMEOUT"
    code = getattr(error, "code", None)
    return _ERRORS.get(code, "INTERNAL_ERROR") if isinstance(code, str) else "INTERNAL_ERROR"


@contextmanager
def trace_stage(
    stage: StageName,
    *,
    recorder: TraceRecorder | None = None,
    trace_id: str | None = None,
    workspace_id: str | None = None,
    run_id: str | None = None,
    job_id: str | None = None,
    profile_id: str | None = None,
    profile_revision: str | None = None,
    index_generation: str | int | None = None,
    model_revision: str | None = None,
) -> Iterator[StageSpan]:
    """Measure an app-owned sync/async boundary without reading its inputs or outputs."""
    with trace_scope(
        recorder=recorder,
        trace_id=trace_id,
        workspace_id=workspace_id,
        run_id=run_id,
        job_id=job_id,
        profile_id=profile_id,
        profile_revision=profile_revision,
        index_generation=index_generation,
        model_revision=model_revision,
    ) as context:
        parent = context.span_id
        span = StageSpan(stage=stage, context=replace(context, span_id=uuid4().hex))
        active = _ACTIVE.get()
        if active is None:
            raise RuntimeError("Trace scope was not initialized")
        token = _ACTIVE.set(_ActiveTrace(context=span.context, recorder=active.recorder))
        started_at = datetime.now(UTC).isoformat()
        started = monotonic()
        try:
            yield span
        except BaseException as error:
            span.set_status(
                "cancelled" if isinstance(error, asyncio.CancelledError) else "error", error_code=_exception_code(error)
            )
            raise
        finally:
            try:
                values = asdict(span.context)
                event = StageEvent(
                    **values,
                    parent_span_id=parent,
                    stage=stage,
                    status=span.status,
                    started_at=started_at,
                    finished_at=datetime.now(UTC).isoformat(),
                    duration_ms=max(0.0, (monotonic() - started) * 1000),
                    error_code=span.error_code,
                    chunk_count=span.chunk_count,
                    token_count=span.token_count,
                    reserved_tokens=span.reserved_tokens,
                    token_provenance=span.token_provenance,
                    retrieval_strategy=span.retrieval_strategy,
                    retrieval_filter=span.retrieval_filter,
                    retrieval_reason=span.retrieval_reason,
                    requested_top_k=span.requested_top_k,
                    candidate_id_hash=span.candidate_id_hash,
                    candidate_rank_original=span.candidate_rank_original,
                    candidate_rank_returned=span.candidate_rank_returned,
                    candidate_score=span.candidate_score,
                    candidate_score_type=span.candidate_score_type,
                    decision=span.decision,
                    provider_response_hash=span.provider_response_hash,
                    provider_usage=span.provider_usage,
                    provider_usage_status=span.provider_usage_status,
                )
                active.recorder.emit(event)
            except Exception:
                # Optional telemetry cannot replace the operation's result or exception.
                pass
            finally:
                _ACTIVE.reset(token)


class OtlpSpanSink(Protocol):
    """Existing acknowledged OTLP transport, separate from runtime instrumentation."""

    def send(self, spans: list[dict[str, object]]) -> None:
        """Send one bounded batch or raise a safe transport error."""
        ...


class StageOtlpExporter:
    """Translate safe app stages to OTLP without enabling framework or SDK tracing."""

    def __init__(self, *, sink: OtlpSpanSink) -> None:
        self._sink = sink

    def export(self, events: tuple[StageEvent, ...]) -> None:
        """Export a completed immutable batch once; collector errors stay in the worker."""
        spans: list[dict[str, object]] = []
        for event in events:
            attributes = [
                {
                    "key": "langfuse.observation.type",
                    "value": {"stringValue": "generation" if event.provider_usage is not None else "span"},
                },
                {"key": "langfuse.trace.name", "value": {"stringValue": "workbench-operation"}},
            ]
            values = event.to_dict()
            values.pop("decision", None)
            values.pop("provider_usage", None)
            if event.provider_usage is not None:
                values.update(dict(event.provider_usage.attributes))
            if event.decision is not None:
                decision = asdict(event.decision)
                native_signals = decision.pop("native_signals", None)
                if native_signals is not None:
                    decision["native_signals"] = json.dumps(
                        native_signals, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                    )
                    decision["native_signal_schema"] = "rrf-native-signals/v1"
                values.update({f"decision_{key}": value for key, value in decision.items()})
            for key, value in values.items():
                if value is None or key in {"span_id", "parent_span_id", "trace_id", "started_at", "finished_at"}:
                    continue
                if isinstance(value, bool):
                    encoded: dict[str, object] = {"boolValue": value}
                elif isinstance(value, float):
                    encoded = {"doubleValue": value}
                elif isinstance(value, int):
                    encoded = {"intValue": str(value)}
                else:
                    encoded = {"stringValue": str(value)}
                attributes.append({"key": f"langfuse.observation.metadata.{key}", "value": encoded})
            epoch = datetime(1970, 1, 1, tzinfo=UTC)
            timing = {}
            for key, value in (("startTimeUnixNano", event.started_at), ("endTimeUnixNano", event.finished_at)):
                delta = datetime.fromisoformat(value) - epoch
                timing[key] = str(((delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds) * 1000)
            span: dict[str, object] = {
                "traceId": event.trace_id,
                "spanId": event.span_id[:16],
                "name": event.stage,
                "kind": 1,
                **timing,
                "attributes": attributes,
                "status": {"code": 1 if event.status == "ok" else 2},
            }
            if event.parent_span_id is not None:
                span["parentSpanId"] = event.parent_span_id[:16]
            spans.append(span)
        self._sink.send(spans)
