"""Source-scoped operator runs cannot enqueue or drain unrelated embedding jobs."""

import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, create_autospec

import pytest
from pydantic import SecretStr

from apps.workbench.configuration.config import ApiSettings
from apps.workbench.embedding.embedding_ingestion import EmbeddingIngestionService
from apps.workbench.embedding.embedding_jobs import EmbeddingCoverage, EmbeddingPersistencePort
from apps.workbench.embedding.tests.test_embedding_ingestion import _profile
from apps.workbench.persistence.models import WorkspaceContext
from scripts import workbench_embedding_backfill as backfill


def _runtime() -> Any:
    runtime = create_autospec(backfill.BackfillRuntime, instance=True)
    runtime.profile = _profile()
    runtime.persistence = create_autospec(EmbeddingPersistencePort, instance=True)
    runtime.worker = create_autospec(EmbeddingIngestionService, instance=True)
    runtime.worker.process_one.side_effect = [True, False]
    runtime.worker.statistics.return_value = {"completed_jobs": 1}
    runtime.persistence.enqueue_embedding_backfill.side_effect = [1, 0]
    runtime.persistence.embedding_coverage.return_value = EmbeddingCoverage(
        workspace_id="development",
        profile_id=runtime.profile.profile_id,
        profile_revision=runtime.profile.profile_revision,
        profile_fingerprint=runtime.profile.fingerprint,
        eligible_active_chunks=2,
        ready_embeddings=1,
        stale_embeddings=0,
        coverage_fraction=0.5,
        ready=False,
    )
    runtime.governor = create_autospec(backfill.ProductionEmbeddingGovernor, instance=True)
    runtime.governor.summary.return_value = {"attempts_sent": 1}
    return runtime


@pytest.mark.asyncio
async def test_operator_filters_enqueue_and_work_without_claiming_workspace_ready() -> None:
    """A completed selected job does not imply that other pending sources have semantic coverage."""
    runtime = _runtime()
    context = WorkspaceContext(workspace_id="development")
    result = await backfill.run_backfill(
        runtime, context, max_steps=10, idle_seconds=0.0, source_id="selected-source", version_id="selected-version"
    )
    expected = {"source_id": "selected-source", "version_id": "selected-version"}
    assert all(call.kwargs == expected for call in runtime.persistence.enqueue_embedding_backfill.call_args_list)
    assert all(call.kwargs == expected for call in runtime.worker.process_one.call_args_list)
    assert result["execution_scope"] == {"workspace_id": "development", **expected}
    assert result["status"] == "NOT_READY" and result["coverage_scope"] == "workspace"
    assert result["steps"] == 1 and result["dense_http_enabled"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("source_id,version_id", [("source", None), (None, "version"), ("../source", "version")])
async def test_invalid_operator_scope_fails_before_profile_registration_or_sql(
    source_id: str | None, version_id: str | None
) -> None:
    """A partial or malformed selected source cannot become global work by omission."""
    runtime = _runtime()
    with pytest.raises(ValueError):
        await backfill.run_backfill(
            runtime, WorkspaceContext(workspace_id="development"), source_id=source_id, version_id=version_id
        )
    runtime.persistence.register_embedding_profile.assert_not_called()
    runtime.persistence.enqueue_embedding_backfill.assert_not_called()
    runtime.worker.process_one.assert_not_called()


@pytest.mark.parametrize(
    "arguments",
    [
        ["--source-id", "source"],
        ["--version-id", "version"],
        ["--source-id", "source", "--version-id", "version", "--disable"],
    ],
)
def test_cli_rejects_partial_scope_and_unrelated_global_mutations(
    arguments: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Argparse rejects ambiguous actions before loading credentials, calibration or database state."""
    monkeypatch.setattr(sys, "argv", ["backfill", "--capacity-config", "unused.json", *arguments])
    with pytest.raises(SystemExit) as error:
        backfill.main()
    assert error.value.code == 2


def test_cli_no_vector_reuse_flag_reaches_the_measured_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    """The explicit rollback gate changes worker cache reads without changing profile or source authority."""
    configured = ApiSettings(database_dsn=SecretStr("postgresql://app:unused@127.0.0.1:55432/unused"))
    captured: dict[str, Any] = {}

    @asynccontextmanager
    async def runtime(**options: Any) -> AsyncIterator[Any]:
        captured.update(options)
        yield _runtime()

    monkeypatch.setattr(backfill.ApiSettings, "from_env", lambda: configured)
    monkeypatch.setattr(backfill, "open_backfill_runtime", runtime)
    run = AsyncMock(return_value={"status": "READY"})
    monkeypatch.setattr(backfill, "run_backfill", run)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "backfill",
            "--capacity-config",
            "unused.json",
            "--no-vector-reuse",
            "--source-id",
            "source",
            "--version-id",
            "version",
        ],
    )
    assert backfill.main() == 0
    assert captured["reuse_cached_vectors"] is False
    assert run.call_args.kwargs["source_id"] == "source"
    assert run.call_args.kwargs["version_id"] == "version"
