"""Bounded local immutable bytes, separate from transactional PostgreSQL metadata."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from threading import RLock
from time import time
from typing import Protocol
from uuid import uuid4

from pydantic import ValidationError

from apps.workbench.content.content_models import ContentError, ContentScope, DocumentAsset


class AssetStorePort(Protocol):
    """Private scoped storage; references are obtained only from authorized metadata."""

    def ready(self) -> bool:
        """Whether the configured private root is available."""
        ...

    def put_staged(
        self, *, content: bytes, scope: ContentScope, media_type: str, expected_sha256: str | None = None
    ) -> DocumentAsset:
        """Stage bounded bytes after checking their expected identity."""
        ...

    def commit(self, *, scope: ContentScope, asset: DocumentAsset) -> DocumentAsset:
        """Idempotently promote the exact staged object."""
        ...

    def read(
        self, *, scope: ContentScope, asset: DocumentAsset, start: int | None = None, end: int | None = None
    ) -> bytes:
        """Read verified committed bytes within the authorized scope."""
        ...

    def stat(self, *, scope: ContentScope, asset: DocumentAsset) -> DocumentAsset:
        """Verify object identity and report observed storage state."""
        ...

    def discard(self, *, scope: ContentScope, asset: DocumentAsset) -> None:
        """Discard uncommitted staging bytes without deleting retained originals."""
        ...

    def collect_orphans(
        self,
        *,
        scope: ContentScope,
        is_referenced: Callable[[str], bool],
        grace_seconds: int = 86_400,
        dry_run: bool = True,
    ) -> tuple[str, ...]:
        """Collect only expired objects proven unreferenced by the metadata owner."""
        ...


def _reject_links(path: Path) -> None:
    for current in (*reversed(path.parents), path):
        try:
            details = current.lstat()
        except FileNotFoundError:
            continue
        reparse = getattr(details, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if stat.S_ISLNK(details.st_mode) or reparse:
            raise ContentError("ASSET_STORE_UNAVAILABLE")


def _sync_directory(path: Path) -> None:
    # Windows does not expose directory fsync through os.open; file fsync is still required.
    if os.name == "nt":
        return
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class LocalAssetStore:
    """
    Private operator-owned root, immutable committed files and explicit orphan cleanup.

    SQL must retain a reference before staged bytes can be repaired with ``commit``.
    Cleanup is never automatic and requires an authoritative reference check.
    """

    def __init__(self, root: Path, *, max_asset_bytes: int = 8_388_608) -> None:
        if type(max_asset_bytes) is not int or not 0 < max_asset_bytes <= 8_388_608:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        self._root = root.absolute()
        self._max_asset_bytes = max_asset_bytes
        self._lock = RLock()
        try:
            _reject_links(self._root)
            self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
            _reject_links(self._root)
            if not self._root.is_dir():
                raise ContentError("ASSET_STORE_UNAVAILABLE")
        except OSError:
            raise ContentError("ASSET_STORE_UNAVAILABLE") from None

    def ready(self) -> bool:
        """Check the configured private root without inventing asset availability."""
        try:
            _reject_links(self._root)
            return self._root.is_dir() and os.access(self._root, os.R_OK | os.W_OK)
        except (ContentError, OSError):
            return False

    def _directory(self, scope: ContentScope, *, create: bool = False) -> Path:
        keys = (scope.workspace_id, scope.source_id, scope.version_id)
        directory = self._root.joinpath(*(sha256(key.encode("utf-8")).hexdigest() for key in keys))
        _reject_links(directory)
        if create:
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            _reject_links(directory)
        return directory

    def _path(self, scope: ContentScope, asset: DocumentAsset, suffix: str) -> Path:
        if (scope.workspace_id, scope.source_id, scope.version_id) != (
            asset.workspace_id,
            asset.source_id,
            asset.version_id,
        ):
            raise ContentError("EVIDENCE_NOT_AVAILABLE")
        # Revalidate even constructed/model_copy records before deriving a filesystem key.
        if re.fullmatch(r"[a-f0-9]{32}", asset.storage_ref) is None:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        path = self._directory(scope) / f"{asset.storage_ref}.{suffix}"
        _reject_links(path)
        return path

    def _verified_bytes(self, path: Path, asset: DocumentAsset) -> bytes:
        _reject_links(path)
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb") as stream:
            details = os.fstat(stream.fileno())
            if not stat.S_ISREG(details.st_mode) or details.st_size != asset.byte_length:
                raise ContentError("ASSET_INTEGRITY_ERROR")
            if details.st_size > self._max_asset_bytes:
                raise ContentError("ASSET_INTEGRITY_ERROR")
            content = stream.read(self._max_asset_bytes + 1)
        if len(content) != asset.byte_length or sha256(content).hexdigest() != asset.content_sha256:
            raise ContentError("ASSET_INTEGRITY_ERROR")
        return content

    def put_staged(
        self, *, content: bytes, scope: ContentScope, media_type: str, expected_sha256: str | None = None
    ) -> DocumentAsset:
        """Write and fsync a bounded private staging file, verifying expected source identity."""
        if not isinstance(content, bytes) or not 0 < len(content) <= self._max_asset_bytes:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        digest = sha256(content).hexdigest()
        if expected_sha256 is not None and expected_sha256 != digest:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        try:
            asset = DocumentAsset(
                **scope.model_dump(),
                asset_id=f"asset_{uuid4().hex}",
                content_sha256=digest,
                media_type=media_type,
                byte_length=len(content),
                storage_ref=uuid4().hex,
            )
        except ValidationError:
            raise ContentError("CONTENT_CONTRACT_VIOLATION") from None
        try:
            with self._lock:
                self._directory(scope, create=True)
                path = self._path(scope, asset, "staged")
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
                descriptor = os.open(path, flags, 0o600)
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                _sync_directory(path.parent)
                self._verified_bytes(path, asset)
            return asset
        except OSError:
            raise ContentError("ASSET_STORE_UNAVAILABLE") from None

    def commit(self, *, scope: ContentScope, asset: DocumentAsset) -> DocumentAsset:
        """Idempotently promote an intact stage; repair after SQL commit using its exact ref."""
        try:
            with self._lock:
                staged = self._path(scope, asset, "staged")
                committed = self._path(scope, asset, "blob")
                if committed.exists():
                    self._verified_bytes(committed, asset)
                    if staged.exists():
                        self._verified_bytes(staged, asset)
                        staged.unlink()
                else:
                    self._verified_bytes(staged, asset)
                    os.replace(staged, committed)
                    _sync_directory(committed.parent)
                return asset.model_copy(update={"storage_state": "committed"})
        except FileNotFoundError:
            raise ContentError("EVIDENCE_INCOMPLETE") from None
        except OSError:
            raise ContentError("ASSET_STORE_UNAVAILABLE") from None

    def read(
        self, *, scope: ContentScope, asset: DocumentAsset, start: int | None = None, end: int | None = None
    ) -> bytes:
        """Return only committed verified bytes; ranges never bypass full integrity verification."""
        first, last = 0 if start is None else start, asset.byte_length if end is None else end
        if type(first) is not int or type(last) is not int or not 0 <= first < last <= asset.byte_length:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        try:
            with self._lock:
                return self._verified_bytes(self._path(scope, asset, "blob"), asset)[first:last]
        except FileNotFoundError:
            raise ContentError("EVIDENCE_INCOMPLETE") from None
        except OSError:
            raise ContentError("ASSET_STORE_UNAVAILABLE") from None

    def stat(self, *, scope: ContentScope, asset: DocumentAsset) -> DocumentAsset:
        """Verify the exact stored object and report observed storage state."""
        try:
            with self._lock:
                committed = self._path(scope, asset, "blob")
                state = "committed" if committed.exists() else "staged"
                self._verified_bytes(committed if state == "committed" else self._path(scope, asset, "staged"), asset)
                return asset.model_copy(update={"storage_state": state})
        except FileNotFoundError:
            raise ContentError("EVIDENCE_INCOMPLETE") from None
        except OSError:
            raise ContentError("ASSET_STORE_UNAVAILABLE") from None

    def discard(self, *, scope: ContentScope, asset: DocumentAsset) -> None:
        """Discard only staging bytes; committed originals require guarded orphan collection."""
        try:
            with self._lock:
                if self._path(scope, asset, "blob").exists():
                    raise ContentError("EVIDENCE_INCOMPLETE")
                staged = self._path(scope, asset, "staged")
                staged.unlink(missing_ok=True)
                if staged.parent.exists():
                    _sync_directory(staged.parent)
        except OSError:
            raise ContentError("ASSET_STORE_UNAVAILABLE") from None

    def collect_orphans(
        self,
        *,
        scope: ContentScope,
        is_referenced: Callable[[str], bool],
        grace_seconds: int = 86_400,
        dry_run: bool = True,
    ) -> tuple[str, ...]:
        """List/remove expired unreferenced refs after authoritative checks; dry-run by default."""
        if type(grace_seconds) is not int or grace_seconds < 3600 or type(dry_run) is not bool:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        try:
            with self._lock:
                directory = self._directory(scope)
                if not directory.exists():
                    return ()
                cutoff = time() - grace_seconds
                candidates: set[str] = set()
                for position, path in enumerate(directory.iterdir()):
                    if position >= 4096:
                        raise ContentError("ASSET_STORE_UNAVAILABLE")
                    _reject_links(path)
                    match = re.fullmatch(r"([a-f0-9]{32})\.(staged|blob)", path.name)
                    if match is None or not path.is_file() or path.stat().st_mtime > cutoff:
                        continue
                    ref = match[1]
                    if is_referenced(ref) is not False:
                        continue
                    if dry_run:
                        candidates.add(ref)
                    elif is_referenced(ref) is False and path.stat().st_mtime <= cutoff:
                        path.unlink()
                        candidates.add(ref)
                if not dry_run:
                    _sync_directory(directory)
                return tuple(sorted(candidates))
        except OSError:
            raise ContentError("ASSET_STORE_UNAVAILABLE") from None
