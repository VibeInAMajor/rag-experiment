"""Offline execution of qualification-stage setup; controlled ports never dispatch a model request."""

import json
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, create_autospec

import httpx
import pytest

from apps.workbench.configuration.document_processing import DocumentProcessingSettings, NativeModelGuardSettings
from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import ContentScope
from apps.workbench.embedding.embedding_jobs import EmbeddingCandidate, EmbeddingCoverage
from apps.workbench.embedding.tests.test_embedding_ingestion import _Counter, _profile
from apps.workbench.ingestion.ingestion import IngestionService, UploadInput
from apps.workbench.parsing.parsing import parse_source
from apps.workbench.persistence.models import IngestionJob, PersistencePort
from apps.workbench.postgres.postgres import PostgresPersistence
from scripts import workbench_delta_probe as probe
from scripts.workbench_embedding_backfill import BackfillRuntime


def _runtime() -> Any:
    runtime = create_autospec(BackfillRuntime, instance=True)
    runtime.profile, runtime.counter = _profile(), _Counter()
    runtime.persistence = create_autospec(PostgresPersistence, instance=True)
    runtime.adapter = SimpleNamespace(embed=AsyncMock(side_effect=AssertionError("Offline stages must not call TEI")))
    return runtime


def _prepared(content: bytes, filename: str, version: str, *, workspace_id: str = "development") -> Any:
    mime = "text/x-python" if filename.endswith(".py") else "text/markdown"
    parsed = parse_source(content, safe_basename=filename, declared_type=mime)
    job = IngestionJob(
        workspace_id=workspace_id,
        job_id="offline-job",
        source_id="offline-source",
        reserved_version_id=version,
        operation="create",
        status="pending",
        stage="pending",
        source_content_sha256=probe._hash(content),
        created_at="2026-12-03T12:00:00Z",
        updated_at="2026-12-03T12:00:00Z",
    )
    service = IngestionService(create_autospec(PersistencePort, instance=True), processing=DocumentProcessingSettings())
    return service._prepare(
        upload=UploadInput(content=content, filename=filename, declared_mime=mime, idempotency_key="offline-stage-key"),
        parsed=parsed,
        job=job,
    )


def _candidate_rows(publication: Any) -> tuple[EmbeddingCandidate, ...]:
    return tuple(
        EmbeddingCandidate(
            workspace_id=chunk.workspace_id,
            source_id=chunk.source_id,
            version_id=chunk.version_id,
            chunk_id=chunk.chunk_id,
            content=chunk.content,
            content_hash=chunk.content_hash,
            metadata=chunk.metadata,
            version_metadata=publication.version.metadata,
        )
        for chunk in publication.chunks
    )


def _mappings(chunks: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "chunk_id": chunk.chunk_id,
            "content": chunk.content,
            "content_hash": chunk.content_hash,
            "metadata": chunk.metadata,
            "input_hash": probe._hash(chunk.content.encode()),
            "vector": json.dumps([1.0] + [0.0] * 31),
        }
        for chunk in sorted(chunks, key=lambda chunk: chunk.metadata["ordinal"])
    ]


@pytest.mark.asyncio
async def test_all_profile_and_prefix_negative_stage_setups_execute_without_inference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real formatter/schema construction must succeed before expensive positive qualification is repeated."""
    runtime = _runtime()
    publication = _prepared(probe.markdown_fixture(), "delta.md", "baseline")
    candidates = _candidate_rows(publication)
    monkeypatch.setattr(probe, "_candidates", AsyncMock(return_value=candidates))
    runtime.persistence.lookup_embedding_cache.return_value = {}
    result = await probe._incompatible_cache_checks(
        runtime, {"source_id": "offline-source", "source_version_id": "baseline"}, model_directory=tmp_path
    )
    assert set(result) == {"model_digest", "tokenizer_digest", "query_instruction", "prefix"}
    assert all(value["provider_calls"] == value["reused_vectors"] == 0 for value in result.values())
    calls = runtime.persistence.lookup_embedding_cache.call_args_list
    assert len(calls) == 4 and len(calls[-1].kwargs["keys"]) == 100
    original_keys = {probe._input_key(runtime, item) for item in candidates}
    assert not original_keys.intersection(calls[-1].kwargs["keys"])
    runtime.adapter.embed.assert_not_called()


@pytest.mark.asyncio
async def test_pdf_stage_builds_actual_graph_and_validates_table_excerpt_before_model_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise both fake approved PDF DTO revisions through real chunk/content preparation and table checks."""
    runtime = _runtime()
    target = probe._Target(
        run_id="offline",
        container_id="offline",
        admin_dsn="unused",
        app_dsn="unused",
        assets=tmp_path,
        port=8011,
        log=None,
    )
    state: dict[str, Any] = {"round": 0, "originals": {}}

    async def publish(_context: Any, **records: Any) -> None:
        state["round"] += 1
        state.update(records)
        asset = records["content"].assets[0]
        scope = ContentScope(workspace_id=asset.workspace_id, source_id=asset.source_id, version_id=asset.version_id)
        state["originals"][asset.version_id] = LocalAssetStore(tmp_path).read(scope=scope, asset=asset)

    async def drain(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {
            "statistics": {
                "reused_chunks": 99 if state["round"] == 2 else 0,
                "generated_inputs": 1 if state["round"] == 2 else 100,
            }
        }

    async def mappings(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return _mappings(state["chunks"])

    async def chunks(*_args: Any, **_kwargs: Any) -> list[Any]:
        return state["chunks"]

    def http(request: httpx.Request) -> httpx.Response:
        version = request.url.path.split("/")[-2]
        body = state["originals"][version]
        return httpx.Response(200, content=body, headers={"ETag": f'"{probe._hash(body)}"'})

    runtime.persistence.publish_source.side_effect = publish
    monkeypatch.setattr(probe, "_drain", drain)
    monkeypatch.setattr(probe, "_mapping_snapshot", mappings)
    monkeypatch.setattr(probe, "_source_chunks", chunks)
    async with httpx.AsyncClient(transport=httpx.MockTransport(http), base_url="http://127.0.0.1:8011") as client:
        result = await probe._pdf_pair(
            runtime, create_autospec(probe.EmbeddingIngestionService, instance=True), target, client
        )
    assert result["citations"]["count"] == 100 and result["citations"]["table_chunks"] == 1
    assert result["citations"]["edited_table_cells_verified"] is True
    runtime.adapter.embed.assert_not_called()


@pytest.mark.asyncio
async def test_python_stage_citation_drift_and_pair_setup_use_real_preparation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both 100-method revisions must pass the stage's exact-line citation and equal-occurrence drift checks."""
    runtime = _runtime()
    state: dict[str, Any] = {"round": 0, "originals": {}}

    async def upload(_client: Any, content: bytes, *, filename: str, previous: Any = None) -> dict[str, Any]:
        state["round"] += 1
        publication = _prepared(content, filename, f"version-{state['round']}")
        state["chunks"] = publication.chunks
        state["originals"][publication.version.version_id] = content
        if previous is not None:
            assert previous["source_id"] == publication.source.source_id
        return {
            "source_id": publication.source.source_id,
            "source_version_id": publication.version.version_id,
            "chunk_count": len(publication.chunks),
            "job_id": "offline-job",
            "request_started_unix": 0.0,
            "upload_response_observed_unix": 0.0,
            "upload_wall_ms": 0.0,
            "server_job_clock": {},
        }

    async def mappings(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return _mappings(state["chunks"])

    async def chunks(*_args: Any, **_kwargs: Any) -> list[Any]:
        return state["chunks"]

    async def drain(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {
            "statistics": {
                "reused_chunks": 99 if state["round"] == 2 else 0,
                "generated_inputs": 1 if state["round"] == 2 else 100,
            }
        }

    def http(request: httpx.Request) -> httpx.Response:
        body = state["originals"][request.url.path.split("/")[-2]]
        return httpx.Response(200, content=body, headers={"ETag": f'"{probe._hash(body)}"'})

    monkeypatch.setattr(probe, "_upload", upload)
    monkeypatch.setattr(probe, "_mapping_snapshot", mappings)
    monkeypatch.setattr(probe, "_source_chunks", chunks)
    monkeypatch.setattr(probe, "_plan", AsyncMock(return_value={"unchanged": 99, "modified": 1}))
    monkeypatch.setattr(probe, "_drain", drain)
    async with httpx.AsyncClient(transport=httpx.MockTransport(http), base_url="http://127.0.0.1:8011") as client:
        result = await probe._python_pair(
            runtime, create_autospec(probe.EmbeddingIngestionService, instance=True), client
        )
    assert result["citations"]["chunk_count"] == 100
    assert sum(row["model_input_changed"] for row in result["drift"]["observations"]) == 1
    runtime.adapter.embed.assert_not_called()


@pytest.mark.asyncio
async def test_partial_restart_stage_checks_partial_coverage_and_server_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Restart setup must return the exact partial mapping count and serializable PostgreSQL clock."""
    runtime = _runtime()
    record = {"source_id": "source", "source_version_id": "version"}
    started = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    connection = SimpleNamespace(execute=AsyncMock())
    connection.execute.return_value = SimpleNamespace(fetchone=AsyncMock(return_value={"started": started}))

    @asynccontextmanager
    async def transaction(*_args: Any, **_kwargs: Any) -> AsyncIterator[Any]:
        yield connection

    runtime.persistence._transaction = transaction
    runtime.persistence.embedding_coverage.return_value = EmbeddingCoverage(
        workspace_id="development",
        profile_id=runtime.profile.profile_id,
        profile_revision=runtime.profile.profile_revision,
        profile_fingerprint=runtime.profile.fingerprint,
        eligible_active_chunks=100,
        ready_embeddings=8,
        stale_embeddings=0,
        coverage_fraction=0.08,
        ready=False,
    )
    worker = SimpleNamespace(process_one=AsyncMock(return_value=True), statistics=lambda: {"processed_chunks": 8})
    monkeypatch.setattr(probe, "_upload", AsyncMock(return_value=record))
    monkeypatch.setattr(probe, "_mapping_snapshot", AsyncMock(return_value=[{}] * 8))
    monkeypatch.setattr(probe, "_worker", lambda *_args: worker)
    result, observed = await probe._partial_restart(runtime, create_autospec(httpx.AsyncClient, instance=True), [])
    assert result is record and observed["before_restart_mapping_count"] == 8
    assert observed["before_postmaster_start"] == started.isoformat()
    assert worker.process_one.call_args.kwargs == {"source_id": "source", "version_id": "version"}
    runtime.adapter.embed.assert_not_called()


def test_paired_cold_tenant_defaults_preserve_actual_formatted_inputs_for_edited_source() -> None:
    """The foreign cold baseline uses API-equivalent preparation for the exact edited bytes, not an earlier version."""
    payload = probe.markdown_fixture(edited=True)
    main = _prepared(payload, "delta-100.md", "edited-version")
    foreign = _prepared(payload, "delta-100.md", "foreign-version", workspace_id="delta-foreign")
    runtime = _runtime()
    main_candidates, foreign_candidates = _candidate_rows(main), _candidate_rows(foreign)
    assert len(main_candidates) == len(foreign_candidates) == 100
    assert {item.workspace_id for item in foreign_candidates} == {"delta-foreign"}
    main_keys = [probe._input_key(runtime, item) for item in main_candidates]
    foreign_keys = [probe._input_key(runtime, item) for item in foreign_candidates]
    assert main_keys == foreign_keys
    assert any("72 hours" in item.content for item in foreign_candidates)
    runtime.adapter.embed.assert_not_called()


@pytest.mark.asyncio
async def test_plan_reconstructs_both_versions_with_operator_private_affixes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retained hash-only manifest needs the operator settings for current and predecessor inputs alike."""
    runtime = _runtime()
    processing = DocumentProcessingSettings(
        native_model_guard=NativeModelGuardSettings(
            enabled=True,
            local_asset_directory=str(tmp_path),
            prefix="Private document prefix: ",
            suffix=" Private document suffix.",
            include_heading_path=True,
        )
    )

    def candidates(*, edited: bool, version: str) -> tuple[EmbeddingCandidate, ...]:
        prepared = _prepared(probe.markdown_fixture(edited=edited), "delta.md", version)
        # The persisted manifest retains affix hashes; offline reconstruction never loads native model assets.
        return tuple(
            item.model_copy(
                update={
                    "version_metadata": {**item.version_metadata, "document_processing": processing.safe_manifest()}
                }
            )
            for item in _candidate_rows(prepared)
        )

    previous = candidates(edited=False, version="baseline")
    current = candidates(edited=True, version="edited")
    known = {probe._input_key(runtime, item, processing=processing) for item in previous}
    requested = tuple(probe._input_key(runtime, item, processing=processing) for item in current)
    runtime.persistence.previous_source_chunks.return_value = previous
    monkeypatch.setattr(probe, "_candidates", AsyncMock(return_value=current))
    runtime.persistence.lookup_embedding_cache.side_effect = lambda *_args, keys: {
        key: (1.0,) + (0.0,) * 31 for key in keys if key in known
    }

    result = await probe._plan(
        runtime, probe._CONTEXT, {"source_id": "offline-source", "source_version_id": "edited"}, processing=processing
    )

    assert result == {
        "unchanged": 99,
        "modified": 1,
        "added": 0,
        "removed": 0,
        "reused_vectors": 99,
        "new_vectors": 1,
        "old_source_version": "baseline",
        "new_source_version": "edited",
        "skipped_reason": None,
        "verified_cache_key_count": 99,
    }
    assert runtime.persistence.lookup_embedding_cache.call_args.kwargs["keys"] == requested
    runtime.adapter.embed.assert_not_called()


def test_duplicated_markdown_section_preserves_exact_inputs_and_independent_occurrence_spans() -> None:
    """The appended duplicate shares a model input while retaining its own current citation coordinates."""
    runtime = _runtime()
    baseline = _candidate_rows(_prepared(probe.markdown_fixture(edited=True), "delta.md", "edited"))
    payload = probe.markdown_fixture(edited=True, duplicate=True)
    current = _candidate_rows(_prepared(payload, "delta.md", "duplicate"))
    baseline_keys = Counter(probe._input_key(runtime, item) for item in baseline)
    current_keys = Counter(probe._input_key(runtime, item) for item in current)

    assert len(baseline) == len(baseline_keys) == 100
    assert len(current) == 101 and len(current_keys) == 100
    assert baseline_keys <= current_keys
    duplicated_key = next(key for key, count in current_keys.items() if count == 2)
    occurrences = [item for item in current if probe._input_key(runtime, item) == duplicated_key]
    assert len(occurrences) == 2 and len({item.chunk_id for item in current}) == 101
    assert occurrences[0].content == occurrences[1].content
    first_span, second_span = (item.metadata["source_span"] for item in occurrences)
    assert first_span["end"] <= second_span["start"]
    normalized = payload.decode()
    for item in occurrences:
        span = item.metadata["source_span"]
        assert normalized[span["start"] : span["end"]] == item.content
    runtime.adapter.embed.assert_not_called()
