"""The evidence extension reuses real parsing and keeps failed versions unpublished."""

import hashlib
from pathlib import Path

import pytest

from apps.workbench.chunking.chunking_profiles import structural_token_profile
from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import ContentError, ContentScope, DocumentAsset
from apps.workbench.ingestion.ingestion import IngestionError, IngestionService, UploadInput
from apps.workbench.ingestion.tests.test_ingestion import _CONTEXT, _Repository


@pytest.mark.asyncio
@pytest.mark.parametrize("filename", ["original.txt", "original.md", "original.py"])
async def test_original_bytes_and_source_projection_remain_distinct(tmp_path: Path, filename: str) -> None:
    """A projected search passage cannot overwrite exact uploaded bytes or their source coordinates."""
    original = b"# Heading\r\n\r\n# retained comment\r\nprint('evidence')\r\n"
    if filename.endswith(".md"):
        original = b"# Heading\r\n\r\nFirst <!-- private original comment --> second.\r\n"
    repository = _Repository()
    store = LocalAssetStore(tmp_path / "originals")
    service = IngestionService(repository, profile=structural_token_profile(), asset_store=store)
    result = await service.ingest(
        _CONTEXT,
        upload=UploadInput(content=original, filename=filename, declared_mime=None, idempotency_key="original_once"),
    )
    version_id = result.job.effective_version_id
    assert version_id is not None
    graph = repository.content_graphs[version_id]
    assert len(graph.elements) >= 2
    assert len(graph.chunk_links) == result.job.chunk_count
    scope = ContentScope(workspace_id=graph.workspace_id, source_id=graph.source_id, version_id=graph.version_id)
    reopened = LocalAssetStore(tmp_path / "originals")
    assert reopened.read(scope=scope, asset=graph.assets[0]) == original
    assert graph.assets[0].content_sha256 == hashlib.sha256(original).hexdigest()
    source, version, chunks = repository.active[result.job.source_id]
    assert source.metadata["original_content_available"] is False
    assert version.metadata["original_content_available"] is False
    for link in graph.chunk_links:
        chunk = next(item for item in chunks if item.chunk_id == link.chunk_id)
        representation = next(
            item for item in graph.representations if item.representation_id == link.representation_id
        )
        assert representation.text == chunk.content
        assert representation.source_span is not None
        locator = representation.source_span
        assert link.original_excerpt == original.decode("utf-8-sig")[locator.start : locator.end]
        if filename.endswith(".md"):
            assert representation.projection_span is not None
            assert "private original comment" not in chunk.content
            assert "private original comment" in (link.original_excerpt or "")
    replay = await service.ingest(
        _CONTEXT,
        upload=UploadInput(content=original, filename=filename, declared_mime=None, idempotency_key="original_once"),
    )
    assert replay.replayed and len(repository.content_graphs) == 1
    assert len(list((tmp_path / "originals").rglob("*.blob"))) == 1


class _FailingCommit(LocalAssetStore):
    def commit(self, *, scope: ContentScope, asset: DocumentAsset) -> DocumentAsset:
        assert (asset.workspace_id, asset.source_id, asset.version_id) == (
            scope.workspace_id,
            scope.source_id,
            scope.version_id,
        )
        raise ContentError("ASSET_STORE_UNAVAILABLE")


@pytest.mark.asyncio
async def test_failed_asset_finalization_preserves_previous_active_source(tmp_path: Path) -> None:
    """Blob finalization failures stop before the existing SQL publisher can change a version."""
    repository = _Repository()
    first = await IngestionService(repository, profile=structural_token_profile()).ingest(
        _CONTEXT,
        upload=UploadInput(
            content=b"original source", filename="notes.txt", declared_mime=None, idempotency_key="create_once"
        ),
    )
    service = IngestionService(repository, profile=structural_token_profile(), asset_store=_FailingCommit(tmp_path))
    with pytest.raises(IngestionError) as failure:
        await service.ingest(
            _CONTEXT,
            upload=UploadInput(
                content=b"replacement source",
                filename="notes.txt",
                declared_mime=None,
                idempotency_key="replace_once",
                source_id=first.job.source_id,
                expected_active_version_id=first.job.effective_version_id,
            ),
        )
    assert failure.value.code == "DEPENDENCY_UNAVAILABLE"
    assert repository.active[first.job.source_id][1].version_id == first.job.effective_version_id
    assert repository.complete_calls == 1
    assert not repository.content_graphs
