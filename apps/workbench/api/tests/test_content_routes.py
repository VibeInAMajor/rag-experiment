"""Evidence HTTP preserves exact version ownership, byte integrity and disclosed inference."""

import asyncio
from hashlib import sha256
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from apps.workbench.api.application import create_app
from apps.workbench.configuration.config import ApiSettings
from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import (
    ContentError,
    ContentRepresentation,
    ContentScope,
    DocumentAsset,
    DocumentElement,
    EvidenceReference,
    ResolvedEvidence,
)
from apps.workbench.content.evidence import EvidenceService
from apps.workbench.persistence.models import WorkspaceContext
from apps.workbench.testing.persistence import _DatabaseProbe

_SCOPE = ContentScope(workspace_id="development", source_id="source", version_id="version-one")
_VERSIONS = "/api/v1/workspaces/development/sources/source/versions/"
_CHUNK = _VERSIONS + "version-one/chunks/chunk/evidence"
_CONTENT = _VERSIONS + "version-one/evidence/original/content"
_ORIGINAL = b"\x00\xffimmutable original\r\n"


def _record(asset: DocumentAsset) -> ResolvedEvidence:
    scope = _SCOPE.model_dump()
    return ResolvedEvidence(
        evidence=EvidenceReference(
            **scope,
            evidence_id="original",
            element_id="element",
            representation_id="raw",
            asset_id=asset.asset_id,
            processing_revision="parser-v1",
            integrity_hash=asset.content_sha256,
        ),
        element=DocumentElement(
            **scope, element_id="element", kind="diagram", sequence=0, processing_revision="parser-v1"
        ),
        representation=ContentRepresentation(
            **scope,
            representation_id="raw",
            element_id="element",
            representation_kind="original_source",
            encoding="binary",
            content_type="application/octet-stream",
            asset_id=asset.asset_id,
            provenance_kind="direct_source",
            processor_id="source-upload",
            processor_revision="v1",
        ),
        asset=asset,
    )


class _EvidenceRepository(_DatabaseProbe):
    def __init__(self, records: list[ResolvedEvidence]) -> None:
        super().__init__()
        self.records = records
        self.content_available = True
        self.lookup_calls = 0

    async def content_ready(self, context: WorkspaceContext) -> bool:
        """Expose the content schema independently from lexical readiness."""
        return context.workspace_id == "development" and self.content_available

    async def asset_referenced(self, context: WorkspaceContext, *, scope: ContentScope, storage_ref: str) -> bool:
        """Keep existing referenced bytes outside the cleanup candidate set."""
        return any(
            item.asset is not None
            and item.asset.workspace_id == context.workspace_id == scope.workspace_id
            and item.asset.storage_ref == storage_ref
            for item in self.records
        )

    async def get_evidence(
        self, context: WorkspaceContext, *, source_id: str, version_id: str, evidence_id: str
    ) -> ResolvedEvidence:
        """Simulate the scoped immutable metadata port, including historical mismatches."""
        self.lookup_calls += 1
        for record in self.records:
            evidence = record.evidence
            if (context.workspace_id, source_id, evidence_id) == (
                evidence.workspace_id,
                evidence.source_id,
                evidence.evidence_id,
            ):
                if version_id != evidence.version_id:
                    raise ContentError("EVIDENCE_VERSION_MISMATCH")
                return record
        raise ContentError("EVIDENCE_NOT_AVAILABLE")

    async def list_chunk_evidence(
        self, context: WorkspaceContext, *, source_id: str, version_id: str, chunk_id: str
    ) -> list[ResolvedEvidence]:
        """Only the known linked chunk has evidence; historic unlinked chunks stay unavailable."""
        if chunk_id != "chunk":
            return []
        await self.get_evidence(context, source_id=source_id, version_id=version_id, evidence_id="original")
        return self.records


@pytest.fixture
def evidence_storage(tmp_path: Path) -> tuple[LocalAssetStore, _EvidenceRepository]:
    """Retain a real byte root separately from each HTTP application lifetime."""
    store = LocalAssetStore(root=tmp_path)
    asset = store.put_staged(content=_ORIGINAL, scope=_SCOPE, media_type="application/octet-stream")
    asset = store.commit(scope=_SCOPE, asset=asset)
    return store, _EvidenceRepository([_record(asset)])


def test_original_bytes_survive_new_application_and_store(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository], tmp_path: Path
) -> None:
    """A restarted API/store returns identical bytes and no private storage location."""
    store, repository = evidence_storage
    for assets in (store, LocalAssetStore(root=tmp_path)):
        app = create_app(settings=ApiSettings(), persistence=repository, asset_store=assets)
        with TestClient(app, base_url="http://127.0.0.1:8011") as client:
            metadata = client.get(_CHUNK)
            assert metadata.status_code == 200, metadata.text
            assert "storage_ref" not in metadata.text and str(tmp_path) not in metadata.text
            assert metadata.headers["cache-control"] == "no-store"
            assert metadata.json()["items"][0]["asset"]["content_sha256"] == sha256(_ORIGINAL).hexdigest()
            content = client.get(_CONTENT)
            assert content.status_code == 200 and content.content == _ORIGINAL
            assert content.headers["content-type"] == "application/octet-stream"
            assert content.headers["content-disposition"].startswith("attachment;")
            assert content.headers["x-content-type-options"] == "nosniff"
            assert content.headers["cache-control"] == "no-store"
            assert client.get("/api/v1/capabilities").json()["features"]["original_evidence"] is True


def test_multiple_representations_keep_occurrence_and_inferred_trust(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository],
) -> None:
    """API metadata keeps an original, parse and unverified model description distinguishable."""
    store, repository = evidence_storage
    original = repository.records[0]
    for kind, provenance, status in (
        ("retrieval_projection", "deterministic_parse", "ready"),
        ("model_description", "model_inferred", "unverified"),
    ):
        representation = ContentRepresentation.model_validate(
            {
                **_SCOPE.model_dump(),
                "representation_id": kind,
                "element_id": "element",
                "representation_kind": kind,
                "text": kind,
                "provenance_kind": provenance,
                "processor_id": "fake-producer",
                "processor_revision": "v1",
                "status": status,
                "verification_state": "unverified" if status == "unverified" else "observed",
            }
        )
        repository.records.append(
            ResolvedEvidence(
                evidence=EvidenceReference(
                    **_SCOPE.model_dump(),
                    evidence_id=kind,
                    element_id="element",
                    representation_id=kind,
                    processing_revision="v1",
                    integrity_hash=sha256(kind.encode()).hexdigest(),
                ),
                element=original.element,
                representation=representation,
            )
        )
    app = create_app(settings=ApiSettings(), persistence=repository, asset_store=store)
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        response = client.get(_CHUNK)
        assert response.status_code == 200, response.text
        items = response.json()["items"]
        assert len(items) == 3
        assert {item["element"]["element_id"] for item in items} == {"element"}
        inference = items[2]["representation"]
        assert inference["provenance_kind"] == "model_inferred"
        assert inference["status"] == inference["verification_state"] == "unverified"


@pytest.mark.parametrize("alteration", ["missing", "altered"])
def test_unavailable_blob_is_not_a_successful_citation(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository], tmp_path: Path, alteration: str
) -> None:
    """Both metadata citation and byte reads fail closed after the exact blob is lost or changed."""
    store, repository = evidence_storage
    blob = next(tmp_path.rglob("*.blob"))
    if alteration == "missing":
        blob.unlink()
    else:
        blob.write_bytes(b"changed")
    app = create_app(settings=ApiSettings(), persistence=repository, asset_store=store)
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        for path in (_CHUNK, _CONTENT):
            response = client.get(path)
            assert response.status_code in {409, 503}, response.text
            assert response.json()["error"]["code"] in {"EVIDENCE_INCOMPLETE", "ASSET_INTEGRITY_ERROR"}
            assert _ORIGINAL not in response.content and str(tmp_path) not in response.text


def test_scope_mismatch_historical_version_and_unlinked_chunk(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository],
) -> None:
    """Unknown/foreign IDs return no bytes; historical IDs never redirect to a newer version."""
    store, repository = evidence_storage
    app = create_app(settings=ApiSettings(), persistence=repository, asset_store=store)
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        for path, status, code in (
            (_CONTENT.replace("development", "foreign"), 404, "WORKSPACE_NOT_FOUND"),
            (_CONTENT.replace("original/content", "unknown/content"), 404, "EVIDENCE_NOT_AVAILABLE"),
            (_CONTENT.replace("version-one", "version-two"), 409, "EVIDENCE_VERSION_MISMATCH"),
            (_CHUNK.replace("chunks/chunk/", "chunks/historic/"), 404, "EVIDENCE_NOT_AVAILABLE"),
        ):
            response = client.get(path)
            assert response.status_code == status, response.text
            assert response.json()["error"]["code"] == code
            assert _ORIGINAL not in response.content
        assert client.get(_CONTENT).content == _ORIGINAL


def test_ranges_are_verified_and_bounded(evidence_storage: tuple[LocalAssetStore, _EvidenceRepository]) -> None:
    """A single valid range reads exact bytes; invalid and multipart ranges use safe 422 errors."""
    store, repository = evidence_storage
    app = create_app(settings=ApiSettings(), persistence=repository, asset_store=store)
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        response = client.get(_CONTENT, headers={"Range": "bytes=1-4"})
        assert response.status_code == 206 and response.content == _ORIGINAL[1:5]
        assert response.headers["content-range"] == f"bytes 1-4/{len(_ORIGINAL)}"
        for value in ("bytes=-1", "bytes=3-1", "bytes=0-99999999", "bytes=0-1,3-4"):
            response = client.get(_CONTENT, headers={"Range": value})
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "CONTENT_CONTRACT_VIOLATION"
        repeated = client.get(_CONTENT, headers=[("Range", "bytes=0-1"), ("Range", "bytes=3-4")])
        assert repeated.status_code == 422
        operation = app.openapi()["paths"][
            "/api/v1/workspaces/{workspace_id}/sources/{source_id}/versions/{version_id}/evidence/{evidence_id}/content"
        ]["get"]
        assert "422" in operation["responses"]


def test_evidence_range_cors_uses_existing_origin_allowlist(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository],
) -> None:
    """Trusted browser clients can request a bounded range and inspect its integrity headers."""
    store, repository = evidence_storage
    app = create_app(settings=ApiSettings(), persistence=repository, asset_store=store)
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        origin = "http://127.0.0.1:4173"
        headers = {"Origin": origin, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "Range"}
        preflight = client.options(_CONTENT, headers=headers)
        assert preflight.status_code == 200
        assert "Range" in preflight.headers["access-control-allow-headers"]
        assert client.options("/api/v1/capabilities", headers=headers).status_code == 403
        headers["Origin"] = "https://foreign.example"
        assert client.options(_CONTENT, headers=headers).status_code == 403
        response = client.get(_CONTENT, headers={"Origin": origin, "Range": "bytes=1-4"})
        assert response.status_code == 206 and response.content == _ORIGINAL[1:5]
        assert response.headers["access-control-allow-origin"] == origin
        assert {"Content-Range", "ETag", "Accept-Ranges"} <= {
            name.strip() for name in response.headers["access-control-expose-headers"].split(",")
        }


def test_feature_requires_explicit_store_and_scoped_schema(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository],
) -> None:
    """A configured path alone cannot certify an unavailable metadata schema or byte root."""
    store, repository = evidence_storage
    repository.content_available = False
    for assets in (None, store):
        app = create_app(settings=ApiSettings(), persistence=repository, asset_store=assets)
        with TestClient(app, base_url="http://127.0.0.1:8011") as client:
            assert "original_evidence" not in client.get("/api/v1/capabilities").json()["features"]
            if assets is None:
                response = client.get(_CONTENT)
                assert response.status_code == 503
                assert response.json()["error"]["code"] == "ASSET_STORE_UNAVAILABLE"


@pytest.mark.asyncio
async def test_repeated_asset_links_verify_bytes_once(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Many links to one asset cannot multiply full-file verification work within a request."""
    store, repository = evidence_storage
    record = repository.records[0]
    repository.records.append(
        record.model_copy(update={"evidence": record.evidence.model_copy(update={"evidence_id": "second-reference"})})
    )
    reads = []
    read = store.read

    def measured_read(*, scope: ContentScope, asset: DocumentAsset) -> bytes:
        reads.append(asset.asset_id)
        return read(scope=scope, asset=asset)

    monkeypatch.setattr(store, "read", measured_read)
    service = EvidenceService(repository=repository, asset_store=store)
    records = await service.list_chunk(
        WorkspaceContext(workspace_id="development"), source_id="source", version_id="version-one", chunk_id="chunk"
    )
    assert len(records) == 2 and len(reads) == 1


def test_implicit_asset_reference_cannot_bypass_integrity_dedup(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository],
) -> None:
    """Every reference hash must match even when bytes were already verified for another reference."""
    store, repository = evidence_storage
    record = repository.records[0]
    # Simulate a malformed persistence producer bypassing the frozen aggregate validator.
    repository.records.append(
        record.model_copy(
            update={
                "evidence": record.evidence.model_copy(
                    update={"evidence_id": "mismatched-reference", "asset_id": None, "integrity_hash": "0" * 64}
                )
            }
        )
    )
    app = create_app(settings=ApiSettings(), persistence=repository, asset_store=store)
    with TestClient(app, base_url="http://127.0.0.1:8011") as client:
        response = client.get(_CHUNK)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "EVIDENCE_INCOMPLETE"
        assert "items" not in response.json()


@pytest.mark.asyncio
async def test_cancelled_read_keeps_admission_until_worker_finishes(
    evidence_storage: tuple[LocalAssetStore, _EvidenceRepository], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelling a slow filesystem request cannot admit an unbounded number of background reads."""
    store, repository = evidence_storage
    release = Event()
    two_started = Event()
    third_started = Event()
    reads: list[str] = []
    read = store.read

    def blocking_read(*, scope: ContentScope, asset: DocumentAsset) -> bytes:
        reads.append(asset.asset_id)
        if len(reads) >= 2:
            two_started.set()
        if len(reads) >= 3:
            third_started.set()
        if not release.wait(timeout=5):
            raise ContentError("ASSET_STORE_UNAVAILABLE")
        return read(scope=scope, asset=asset)

    monkeypatch.setattr(store, "read", blocking_read)
    service = EvidenceService(repository=repository, asset_store=store)

    async def resolve() -> tuple[ResolvedEvidence, bytes]:
        return await service.resolve(
            WorkspaceContext(workspace_id="development"),
            source_id="source",
            version_id="version-one",
            evidence_id="original",
        )

    tasks = [asyncio.create_task(resolve()) for _ in range(3)]
    try:
        assert await asyncio.to_thread(two_started.wait, 2)
        tasks[0].cancel()
        assert not await asyncio.to_thread(third_started.wait, 0.05)
    finally:
        release.set()
        results = await asyncio.gather(*tasks, return_exceptions=True)
    assert isinstance(results[0], asyncio.CancelledError)
    assert len(reads) == 3


def test_evidence_storage_configuration_is_private_and_explicit(tmp_path: Path) -> None:
    """An absolute private root is opt-in and cannot point inside served application assets."""
    assert ApiSettings.from_env({}).asset_root is None
    assert ApiSettings.from_env({"WORKBENCH_ASSET_ROOT": str(tmp_path)}).asset_root == str(tmp_path)
    web = Path(__file__).resolve().parents[2] / "web"
    for path in (web / "public" / "evidence", web / "dist", Path("relative-assets")):
        with pytest.raises(ValidationError):
            ApiSettings(asset_root=str(path))
