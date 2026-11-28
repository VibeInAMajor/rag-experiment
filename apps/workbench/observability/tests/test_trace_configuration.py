"""Offline configuration boundaries for optional collector export."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from apps.workbench.observability import configuration
from apps.workbench.observability.configuration import TraceSettings, load_trace_settings

_PUBLIC = "public-key-private-marker"
_SECRET = "secret-key-private-marker"


def _settings(**fields: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "base_url": "http://127.0.0.1:3000",
        "public_key": _PUBLIC,
        "secret_key": _SECRET,
        **fields,
    }


def _file(tmp_path: Path, **fields: Any) -> Path:
    path = tmp_path / "collector.json"
    path.write_text(json.dumps(_settings(**fields)), encoding="utf-8")
    return path


def test_absent_default_disables_export_without_creating_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ordinary disabled state does not create an operator configuration directory."""
    missing = tmp_path / "missing" / "collector.json"
    monkeypatch.setattr(configuration, "_DEFAULT_CONFIG", missing)
    assert load_trace_settings({}) is None
    assert not missing.parent.exists()


def test_local_file_and_environment_keep_both_credentials_private(tmp_path: Path) -> None:
    """Credentials are usable by the transport while repr and serialized metadata remain redacted."""
    path = _file(tmp_path)
    settings = load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": str(path)})
    assert settings is not None
    assert settings.schema_version == 1 and settings.base_url == "http://127.0.0.1:3000"
    assert isinstance(settings.public_key, SecretStr) and isinstance(settings.secret_key, SecretStr)
    assert settings.public_key.get_secret_value() == _PUBLIC
    assert settings.secret_key.get_secret_value() == _SECRET
    for output in (str(settings), repr(settings), settings.model_dump_json()):
        assert _PUBLIC not in output and _SECRET not in output
    environment = {
        "WORKBENCH_AGENT_TRACE_URL": "https://collector.example",
        "LANGFUSE_PUBLIC_KEY": _PUBLIC,
        "LANGFUSE_SECRET_KEY": _SECRET,
        "WORKBENCH_OBSERVABILITY_CONFIG": str(tmp_path / "missing-file.json"),
    }
    overridden = load_trace_settings(environment)
    assert overridden is not None and overridden.base_url == "https://collector.example"


@pytest.mark.parametrize("key", ["WORKBENCH_AGENT_TRACE_URL", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"])
@pytest.mark.parametrize("value", ["", "configured"])
def test_partial_environment_cannot_borrow_file_credentials(tmp_path: Path, key: str, value: str) -> None:
    """An incomplete explicit override fails even when the fallback file contains a valid credential pair."""
    path = _file(tmp_path)
    with pytest.raises(ValueError, match="^INVALID_TRACE_CONFIGURATION$") as failure:
        load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": str(path), key: value})
    assert _SECRET not in str(failure.value) and str(path) not in str(failure.value)


@pytest.mark.parametrize(
    "fields",
    [
        {"schema_version": True},
        {"schema_version": "1"},
        {"schema_version": 2},
        {"base_url": "http://collector.example"},
        {"base_url": "https://private:credential@collector.example"},
        {"base_url": "https://collector.example?secret=private"},
        {"base_url": "https://collector.example/private-path"},
        {"base_url": "https://collector.example#private"},
        {"base_url": "\nhttp://127.0.0.1:3000"},
        {"public_key": ""},
        {"secret_key": ""},
        {"secret_key": "secret\nprivate"},
        {"secret_key": 15},
        {"unrecognized": "private-raw-data"},
    ],
)
def test_invalid_fields_expose_only_one_safe_code(tmp_path: Path, fields: dict[str, Any]) -> None:
    """Schema, collector URL and credential failures never expose their unsafe input values."""
    path = _file(tmp_path, **fields)
    with pytest.raises(ValueError) as failure:
        load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": str(path)})
    assert str(failure.value) == "INVALID_TRACE_CONFIGURATION"
    assert _SECRET not in str(failure.value) and str(path) not in str(failure.value)


@pytest.mark.parametrize("value", ["", "relative.json", "../private.json"])
def test_explicit_file_requires_absolute_local_path(value: str) -> None:
    """An explicit file selection cannot silently use the default or traverse relative paths."""
    with pytest.raises(ValueError, match="^INVALID_TRACE_CONFIGURATION$"):
        load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": value})


def test_explicit_missing_file_is_an_error(tmp_path: Path) -> None:
    """A misspelled explicit destination remains distinguishable from disabled default configuration."""
    with pytest.raises(ValueError, match="^INVALID_TRACE_CONFIGURATION$"):
        load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": str(tmp_path / "missing.json")})


@pytest.mark.parametrize("raw", ['{"schema_version":1,"schema_version":1}', "[1,2]", "{broken", "NaN"])
def test_malformed_and_duplicate_json_is_rejected(tmp_path: Path, raw: str) -> None:
    """Reject ambiguous records and non-object payloads before collector construction."""
    path = tmp_path / "collector.json"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError, match="^INVALID_TRACE_CONFIGURATION$"):
        load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": str(path)})


def test_configuration_byte_bound_and_regular_file_requirement(tmp_path: Path) -> None:
    """Oversized files and directories cannot be used as collector metadata."""
    path = tmp_path / "collector.json"
    path.write_bytes(b" " * (16 * 1024 + 1))
    for candidate in (path, tmp_path):
        with pytest.raises(ValueError, match="^INVALID_TRACE_CONFIGURATION$"):
            load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": str(candidate)})


def test_linked_configuration_file_and_parent_are_rejected(tmp_path: Path) -> None:
    """The metadata boundary refuses redirection through either the selected file or its parents."""
    actual = _file(tmp_path)
    linked = tmp_path / "linked.json"
    linked.symlink_to(actual)
    linked_parent = tmp_path / "linked-parent"
    linked_parent.symlink_to(tmp_path, target_is_directory=True)
    for path in (linked, linked_parent / actual.name):
        with pytest.raises(ValueError, match="^INVALID_TRACE_CONFIGURATION$"):
            load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": str(path)})


def test_configuration_never_initializes_a_collector(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Configuration parsing performs no network work even when export is explicitly selected."""
    from apps.workbench.observability import agent_trace_export

    def unexpected(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("Reading collector settings initialized an HTTP client")

    monkeypatch.setattr(agent_trace_export.httpx, "Client", unexpected)
    path = _file(tmp_path)
    assert load_trace_settings({"WORKBENCH_OBSERVABILITY_CONFIG": str(path)}) is not None


def test_direct_settings_validation_hides_input_values() -> None:
    """Explicit construction retains the same redaction guarantees as file loading."""
    with pytest.raises(ValueError) as failure:
        TraceSettings.model_validate(_settings(secret_key="private\nsecret"))
    assert "private" not in str(failure.value)
