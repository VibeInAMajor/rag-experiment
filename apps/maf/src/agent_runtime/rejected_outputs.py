"""Explicitly retained rejected responses; never a source of admitted agent judgments."""

import json
import os
import stat
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agent_runtime.agents.registration import AgentDefinition
from agent_runtime.configuration import DataClassification, ModelProfile
from agent_runtime.contracts import InvocationRequest
from agent_runtime.operations_journal import local_directory, read_operations_file

_MAX_RECORD_BYTES = 1_048_576
_MAX_DIRECTORY_FILES = 100
_RUNTIME_PATTERN = r"^[0-9]{1,6}(?:\.[0-9]{1,6}){2}(?:(?:a|b|rc)[0-9]{1,6})?(?:\.post[0-9]{1,6})?(?:\.dev[0-9]{1,6})?$"


def _digest(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def request_binding(request: InvocationRequest, *, agent: AgentDefinition, profile: ModelProfile) -> str:
    """Bind supplied evidence, inference configuration, instructions and schemas without storing them."""
    settings = asdict(profile)
    settings["capabilities"] = sorted(profile.capabilities)
    return _digest(
        {
            "request": request.model_dump(mode="json"),
            "profile": settings,
            "instructions": agent.instructions,
            "input_schema": agent.input_schema.model_json_schema(),
            "output_schema": agent.output_schema.model_json_schema(),
            "prompt_revision": agent.prompt_revision,
            "output_schema_revision": agent.output_schema_revision,
        }
    )


class _RejectedRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: int = Field(ge=1, le=1)
    kind: str = Field(pattern=r"^rejected-structured-output$")
    classification: DataClassification
    captured_at: str
    binding_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    output_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    runtime_revision: str = Field(
        max_length=64,
        pattern=_RUNTIME_PATTERN,
    )
    validator_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    diagnostic: dict[str, str]
    raw_output: str


class _ProviderErrorRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    kind: Literal["provider-http-error"]
    classification: Literal["public", "synthetic"]
    captured_at: str
    binding_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    runtime_revision: str = Field(max_length=64, pattern=_RUNTIME_PATTERN)
    validator_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    http_status: int = Field(ge=100, le=599)
    body_sha256: str | None = Field(pattern=r"^[a-f0-9]{64}$")
    raw_body: str | None
    body_unavailable: (
        Literal["unsupported_content_encoding", "response_too_large", "response_read_failed", "non_utf8_body"] | None
    )

    @model_validator(mode="after")
    def _body_integrity(self) -> Self:
        if self.raw_body is None:
            if self.body_unavailable is None or self.body_sha256 is not None:
                raise ValueError("Unavailable provider body must remain explicit")
        elif self.body_unavailable is not None or sha256(self.raw_body.encode()).hexdigest() != self.body_sha256:
            raise ValueError("Provider body digest mismatch")
        return self


class RejectedOutputStore:
    """Write bounded diagnostic artifacts in an explicitly selected, existing private directory."""

    def __init__(self, directory: Path) -> None:
        self.directory = self._directory(directory)
        self.receipt: dict[str, str] | None = None

    @staticmethod
    def _directory(directory: Path) -> Path:
        local_directory(directory)
        if os.name != "nt" and stat.S_IMODE(directory.stat().st_mode) & 0o077:
            raise ValueError("Rejected output directory must be private")
        return directory

    def capture(
        self,
        *,
        binding: str,
        raw_output: str,
        classification: DataClassification,
        runtime_revision: str,
        validator_revision: str,
        diagnostic: Mapping[str, str],
        max_response_bytes: int,
    ) -> None:
        """Retain one rejected response atomically; storage failure cannot alter the paid outcome."""
        self.receipt = {"status": "unavailable"}
        if len(raw_output.encode()) > max_response_bytes:
            return
        try:
            record = _RejectedRecord(
                schema_version=1,
                kind="rejected-structured-output",
                classification=classification,
                captured_at=datetime.now(UTC).isoformat(),
                binding_sha256=binding,
                output_sha256=sha256(raw_output.encode()).hexdigest(),
                runtime_revision=runtime_revision,
                validator_sha256=validator_revision,
                diagnostic=dict(diagnostic),
                raw_output=raw_output,
            )
            self._capture_record(record)
        except (ValueError, RecursionError):
            pass

    def capture_provider_error(
        self,
        *,
        binding: str,
        classification: DataClassification,
        runtime_revision: str,
        validator_revision: str,
        http_status: int,
        raw_body: str | None,
        body_unavailable: str | None,
        max_response_bytes: int,
    ) -> None:
        """Retain an opt-in HTTP diagnostic, never a replayable semantic response."""
        self.receipt = {"status": "unavailable"}
        if raw_body is not None and len(raw_body.encode()) > max_response_bytes:
            return
        try:
            record = _ProviderErrorRecord.model_validate(
                {
                    "schema_version": 1,
                    "kind": "provider-http-error",
                    "classification": classification,
                    "captured_at": datetime.now(UTC).isoformat(),
                    "binding_sha256": binding,
                    "runtime_revision": runtime_revision,
                    "validator_sha256": validator_revision,
                    "http_status": http_status,
                    "raw_body": raw_body,
                    "body_sha256": sha256(raw_body.encode()).hexdigest() if raw_body is not None else None,
                    "body_unavailable": body_unavailable,
                }
            )
            self._capture_record(record)
        except (ValueError, RecursionError):
            pass

    def _capture_record(self, record: _RejectedRecord | _ProviderErrorRecord) -> None:
        pending = None
        lock = None
        try:
            directory = self._directory(self.directory)
            before = directory.stat()
            lock_path = directory / ".capture.lock"
            handle = os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            lock = lock_path
            os.close(handle)
            # The exclusive marker also bounds concurrent CLI processes. A stale marker fails closed.
            if sum(1 for _ in islice(directory.iterdir(), _MAX_DIRECTORY_FILES + 1)) > _MAX_DIRECTORY_FILES:
                return
            payload = record.model_dump_json().encode()
            if len(payload) > _MAX_RECORD_BYTES:
                return
            artifact = sha256(payload).hexdigest()
            with NamedTemporaryFile(dir=directory, prefix=".rejected-", delete=False) as stream:
                pending = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            self._directory(directory)
            if not os.path.samestat(before, directory.stat()):
                return
            os.replace(pending, directory / f"rejected-{artifact}.json")
            self.receipt = {
                "status": "captured",
                "artifact_sha256": artifact,
                "binding_sha256": str(record.binding_sha256),
            }
        except (OSError, ValueError, RecursionError):
            pass
        finally:
            for path in (pending, lock):
                if path is None:
                    continue
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass


def read_rejected_output(path: Path, *, binding: str, max_response_bytes: int) -> tuple[str, dict[str, str]]:
    """Verify a retained response against the original request before local revalidation."""
    RejectedOutputStore._directory(path.parent)
    payload = read_operations_file(path, limit=_MAX_RECORD_BYTES)
    artifact = sha256(payload).hexdigest()
    if path.name != f"rejected-{artifact}.json":
        raise ValueError("Rejected output artifact identity mismatch")
    parsed = json.loads(payload)
    if not isinstance(parsed, dict) or parsed.get("kind") != "rejected-structured-output":
        raise ValueError("Provider HTTP diagnostics are not replayable agent outputs")
    record = _RejectedRecord.model_validate_json(payload)
    if (
        record.binding_sha256 != binding
        or len(record.raw_output.encode()) > max_response_bytes
        or sha256(record.raw_output.encode()).hexdigest() != record.output_sha256
    ):
        raise ValueError("Rejected output request binding mismatch")
    return record.raw_output, {
        "artifact_sha256": artifact,
        "binding_sha256": binding,
        "original_runtime_revision": record.runtime_revision,
        "original_validator_sha256": record.validator_sha256,
    }
