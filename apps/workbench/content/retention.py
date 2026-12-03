"""Explicit local orphan maintenance; published originals are always retained."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from apps.workbench.configuration.config import ApiSettings
from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import ContentError, ContentScope
from apps.workbench.persistence.models import PersistenceError, resolve_development_workspace
from apps.workbench.postgres.postgres import PostgresPersistence


async def _collect(*, settings: ApiSettings, scope: ContentScope, grace_seconds: int, apply: bool) -> int:
    if settings.database_dsn is None or settings.asset_root is None:
        raise ContentError("ASSET_STORE_UNAVAILABLE")
    context = resolve_development_workspace(scope.workspace_id)
    repository = PostgresPersistence(settings.database_dsn.get_secret_value())
    await repository.start()
    try:
        if not await repository.content_ready(context):
            raise ContentError("ASSET_STORE_UNAVAILABLE")
        store = LocalAssetStore(root=Path(settings.asset_root))
        loop = asyncio.get_running_loop()

        def referenced(storage_ref: str) -> bool:
            lookup = repository.asset_referenced(context, scope=scope, storage_ref=storage_ref)
            return asyncio.run_coroutine_threadsafe(lookup, loop).result(timeout=10)

        refs = await asyncio.to_thread(
            store.collect_orphans, scope=scope, is_referenced=referenced, grace_seconds=grace_seconds, dry_run=not apply
        )
        return len(refs)
    finally:
        await repository.close()


def main() -> None:
    """Inspect by default; deletion additionally requires stopped writers and fresh SQL checks."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace-id", default="development")
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--version-id", required=True)
    parser.add_argument("--grace-seconds", type=int, default=86_400)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--writers-stopped", action="store_true")
    arguments = parser.parse_args()
    if arguments.apply and not arguments.writers_stopped:
        parser.error("Stop all writers sharing the asset root, then pass --writers-stopped with --apply.")
    if arguments.grace_seconds < 3600:
        parser.error("The grace interval must be at least 3600 seconds.")
    try:
        settings = ApiSettings.from_env()
        scope = ContentScope(
            workspace_id=arguments.workspace_id, source_id=arguments.source_id, version_id=arguments.version_id
        )
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None) as runner:
            count = runner.run(
                _collect(settings=settings, scope=scope, grace_seconds=arguments.grace_seconds, apply=arguments.apply)
            )
    except (ContentError, PersistenceError, ValueError, OSError, TimeoutError):
        raise SystemExit("Content retention is unavailable; no successful cleanup is claimed.") from None
    print(json.dumps({"dry_run": not arguments.apply, "orphan_count": count, "grace_seconds": arguments.grace_seconds}))


if __name__ == "__main__":
    main()
