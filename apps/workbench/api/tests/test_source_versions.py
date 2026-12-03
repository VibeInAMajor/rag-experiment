"""Version history and exact-original downloads share the existing scoped byte boundary."""

from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from apps.workbench.api.application import create_app
from apps.workbench.configuration.config import ApiSettings
from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import ContentError, ContentScope
from apps.workbench.persistence.models import SourceVersionPage, SourceVersionRecord, VersionOriginal, WorkspaceContext
from apps.workbench.testing.persistence import _DatabaseProbe

_VERSIONS = "/api/v1/workspaces/development/sources/source/versions"
_OLD = b"# Immutable first original\r\n"
_NEW = b"# Updated original\n# source comment\n"


class _VersionRepository(_DatabaseProbe):
    def __init__(self, originals: list[VersionOriginal]) -> None:
        super().__init__()
        self.originals = {item.version_id: item for item in originals}
        self.history = [
            SourceVersionRecord(
                version_id=item.version_id,
                status="active" if index == 0 else "superseded",
                created_at=f"2026-12-0{3 - index}T00:00:00+00:00",
                content_sha256=item.content_sha256,
                original_asset=item.asset,
                original_byte_length=item.asset.byte_length,
            )
            for index, item in enumerate(reversed(originals))
        ]
        self.history.append(
            SourceVersionRecord(version_id="legacy", status="superseded", created_at="2026-12-01T00:00:00+00:00")
        )

    async def content_ready(self, context: WorkspaceContext) -> bool:
        """Expose only the known test workspace's content metadata."""
        return context.workspace_id == "development"

    async def list_source_versions(
        self, context: WorkspaceContext, *, source_id: str, limit: int = 25, after_version_id: str | None = None
    ) -> SourceVersionPage:
        """Simulate a scoped immutable version keyset with one explicit legacy row."""
        if context.workspace_id != "development" or source_id != "source":
            raise ContentError("EVIDENCE_NOT_AVAILABLE")
        start = 0
        if after_version_id is not None:
            indices = [index for index, item in enumerate(self.history) if item.version_id == after_version_id]
            if not indices:
                raise ContentError("EVIDENCE_VERSION_MISMATCH")
            start = indices[0] + 1
        items = self.history[start : start + limit]
        return SourceVersionPage(
            workspace_id=context.workspace_id,
            source_id=source_id,
            items=items,
            next_after_version_id=items[-1].version_id if start + limit < len(self.history) else None,
        )

    async def get_version_original(
        self, context: WorkspaceContext, *, source_id: str, version_id: str
    ) -> VersionOriginal:
        """Return exact version metadata, independently from mutable current source names."""
        if context.workspace_id != "development" or source_id != "source" or version_id not in self.originals:
            raise ContentError("EVIDENCE_NOT_AVAILABLE")
        return self.originals[version_id]


@pytest.fixture
def version_storage(tmp_path: Path) -> tuple[LocalAssetStore, _VersionRepository]:
    """Retain two real distinct originals and their immutable historical filenames."""
    store = LocalAssetStore(root=tmp_path)
    originals = []
    for version_id, filename, content in (
        ("version-one", "Первый документ.md", _OLD),
        ("version-two", "renamed.py", _NEW),
    ):
        scope = ContentScope(workspace_id="development", source_id="source", version_id=version_id)
        asset = store.put_staged(scope=scope, content=content, media_type="text/plain")
        asset = store.commit(scope=scope, asset=asset)
        originals.append(
            VersionOriginal(**scope.model_dump(), content_sha256=asset.content_sha256, filename=filename, asset=asset)
        )
    return store, _VersionRepository(originals)


def test_version_history_downloads_both_exact_originals_with_original_names(
    version_storage: tuple[LocalAssetStore, _VersionRepository],
) -> None:
    """History pages preserve hashes and original filenames while returning each version's actual bytes."""
    store, repository = version_storage
    with TestClient(
        create_app(settings=ApiSettings(), persistence=repository, asset_store=store), base_url="http://127.0.0.1:8011"
    ) as client:
        first = client.get(_VERSIONS, params={"limit": 1})
        assert first.status_code == 200, first.text
        assert first.headers["cache-control"] == "no-store"
        assert first.json()["items"][0]["version_id"] == "version-two"
        assert first.json()["items"][0]["original_available"] is True
        assert "original_asset" not in first.text and "storage_ref" not in first.text
        second = client.get(_VERSIONS, params={"limit": 1, "after_version_id": first.json()["next_after_version_id"]})
        assert second.json()["items"][0]["version_id"] == "version-one"
        for version_id, expected in (("version-one", _OLD), ("version-two", _NEW)):
            original = client.get(f"{_VERSIONS}/{version_id}/original")
            assert original.status_code == 200 and original.content == expected
            assert original.headers["etag"] == f'"{repository.originals[version_id].content_sha256}"'
            assert original.headers["content-type"] == "application/octet-stream"
            assert original.headers["x-content-type-options"] == "nosniff"
            assert original.headers["cache-control"] == "no-store"
        old = client.get(f"{_VERSIONS}/version-one/original")
        assert "filename*=UTF-8''" + quote("Первый документ.md", safe="") in old.headers["content-disposition"]
        legacy = client.get(_VERSIONS, params={"after_version_id": "version-one"}).json()["items"][0]
        assert legacy["content_sha256"] is None and legacy["original_available"] is False
        assert client.get(f"{_VERSIONS}/legacy/original").status_code == 404


def test_history_remains_visible_when_byte_store_is_disabled(
    version_storage: tuple[LocalAssetStore, _VersionRepository],
) -> None:
    """Persisted versions remain inspectable while unavailable bytes never receive a download promise."""
    _store, repository = version_storage
    with TestClient(
        create_app(settings=ApiSettings(), persistence=repository), base_url="http://127.0.0.1:8011"
    ) as client:
        history = client.get(_VERSIONS)
        assert history.status_code == 200 and len(history.json()["items"]) == 3
        assert all(not item["original_available"] for item in history.json()["items"])
        failed = client.get(f"{_VERSIONS}/version-one/original")
        assert failed.status_code == 503 and failed.json()["error"]["code"] == "ASSET_STORE_UNAVAILABLE"


@pytest.mark.parametrize("failure", ["missing", "altered"])
def test_original_availability_is_observed_and_download_fails_closed(
    version_storage: tuple[LocalAssetStore, _VersionRepository], tmp_path: Path, failure: str
) -> None:
    """A missing or modified original is marked unavailable and cannot produce a successful download."""
    store, repository = version_storage
    blob = next(path for path in tmp_path.rglob("*.blob") if path.read_bytes() == _NEW)
    if failure == "missing":
        blob.unlink()
    else:
        blob.write_bytes(b"changed")
    with TestClient(
        create_app(settings=ApiSettings(), persistence=repository, asset_store=store), base_url="http://127.0.0.1:8011"
    ) as client:
        items = client.get(_VERSIONS).json()["items"]
        assert items[0]["original_available"] is False and items[1]["original_available"] is True
        response = client.get(f"{_VERSIONS}/version-two/original")
        assert response.status_code == (409 if failure == "missing" else 503)
        assert _NEW not in response.content


def test_version_original_scope_ranges_and_pagination_policy(
    version_storage: tuple[LocalAssetStore, _VersionRepository],
) -> None:
    """Scoped routes keep the existing CORS/range boundary and reject ambiguous pagination."""
    store, repository = version_storage
    with TestClient(
        create_app(settings=ApiSettings(), persistence=repository, asset_store=store), base_url="http://127.0.0.1:8011"
    ) as client:
        url = f"{_VERSIONS}/version-one/original"
        ranged = client.get(url, headers={"Range": "bytes=0-2", "Origin": "http://127.0.0.1:4173"})
        assert ranged.status_code == 206 and ranged.content == _OLD[:3]
        assert ranged.headers["content-range"] == f"bytes 0-2/{len(_OLD)}"
        assert "Content-Disposition" in ranged.headers["access-control-expose-headers"]
        for query in (
            "?limit=101",
            "?after_version_id=",
            "?after_version_id=missing",
            "?limit=1&limit=2",
            "?cursor=wrong",
        ):
            assert client.get(_VERSIONS + query).status_code in {400, 409, 422}
        assert client.get(_VERSIONS.replace("/development/", "/foreign/")).status_code == 404
        assert client.get(_VERSIONS.replace("/source/", "/foreign-source/")).status_code == 404
        assert client.get(f"{_VERSIONS}/missing/original").status_code == 404


def test_forged_crop_and_unsafe_filename_cannot_escape_the_original_contract(
    version_storage: tuple[LocalAssetStore, _VersionRepository],
) -> None:
    """Port responses are revalidated; header filenames cannot inject paths or new headers."""
    store, repository = version_storage
    original = repository.originals["version-one"]
    repository.originals["version-one"] = original.model_copy(
        update={"asset": original.asset.model_copy(update={"derivation_parent_asset_id": "parent"})}
    )
    repository.originals["version-two"] = repository.originals["version-two"].model_copy(
        update={"filename": "../bad\r\nX-Injected: yes.py"}
    )
    with TestClient(
        create_app(settings=ApiSettings(), persistence=repository, asset_store=store), base_url="http://127.0.0.1:8011"
    ) as client:
        cropped = client.get(f"{_VERSIONS}/version-one/original")
        assert cropped.status_code == 409 and "original" not in cropped.json()
        safe = client.get(f"{_VERSIONS}/version-two/original")
        assert safe.status_code == 200 and safe.content == _NEW
        assert "X-Injected" not in safe.headers and "original-version-two.bin" in safe.headers["content-disposition"]
