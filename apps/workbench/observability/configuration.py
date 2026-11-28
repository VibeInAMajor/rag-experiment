"""Explicit local collector configuration without ambient credential discovery."""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from apps.workbench.agents.journal import _decode, _local_directory, _read_file, _regular_file
from apps.workbench.observability.agent_trace_export import AgentTraceExportFailure, _collector_url

_DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / ".local" / "workbench-observability.json"
_MAX_CONFIG_BYTES = 16 * 1024
_COLLECTOR_ENV = ("WORKBENCH_AGENT_TRACE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


class TraceSettings(BaseModel):
    """A versioned, explicitly selected collector and its private project credential pair."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)

    schema_version: Literal[1]
    base_url: str = Field(min_length=1, max_length=2048)
    public_key: SecretStr = Field(repr=False)
    secret_key: SecretStr = Field(repr=False)

    @field_validator("schema_version", mode="before")
    @classmethod
    def _integer_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Configuration version must be an integer")
        return value

    @field_validator("base_url")
    @classmethod
    def _explicit_collector(cls, value: str) -> str:
        if not value.isascii() or any(character.isspace() or ord(character) < 32 for character in value):
            raise ValueError("Invalid trace collector origin")
        try:
            _collector_url(value)
        except AgentTraceExportFailure:
            raise ValueError("Invalid trace collector origin") from None
        return value

    @field_validator("public_key", "secret_key")
    @classmethod
    def _nonempty_credential(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if not 1 <= len(secret) <= 4096 or any(
            character.isspace() or not character.isprintable() for character in secret
        ):
            raise ValueError("Invalid trace project credentials")
        return value


def _read_settings(path: Path) -> TraceSettings:
    _local_directory(path.parent)
    raw = _read_file(path, _MAX_CONFIG_BYTES, _regular_file(path))
    return TraceSettings.model_validate(_decode(raw))


def _configured_settings(environment: Mapping[str, str]) -> TraceSettings | None:
    if any(key in environment for key in _COLLECTOR_ENV):
        if not all(environment.get(key) for key in _COLLECTOR_ENV):
            raise ValueError("Incomplete trace environment")
        return TraceSettings(
            schema_version=1,
            base_url=environment[_COLLECTOR_ENV[0]],
            public_key=SecretStr(environment[_COLLECTOR_ENV[1]]),
            secret_key=SecretStr(environment[_COLLECTOR_ENV[2]]),
        )
    override = environment.get("WORKBENCH_OBSERVABILITY_CONFIG")
    path = Path(override) if override else _DEFAULT_CONFIG
    if "WORKBENCH_OBSERVABILITY_CONFIG" in environment and (not override or not path.is_absolute()):
        raise ValueError("Explicit trace configuration requires an absolute file")
    try:
        return _read_settings(path)
    except FileNotFoundError:
        if override is not None:
            raise
        return None


def load_trace_settings(environ: Mapping[str, str] | None = None) -> TraceSettings | None:
    """
    Load an explicit environment triplet or one bounded local operator file.

    A partially supplied environment triplet never falls back to file credentials.
    Missing default configuration disables export; explicit missing or unsafe files
    and malformed values expose only a static error without paths or secret values.
    """
    try:
        return _configured_settings(os.environ if environ is None else environ)
    except (OSError, ValueError, RecursionError, RuntimeError):
        raise ValueError("INVALID_TRACE_CONFIGURATION") from None
