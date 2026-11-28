"""Runtime collector composition remains optional and independent of API liveness."""

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.workbench.api import runtime
from apps.workbench.api.application import create_app
from apps.workbench.configuration.config import ApiSettings
from apps.workbench.observability import configuration
from apps.workbench.observability.configuration import TraceSettings


@pytest.fixture
def isolated_composition(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep composition tests independent of the operator's database environment."""

    def configured_app(**fields: Any) -> FastAPI:
        return create_app(settings=ApiSettings(), **fields)

    monkeypatch.setattr(runtime, "create_app", configured_app)


def test_unconfigured_runtime_remains_live_without_collector_construction(
    monkeypatch: pytest.MonkeyPatch, isolated_composition: None
) -> None:
    """No configuration leaves the existing local recorder and HTTP service usable."""
    del isolated_composition
    monkeypatch.setattr(runtime, "load_trace_settings", lambda: None)

    def unexpected(**_fields: Any) -> Any:
        pytest.fail("An unconfigured runtime initialized a collector")

    monkeypatch.setattr(runtime, "LangfuseTraceSink", unexpected)
    app = runtime.create_runtime_app()
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        assert client.get("/api/v1/health/live").status_code == 200
        assert app.state.trace_sink is None


def test_explicit_app_factory_never_loads_local_collector_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An operator file cannot cause ordinary injected application tests to acquire telemetry egress."""
    local_file = tmp_path / "collector.json"
    local_file.write_text('{"schema_version":1,"secret_key":"private-file-secret"}', encoding="utf-8")
    monkeypatch.setattr(configuration, "_DEFAULT_CONFIG", local_file)

    def unexpected(*_fields: Any, **_keywords: Any) -> Any:
        pytest.fail("The explicit application factory attempted to load collector configuration")

    monkeypatch.setattr(configuration, "_read_settings", unexpected)
    app = create_app(settings=ApiSettings())
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        assert client.get("/api/v1/health/live").status_code == 200
        assert app.state.trace_sink is None


def test_invalid_runtime_config_disables_export_without_exposing_private_failure(
    monkeypatch: pytest.MonkeyPatch, isolated_composition: None, caplog: pytest.LogCaptureFixture
) -> None:
    """Malformed collector metadata cannot prevent liveness or leak exception inputs into safe logs."""
    del isolated_composition

    def invalid_settings() -> TraceSettings:
        raise ValueError("private-config-path-secret")

    monkeypatch.setattr(runtime, "load_trace_settings", invalid_settings)
    with caplog.at_level("INFO", logger="workbench.api"):
        app = runtime.create_runtime_app()
        with TestClient(app, base_url="http://127.0.0.1:8011") as client:
            assert client.get("/api/v1/health/live").status_code == 200
            assert app.state.trace_sink is None
    assert "INVALID_TRACE_CONFIGURATION" in caplog.text
    assert "private-config-path-secret" not in caplog.text


def test_configured_collector_outage_does_not_change_http_success_or_local_evidence(
    monkeypatch: pytest.MonkeyPatch, isolated_composition: None
) -> None:
    """An unavailable collector consumes only its background exporter and closes with the API."""
    del isolated_composition
    settings = TraceSettings.model_validate(
        {
            "schema_version": 1,
            "base_url": "http://127.0.0.1:3000",
            "public_key": "private-public-key",
            "secret_key": "private-secret-key",
        }
    )
    monkeypatch.setattr(runtime, "load_trace_settings", lambda: settings)
    captured: list[dict[str, Any]] = []

    class UnavailableSink:
        closed = False

        def __init__(self, **fields: Any) -> None:
            captured.append(fields)

        def send(self, _spans: list[dict[str, object]]) -> None:
            raise OSError("private-collector-outage")

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(runtime, "LangfuseTraceSink", UnavailableSink)
    app = runtime.create_runtime_app()
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        assert client.get("/api/v1/health/live").status_code == 200
        recorder = app.state.trace_recorder
        assert recorder.flush(timeout=1)
        assert any(event.stage == "http_request" for event in recorder.snapshot())
        assert recorder.counters().export_failures > 0
    assert app.state.trace_sink.closed
    assert captured == [
        {
            "base_url": "http://127.0.0.1:3000",
            "public_key": "private-public-key",
            "secret_key": "private-secret-key",
            "service_name": "workbench-runtime",
        }
    ]
