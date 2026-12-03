"""Exact originals survive a new store instance; missing or foreign bytes fail closed."""

import os
from hashlib import sha256
from pathlib import Path
from time import time

import pytest

from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import ContentError, ContentScope


def _scope(workspace: str = "workspace", version: str = "version") -> ContentScope:
    return ContentScope(workspace_id=workspace, source_id="source", version_id=version)


@pytest.mark.parametrize(
    ("content", "media_type"),
    [
        (b"%PDF-1.7\x00\xff\r\nimmutable original bytes", "application/pdf"),
        (b"flowchart LR\r\n  A[Original] --> B[Evidence]\r\n%% exact comment\r\n", "text/plain"),
    ],
)
def test_exact_original_roundtrip_after_staging_crash_and_store_restart(
    tmp_path: Path, content: bytes, media_type: str
) -> None:
    """Retained staged refs recover exact binary and Mermaid bytes after reopening."""
    scope = _scope()
    store = LocalAssetStore(root=tmp_path)
    asset = store.put_staged(
        content=content, scope=scope, media_type=media_type, expected_sha256=sha256(content).hexdigest()
    )
    with pytest.raises(ContentError, match="EVIDENCE_INCOMPLETE"):
        store.read(scope=scope, asset=asset)
    recovered = LocalAssetStore(root=tmp_path)
    committed = recovered.commit(scope=scope, asset=asset)
    assert recovered.commit(scope=scope, asset=asset) == committed
    assert recovered.stat(scope=scope, asset=asset).storage_state == "committed"
    restarted = LocalAssetStore(root=tmp_path)
    assert restarted.read(scope=scope, asset=asset) == content
    assert restarted.read(scope=scope, asset=asset, start=1, end=4) == content[1:4]


def test_equal_hashes_never_grant_foreign_workspace_or_new_version_access(tmp_path: Path) -> None:
    """Equal bytes have separate authorized objects across tenant and version scopes."""
    store = LocalAssetStore(root=tmp_path)
    first = store.put_staged(content=b"same bytes", scope=_scope(), media_type="text/plain")
    second = store.put_staged(content=b"same bytes", scope=_scope("foreign"), media_type="text/plain")
    store.commit(scope=_scope(), asset=first)
    store.commit(scope=_scope("foreign"), asset=second)
    assert first.content_sha256 == second.content_sha256
    assert first.storage_ref != second.storage_ref
    with pytest.raises(ContentError, match="EVIDENCE_NOT_AVAILABLE"):
        store.read(scope=_scope("foreign"), asset=first)
    with pytest.raises(ContentError, match="EVIDENCE_NOT_AVAILABLE"):
        store.read(scope=_scope(version="new-version"), asset=first)


def test_hash_mismatch_and_byte_limit_fail_before_creating_a_stage(tmp_path: Path) -> None:
    """Unverified or excessive source bytes never enter durable staging."""
    store = LocalAssetStore(root=tmp_path, max_asset_bytes=16)
    with pytest.raises(ContentError, match="CONTENT_CONTRACT_VIOLATION"):
        store.put_staged(content=b"original", scope=_scope(), media_type="text/plain", expected_sha256="0" * 64)
    with pytest.raises(ContentError, match="CONTENT_CONTRACT_VIOLATION"):
        store.put_staged(content=b"x" * 17, scope=_scope(), media_type="text/plain")
    assert list(tmp_path.iterdir()) == []


def test_missing_and_tampered_blob_never_return_a_successful_range(tmp_path: Path) -> None:
    """Even a tiny requested range requires integrity of the entire original."""
    store = LocalAssetStore(root=tmp_path)
    asset = store.put_staged(content=b"original", scope=_scope(), media_type="text/plain")
    store.commit(scope=_scope(), asset=asset)
    blob = next(tmp_path.rglob("*.blob"))
    blob.write_bytes(b"tampered")
    with pytest.raises(ContentError, match="ASSET_INTEGRITY_ERROR"):
        store.read(scope=_scope(), asset=asset, start=0, end=1)
    with pytest.raises(ContentError, match="ASSET_INTEGRITY_ERROR"):
        store.commit(scope=_scope(), asset=asset)
    blob.unlink()
    with pytest.raises(ContentError, match="EVIDENCE_INCOMPLETE"):
        store.read(scope=_scope(), asset=asset)


def test_forged_storage_reference_cannot_traverse_paths(tmp_path: Path) -> None:
    """Constructed unsafe references are refused again at the filesystem boundary."""
    store = LocalAssetStore(root=tmp_path)
    asset = store.put_staged(content=b"original", scope=_scope(), media_type="text/plain")
    forged = asset.model_copy(update={"storage_ref": "../../outside"})
    with pytest.raises(ContentError, match="CONTENT_CONTRACT_VIOLATION"):
        store.commit(scope=_scope(), asset=forged)


def _directory_link(target: Path, link: Path) -> None:
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_symlink_or_windows_junction_root_and_subdirectory_are_refused(tmp_path: Path) -> None:
    """Native link traversal fails closed without writing to its destination."""
    target = tmp_path / "outside"
    target.mkdir()
    link = tmp_path / "linked-root"
    _directory_link(target, link)
    with pytest.raises(ContentError, match="ASSET_STORE_UNAVAILABLE"):
        LocalAssetStore(root=link)
    store = LocalAssetStore(root=tmp_path / "private")
    workspace_directory = tmp_path / "private" / sha256(b"workspace").hexdigest()
    _directory_link(target, workspace_directory)
    with pytest.raises(ContentError, match="ASSET_STORE_UNAVAILABLE"):
        store.put_staged(content=b"original", scope=_scope(), media_type="text/plain")
    assert list(target.iterdir()) == []


def test_cleanup_is_dry_run_requires_grace_and_preserves_all_referenced_states(tmp_path: Path) -> None:
    """Explicit cleanup preserves referenced originals and recent stages."""
    store = LocalAssetStore(root=tmp_path)
    retained_content = b"retained"
    retained = store.put_staged(content=retained_content, scope=_scope(), media_type="text/plain")
    abandoned = store.put_staged(content=b"abandoned", scope=_scope(), media_type="text/plain")
    fresh = store.put_staged(content=b"fresh", scope=_scope(), media_type="text/plain")
    store.commit(scope=_scope(), asset=retained)
    for path in tmp_path.rglob("*"):
        if path.is_file() and not path.name.startswith(fresh.storage_ref):
            os.utime(path, (time() - 90_000, time() - 90_000))

    def referenced(ref: str) -> bool:
        return ref == retained.storage_ref

    assert store.collect_orphans(scope=_scope(), is_referenced=referenced) == (abandoned.storage_ref,)
    assert store.stat(scope=_scope(), asset=abandoned).storage_state == "staged"
    assert store.collect_orphans(scope=_scope(), is_referenced=referenced, dry_run=False) == (abandoned.storage_ref,)
    with pytest.raises(ContentError, match="EVIDENCE_INCOMPLETE"):
        store.stat(scope=_scope(), asset=abandoned)
    assert store.read(scope=_scope(), asset=retained) == retained_content
    assert store.stat(scope=_scope(), asset=fresh).storage_state == "staged"
    with pytest.raises(ContentError, match="CONTENT_CONTRACT_VIOLATION"):
        store.collect_orphans(scope=_scope(), is_referenced=referenced, grace_seconds=0)


def test_cleanup_rechecks_references_and_never_deletes_on_unknown_authority(tmp_path: Path) -> None:
    """A new durable reference discovered before deletion retains its staged object."""
    store = LocalAssetStore(root=tmp_path)
    asset = store.put_staged(content=b"original", scope=_scope(), media_type="text/plain")
    staged = next(tmp_path.rglob("*.staged"))
    os.utime(staged, (time() - 90_000, time() - 90_000))
    decisions = iter((False, True))
    assert store.collect_orphans(scope=_scope(), is_referenced=lambda _ref: next(decisions), dry_run=False) == ()
    assert store.stat(scope=_scope(), asset=asset).storage_state == "staged"


def test_discard_is_idempotent_for_stages_and_cannot_delete_committed_originals(tmp_path: Path) -> None:
    """Upload failure cleanup cannot remove an already committed original."""
    store = LocalAssetStore(root=tmp_path)
    asset = store.put_staged(content=b"original", scope=_scope(), media_type="text/plain")
    store.discard(scope=_scope(), asset=asset)
    store.discard(scope=_scope(), asset=asset)
    retained_content = b"retained"
    asset = store.put_staged(content=retained_content, scope=_scope(), media_type="text/plain")
    store.commit(scope=_scope(), asset=asset)
    with pytest.raises(ContentError, match="EVIDENCE_INCOMPLETE"):
        store.discard(scope=_scope(), asset=asset)
    assert store.read(scope=_scope(), asset=asset) == retained_content
