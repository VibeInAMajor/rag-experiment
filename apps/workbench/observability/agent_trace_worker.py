"""Optional journal-to-collector process, independent of API and agent execution."""

import argparse
import json
import logging
import os
import tempfile
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from secrets import randbelow
from threading import Event
from typing import Protocol

from filelock import FileLock, Timeout

from apps.workbench.agents.journal import (
    AgentJournal,
    AgentOperationsFailure,
    _decode,
    _local_directory,
    _read_file,
    _regular_file,
)
from apps.workbench.agents.operations import AgentRunProjection, project_run_events
from apps.workbench.observability.agent_trace_export import (
    AgentTraceExportFailure,
    LangfuseTraceSink,
    project_agent_trace,
    project_closed_agent_trace,
)
from apps.workbench.observability.configuration import load_trace_settings
from apps.workbench.observability.events import log_event

_MAX_CURSOR_BYTES = 128 * 1024
_MAX_RUNS = 256
_MAX_BATCH_SIZE = 256
_CLOSED_EVENTS = "closed-events/v1"
_PROJECTION_FAILURES = frozenset(
    {
        "INVALID_TRACE_RUN",
        "INVALID_TRACE_TIMELINE",
        "TRACE_CURSOR_BLOCKED",
        "TRACE_CURSOR_INVALID",
        "TRACE_JOURNAL_PREFIX_CHANGED",
        "TRACE_SPAN_PREFIX_CHANGED",
        "TRACE_TERMINAL_CHANGED",
        "TRACE_RUN_LIMIT",
    }
)


class TraceSink(Protocol):
    """An acknowledged bounded batch, invoked only by the independent worker."""

    def send(self, spans: list[dict[str, object]]) -> None:
        """Raise on transport failure or incomplete acceptance."""
        ...


@dataclass(frozen=True)
class ExportResult:
    """Per-poll local counters; none of these are provider accounting."""

    exported_spans: int = 0
    failed_runs: int = 0
    deferred_runs: int = 0
    quarantined_runs: int = 0


def _fingerprint(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return sha256(raw).hexdigest()


class _CursorStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        if not path.is_absolute() or path.name in {"", ".", ".."}:
            raise ValueError("A cursor requires an absolute local file")
        _local_directory(path.parent)

    def read(self, binding: str) -> dict[str, dict[str, object]]:
        try:
            value = _decode(_read_file(self.path, _MAX_CURSOR_BYTES, _regular_file(self.path)))
        except FileNotFoundError:
            return {}
        if (
            not isinstance(value, dict)
            or set(value) != {"schema_version", "binding", "runs"}
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
            or value["binding"] != binding
            or not isinstance(value["runs"], dict)
            or len(value["runs"]) > _MAX_RUNS
        ):
            raise ValueError("Invalid trace cursor")
        runs: dict[str, dict[str, object]] = {}
        for key, record in value["runs"].items():
            if (
                not isinstance(key, str)
                or len(key) != 64
                or any(character not in "0123456789abcdef" for character in key)
                or not isinstance(record, dict)
                or set(record)
                not in (
                    {"fingerprint", "offset", "blocked"},
                    {"fingerprint", "offset", "blocked", "projection", "event_count", "event_fingerprint"},
                )
                or type(record["blocked"]) is not bool
                or not isinstance(record["fingerprint"], str)
                or len(record["fingerprint"]) != 64
                or any(character not in "0123456789abcdef" for character in record["fingerprint"])
                or type(record["offset"]) is not int
                or not 0 <= record["offset"] <= 100_001
            ):
                raise ValueError("Invalid trace cursor record")
            if "projection" in record and (
                record["projection"] != _CLOSED_EVENTS
                or type(record["event_count"]) is not int
                or not 1 <= record["event_count"] <= 100_000
                or not isinstance(record["event_fingerprint"], str)
                or len(record["event_fingerprint"]) != 64
                or any(character not in "0123456789abcdef" for character in record["event_fingerprint"])
            ):
                raise ValueError("Invalid incremental trace cursor record")
            runs[key] = record
        return runs

    def write(self, binding: str, runs: dict[str, dict[str, object]]) -> None:
        payload = json.dumps(
            {"schema_version": 1, "binding": binding, "runs": runs}, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        if len(payload) > _MAX_CURSOR_BYTES:
            raise ValueError("Trace cursor exceeds its bound")
        pending: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix=".trace-cursor-", delete=False) as output:
                pending = Path(output.name)
                output.write(payload)
                output.flush()
                os.fsync(output.fileno())
            os.replace(pending, self.path)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)


class AgentTraceWorker:
    """
    Export at most one batch per run per poll, with optional immutable active-run observations.

    One process owns the cursor at a time. Acknowledgement precedes atomic cursor
    replacement, so a crash in that window can replay deterministic span IDs.
    Collector-side deduplication is not assumed or claimed.
    """

    def __init__(
        self,
        *,
        journal: AgentJournal,
        cursor_path: Path,
        sink: TraceSink,
        destination_id: str,
        batch_size: int = 64,
        incremental: bool = False,
    ) -> None:
        if type(batch_size) is not int or not 1 <= batch_size <= _MAX_BATCH_SIZE:
            raise ValueError("Batch size must be between 1 and 256")
        if not destination_id or len(destination_id) > 2048:
            raise ValueError("An explicit destination identity is required")
        if type(incremental) is not bool:
            raise ValueError("Incremental export requires an explicit boolean")
        self._journal = journal
        self._store = _CursorStore(cursor_path)
        self._sink = sink
        self._binding = _fingerprint([journal.source_id(), destination_id, "agent-otlp/v1"])
        self._batch_size = batch_size
        self._incremental = incremental

    def _project(
        self, projection: AgentRunProjection, prior: dict[str, object] | None
    ) -> tuple[list[dict[str, object]], dict[str, object], int]:
        offset = prior["offset"] if prior is not None else 0
        if type(offset) is not int:
            raise AgentTraceExportFailure("TRACE_CURSOR_INVALID")
        if prior is not None and prior["blocked"]:
            raise AgentTraceExportFailure("TRACE_CURSOR_BLOCKED")
        closed = prior is not None and prior.get("projection") == _CLOSED_EVENTS
        if closed or prior is None and projection.item.finished_at is None:
            events = [event.model_dump(mode="json") for event in projection.events]
            if prior is not None:
                count = prior["event_count"]
                if (
                    type(count) is not int
                    or count > len(events)
                    or prior["event_fingerprint"] != _fingerprint(events[:count])
                ):
                    raise AgentTraceExportFailure("TRACE_JOURNAL_PREFIX_CHANGED")
            spans = project_closed_agent_trace(projection.item, projection.events)
            if offset > len(spans) or prior is not None and prior["fingerprint"] != _fingerprint(spans[:offset]):
                raise AgentTraceExportFailure("TRACE_SPAN_PREFIX_CHANGED")
            record: dict[str, object] = {
                "projection": _CLOSED_EVENTS,
                "event_count": len(events),
                "event_fingerprint": _fingerprint(events),
                "fingerprint": _fingerprint(spans[:offset]),
                "offset": offset,
                "blocked": False,
            }
        else:
            spans = project_agent_trace(projection.item, projection.events)
            fingerprint = _fingerprint(spans)
            if offset > len(spans) or prior is not None and prior["fingerprint"] != fingerprint:
                raise AgentTraceExportFailure("TRACE_TERMINAL_CHANGED")
            record = {"fingerprint": fingerprint, "offset": offset, "blocked": False}
        if len(spans) > 100_001:
            raise AgentTraceExportFailure("TRACE_RUN_LIMIT")
        return spans, record, offset

    def poll(self) -> ExportResult:
        """Isolate malformed history, slow/unavailable collectors and checkpoint failures."""
        try:
            _local_directory(self._store.path.parent)
            lock_path = self._store.path.with_suffix(self._store.path.suffix + ".lock")
            with suppress(FileNotFoundError):
                _regular_file(lock_path)
            with FileLock(str(lock_path), timeout=0):
                return self._poll_locked()
        except Timeout:
            log_event("agent_trace_cursor", status="deferred", reason="TRACE_CURSOR_BUSY")
            return ExportResult(deferred_runs=1)
        except Exception:
            # Neither paths nor exception text belong in telemetry diagnostics.
            log_event("agent_trace_cursor", status="failed", reason="TRACE_CURSOR_UNAVAILABLE")
            return ExportResult(failed_runs=1)

    def _poll_locked(self) -> ExportResult:
        checkpoints = self._store.read(self._binding)
        run_ids = sorted(self._journal.run_ids())
        retained = {_fingerprint(run_id) for run_id in run_ids}
        checkpoints = {key: value for key, value in checkpoints.items() if key in retained}
        exported = failed = deferred = quarantined = 0
        for run_id in run_ids:
            try:
                projection = project_run_events(self._journal.events(run_id))
                if projection.events[-1].kind != "run_finished" and not self._incremental:
                    deferred += 1
                    continue
                key = _fingerprint(run_id)
                prior = checkpoints.get(key)
                spans, record, offset = self._project(projection, prior)
                if prior is None and record.get("projection") == _CLOSED_EVENTS:
                    # Freeze projection ownership before even an ambiguous first send; this is not an ACK.
                    checkpoints[key] = record
                    self._store.write(self._binding, checkpoints)
                batch = spans[offset : offset + self._batch_size]
                if not batch:
                    continue
            except AgentTraceExportFailure as error:
                reason = error.code if error.code in _PROJECTION_FAILURES else "TRACE_RUN_INVALID"
                log_event("agent_trace_run", run_hash=_fingerprint(run_id), status="quarantined", reason=reason)
                quarantined += 1
                continue
            except (AgentOperationsFailure, OSError, ValueError, RecursionError):
                log_event(
                    "agent_trace_run", run_hash=_fingerprint(run_id), status="quarantined", reason="TRACE_RUN_INVALID"
                )
                quarantined += 1
                continue
            try:
                self._sink.send(batch)
                record["offset"] = offset + len(batch)
                if record.get("projection") == _CLOSED_EVENTS:
                    record["fingerprint"] = _fingerprint(spans[: offset + len(batch)])
                checkpoints[key] = record
                self._store.write(self._binding, checkpoints)
                exported += len(batch)
            except AgentTraceExportFailure as error:
                if error.code in {
                    "TRACE_PARTIAL_ACCEPTANCE",
                    "TRACE_COLLECTOR_REJECTED",
                    "INVALID_TRACE_RESPONSE",
                    "TRACE_BATCH_LIMIT",
                    "INVALID_TRACE_BATCH",
                }:
                    record["blocked"] = True
                    checkpoints[key] = record
                    self._store.write(self._binding, checkpoints)
                    log_event("agent_trace_run", run_hash=key, status="quarantined", reason=error.code)
                    quarantined += 1
                    continue
                failed += 1
                break
            except Exception:
                failed += 1
                log_event(
                    "agent_trace_run", run_hash=_fingerprint(run_id), status="failed", reason="TRACE_EXPORT_UNAVAILABLE"
                )
                # Stop after an uncommitted batch: never advance beyond a failed cursor write.
                break
        return ExportResult(
            exported_spans=exported, failed_runs=failed, deferred_runs=deferred, quarantined_runs=quarantined
        )


def _configured_worker(
    environ: Mapping[str, str], *, include_active: bool = False
) -> tuple[AgentTraceWorker, LangfuseTraceSink] | None:
    base_url = environ.get("WORKBENCH_AGENT_TRACE_URL")
    config_file = environ.get("WORKBENCH_OBSERVABILITY_CONFIG")
    if not base_url and not config_file:
        return None
    directory = environ.get("WORKBENCH_AGENT_OPERATIONS_DIR")
    public_key = environ.get("LANGFUSE_PUBLIC_KEY")
    secret_key = environ.get("LANGFUSE_SECRET_KEY")
    if config_file and not base_url:
        settings = load_trace_settings(environ)
        if settings is not None:
            base_url = settings.base_url
            public_key = settings.public_key.get_secret_value()
            secret_key = settings.secret_key.get_secret_value()
    if not directory or not base_url or not public_key or not secret_key:
        raise ValueError("Explicit trace configuration is incomplete")
    incremental = environ.get("WORKBENCH_AGENT_TRACE_INCREMENTAL", "0")
    if incremental not in {"0", "1"}:
        raise ValueError("Incremental trace export must be 0 or 1")
    root = Path(directory)
    sink = LangfuseTraceSink(base_url=base_url, public_key=public_key, secret_key=secret_key)
    try:
        worker = AgentTraceWorker(
            journal=AgentJournal(directory),
            cursor_path=root / ".agent-trace-cursor.json",
            sink=sink,
            destination_id=_fingerprint([base_url, public_key]),
            incremental=incremental == "1" or include_active,
        )
    except Exception:
        sink.close()
        raise
    return worker, sink


def main() -> int:
    """Run the optional mirror; absent destination configuration performs no I/O."""
    parser = argparse.ArgumentParser(description="Export safe agent traces to an explicit collector")
    parser.add_argument("--once", action="store_true", help="Export one bounded poll, then exit")
    parser.add_argument("--include-active", action="store_true", help="Include immutable closed events of active runs")
    parser.add_argument("--interval-seconds", type=int, default=5, choices=range(1, 61), metavar="1..60")
    arguments = parser.parse_args()
    logger = logging.getLogger("workbench.api")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    logger.propagate = False
    try:
        configured = _configured_worker(os.environ, include_active=arguments.include_active)
    except Exception:
        log_event("agent_trace_export", status="configuration_error")
        return 2
    if configured is None:
        log_event("agent_trace_export", status="disabled")
        return 0
    worker, sink = configured
    stop = Event()
    consecutive_failures = 0
    try:
        while True:
            result = worker.poll()
            log_event(
                "agent_trace_export",
                status="failed" if result.failed_runs or result.quarantined_runs else "observed",
                exported_spans=result.exported_spans,
                failed_runs=result.failed_runs,
                deferred_runs=result.deferred_runs,
                quarantined_runs=result.quarantined_runs,
            )
            if arguments.once:
                return 1 if result.failed_runs or result.quarantined_runs else 0
            consecutive_failures = min(consecutive_failures + 1, 6) if result.failed_runs else 0
            delay = min(60, arguments.interval_seconds * 2**consecutive_failures)
            jittered_delay = min(60, delay * (0.8 + randbelow(401) / 1000)) if consecutive_failures else delay
            stop.wait(jittered_delay)
    except KeyboardInterrupt:
        return 0
    finally:
        sink.close()


if __name__ == "__main__":
    raise SystemExit(main())
