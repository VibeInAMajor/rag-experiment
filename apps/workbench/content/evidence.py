"""Resolve version-bound metadata and verify bytes behind the existing workspace boundary."""

import asyncio
from hashlib import sha256

from apps.workbench.content.asset_store import AssetStorePort
from apps.workbench.content.content_models import ContentError, ContentScope, DocumentAsset, ResolvedEvidence
from apps.workbench.persistence.models import PersistencePort, WorkspaceContext


class EvidenceService:
    """Read only authorized records; missing or altered blobs never become successful citations."""

    def __init__(self, *, repository: PersistencePort | None, asset_store: AssetStorePort | None) -> None:
        self._repository = repository
        self._assets = asset_store
        self._workers = asyncio.Semaphore(2)

    async def ready(self, context: WorkspaceContext) -> bool:
        """Require explicit byte storage and the scoped metadata schema, independently from search."""
        if self._assets is None or self._repository is None:
            return False
        return bool(await asyncio.to_thread(self._assets.ready) and await self._repository.content_ready(context))

    def _repository_or_fail(self) -> PersistencePort:
        if self._assets is None or self._repository is None:
            raise ContentError("ASSET_STORE_UNAVAILABLE")
        return self._repository

    @staticmethod
    def _validate_scope(record: ResolvedEvidence, scope: ContentScope) -> None:
        records = (record.evidence, record.element, record.representation, record.asset)
        expected = (scope.workspace_id, scope.source_id, scope.version_id)
        for item in records:
            if item is not None and (item.workspace_id, item.source_id, item.version_id) != expected:
                raise ContentError("EVIDENCE_NOT_AVAILABLE")
        if record.evidence.element_id != record.element.element_id:
            raise ContentError("EVIDENCE_INCOMPLETE")
        if record.evidence.representation_id is not None and record.representation is None:
            raise ContentError("EVIDENCE_INCOMPLETE")
        if record.representation is not None and (
            record.representation.element_id != record.element.element_id
            or record.evidence.representation_id != record.representation.representation_id
        ):
            raise ContentError("EVIDENCE_INCOMPLETE")
        if record.evidence.asset_id is not None and (
            record.asset is None
            or record.evidence.asset_id != record.asset.asset_id
            or record.evidence.integrity_hash != record.asset.content_sha256
        ):
            raise ContentError("EVIDENCE_INCOMPLETE")
        if record.asset is not None and record.evidence.integrity_hash != record.asset.content_sha256:
            raise ContentError("EVIDENCE_INCOMPLETE")
        if (
            record.representation is not None
            and record.representation.asset_id is not None
            and (record.asset is None or record.representation.asset_id != record.asset.asset_id)
        ):
            raise ContentError("EVIDENCE_INCOMPLETE")

    def _asset_bytes(self, scope: ContentScope, asset: DocumentAsset) -> bytes:
        assets = self._assets
        if assets is None:
            raise ContentError("ASSET_STORE_UNAVAILABLE")
        # A visible SQL reference authorizes idempotent repair after a staging crash.
        committed = assets.commit(scope=scope, asset=asset)
        return assets.read(scope=scope, asset=committed)

    async def _bytes(self, record: ResolvedEvidence, scope: ContentScope) -> bytes:
        self._validate_scope(record, scope)
        if record.asset is not None:
            async with self._workers:
                work = asyncio.create_task(asyncio.to_thread(self._asset_bytes, scope, record.asset))
                try:
                    content = await asyncio.shield(work)
                except asyncio.CancelledError:
                    # Keep the admission slot until the owned filesystem worker has finished.
                    await work
                    raise
        elif record.representation is not None and record.representation.text is not None:
            content = record.representation.text.encode("utf-8")
        else:
            raise ContentError("EVIDENCE_INCOMPLETE")
        if sha256(content).hexdigest() != record.evidence.integrity_hash:
            raise ContentError("ASSET_INTEGRITY_ERROR")
        return content

    async def resolve(
        self, context: WorkspaceContext, *, source_id: str, version_id: str, evidence_id: str
    ) -> tuple[ResolvedEvidence, bytes]:
        """Resolve exactly the requested historical version, without following the active pointer."""
        repository = self._repository_or_fail()
        scope = ContentScope(workspace_id=context.workspace_id, source_id=source_id, version_id=version_id)
        record = await repository.get_evidence(
            context, source_id=source_id, version_id=version_id, evidence_id=evidence_id
        )
        if record.evidence.evidence_id != evidence_id:
            raise ContentError("EVIDENCE_INCOMPLETE")
        return record, await self._bytes(record, scope)

    async def list_chunk(
        self, context: WorkspaceContext, *, source_id: str, version_id: str, chunk_id: str
    ) -> list[ResolvedEvidence]:
        """Return linked representations only after verifying every referenced byte identity."""
        repository = self._repository_or_fail()
        scope = ContentScope(workspace_id=context.workspace_id, source_id=source_id, version_id=version_id)
        records = await repository.list_chunk_evidence(
            context, source_id=source_id, version_id=version_id, chunk_id=chunk_id
        )
        if not records:
            raise ContentError("EVIDENCE_NOT_AVAILABLE")
        if len(records) > 256:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        verified_assets: set[tuple[str, str]] = set()
        metadata_bytes = 0
        for record in records:
            self._validate_scope(record, scope)
            metadata_bytes += len(record.model_dump_json().encode("utf-8"))
            if metadata_bytes > 2_097_152:
                raise ContentError("CONTENT_CONTRACT_VIOLATION")
            key = (record.asset.storage_ref, record.asset.content_sha256) if record.asset is not None else None
            if key is None or key not in verified_assets:
                await self._bytes(record, scope)
            if key is not None:
                verified_assets.add(key)
        return records
