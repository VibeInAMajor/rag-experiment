"""Compose approved optional telemetry without coupling readiness to a collector."""

from fastapi import FastAPI

from apps.workbench.api.application import create_app
from apps.workbench.observability.agent_trace_export import LangfuseTraceSink
from apps.workbench.observability.configuration import load_trace_settings
from apps.workbench.observability.events import log_event
from apps.workbench.observability.tracing import StageOtlpExporter, TraceRecorder


def create_runtime_app() -> FastAPI:
    """Enable only an explicitly configured collector; otherwise retain local traces."""
    try:
        settings = load_trace_settings()
        if settings is None:
            return create_app()
        sink = LangfuseTraceSink(
            base_url=settings.base_url,
            public_key=settings.public_key.get_secret_value(),
            secret_key=settings.secret_key.get_secret_value(),
            service_name="workbench-runtime",
        )
    except Exception:
        log_event("runtime_trace_export", status="disabled", reason="INVALID_TRACE_CONFIGURATION")
        return create_app()
    recorder = TraceRecorder(exporter=StageOtlpExporter(sink=sink))
    try:
        app = create_app(trace_recorder=recorder)
    except Exception:
        recorder.close()
        sink.close()
        raise
    app.state.trace_sink = sink
    log_event("runtime_trace_export", status="configured")
    return app
