"""Isolated HTTP, byte-store and PostgreSQL restart proof; never touches the live corpus."""

import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg
import uvicorn
from fastapi import FastAPI
from pydantic import SecretStr

from apps.workbench.api.application import create_app
from apps.workbench.configuration.config import ApiSettings
from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import (
    ChunkEvidenceLink,
    ContentRepresentation,
    ContentScope,
    DocumentElement,
    EvidenceReference,
    PreparedContent,
)
from apps.workbench.persistence.models import Chunk, Source, SourceVersion, Workspace, WorkspaceContext
from apps.workbench.postgres import db_migrations
from apps.workbench.postgres.postgres import PostgresPersistence

_IMAGE = "pgvector/pgvector:0.8.2-pg17-bookworm@sha256:feb68f4f15446397d8cac7f4fe48fe4586de83160d1fc48b46283312d1a33966"
_CONTEXT = WorkspaceContext(workspace_id="development")
_ROOT = Path(__file__).resolve().parents[1]


def _implementation_hashes() -> dict[str, str]:
    paths = [
        *(_ROOT / "apps/workbench/content").glob("*.py"),
        _ROOT / "apps/workbench/api/content_http.py",
        _ROOT / "apps/workbench/api/application.py",
        _ROOT / "apps/workbench/ingestion/ingestion.py",
        _ROOT / "apps/workbench/postgres/postgres_content.py",
        _ROOT / "apps/workbench/postgres/postgres_ingestion.py",
        _ROOT / "apps/workbench/postgres/migrations/0006_document_content.up.sql",
    ]
    return {path.relative_to(_ROOT).as_posix(): sha256(path.read_bytes()).hexdigest() for path in sorted(paths)}


def create_probe_app() -> FastAPI:
    """Factory used only by this proof's child process, with explicit private settings."""
    app = create_app(
        settings=ApiSettings(
            database_dsn=SecretStr(os.environ["WORKBENCH_CONTENT_PROBE_DSN"]),
            asset_root=os.environ["WORKBENCH_CONTENT_PROBE_ASSETS"],
        )
    )
    nonce = os.environ["WORKBENCH_CONTENT_PROBE_NONCE"]

    async def owner() -> dict[str, str]:
        return {"nonce": nonce}

    app.add_api_route("/_content-proof/owner", owner, include_in_schema=False)
    return app


def _serve(port: int) -> None:
    server = uvicorn.Server(
        uvicorn.Config(
            create_probe_app(), host="127.0.0.1", port=port, access_log=False, loop="asyncio", log_level="warning"
        )
    )
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None) as runner:
        runner.run(server.serve())


def _docker(*arguments: str, environment: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        ["docker", *arguments], capture_output=True, text=True, check=False, timeout=60, env=environment
    )
    if result.returncode:
        raise RuntimeError("Disposable content-proof container operation failed")
    return result.stdout.strip()


def _wait_database(dsn: str) -> None:
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        try:
            with psycopg.connect(dsn, connect_timeout=1):
                return
        except psycopg.Error:
            time.sleep(0.25)
    raise RuntimeError("Disposable content-proof database did not become ready")


def _api_port() -> int:
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        return int(connection.getsockname()[1])


def _start_api(*, app_dsn: str, asset_root: Path, port: int, log: Any) -> subprocess.Popen[bytes]:
    nonce = secrets.token_hex(24)
    environment = {
        **os.environ,
        "WORKBENCH_CONTENT_PROBE_DSN": app_dsn,
        "WORKBENCH_CONTENT_PROBE_ASSETS": str(asset_root),
        "WORKBENCH_CONTENT_PROBE_NONCE": nonce,
        "HAYSTACK_TELEMETRY_ENABLED": "false",
        "HAYSTACK_CONTENT_TRACING_ENABLED": "false",
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "scripts.workbench_content_probe", "--serve", str(port)],
        cwd=_ROOT,
        env=environment,
        stdout=log,
        stderr=log,
    )
    deadline = time.monotonic() + 45
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=2) as client:
        while time.monotonic() < deadline and process.poll() is None:
            try:
                owner = client.get("/_content-proof/owner")
                if owner.status_code == 200 and owner.json() == {"nonce": nonce} and process.poll() is None:
                    return process
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
    _stop_api(process)
    raise RuntimeError("Disposable content-proof API did not become ready")


def _stop_api(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


async def _publish_fixture(app_dsn: str, asset_root: Path, *, payload: bytes, kind: str) -> dict[str, str]:
    repository = PostgresPersistence(app_dsn)
    await repository.start()
    try:
        scope = ContentScope(workspace_id="development", source_id=f"fixture-{kind}", version_id="original")
        store = LocalAssetStore(asset_root)
        asset = store.put_staged(content=payload, scope=scope, media_type="application/octet-stream")
        # This producer exits after SQL commit with Mermaid still staged; the new API repairs it.
        if kind != "mermaid":
            asset = store.commit(scope=scope, asset=asset)
        elements = tuple(
            DocumentElement(
                **scope.model_dump(),
                element_id=f"element-{number}",
                kind="mermaid" if kind == "mermaid" else "figure",
                sequence=number,
                parent_element_id="element-0" if number else None,
                processing_revision="synthetic-producer-v1",
            )
            for number in range(2)
        )
        common = {
            **scope.model_dump(),
            "element_id": "element-0",
            "processor_id": "synthetic-producer",
            "processor_revision": "v1",
            "input_evidence_hashes": (asset.content_sha256,),
        }
        representations = (
            ContentRepresentation(
                **common,
                representation_id="raw",
                representation_kind="original_source",
                asset_id=asset.asset_id,
                encoding="binary",
                provenance_kind="direct_source",
            ),
            ContentRepresentation(
                **common,
                representation_id="structure",
                representation_kind="extracted_structure",
                text="synthetic structure",
                provenance_kind="deterministic_parse",
            ),
            ContentRepresentation(
                **common,
                representation_id="description",
                representation_kind="model_description",
                text="synthetic unverified inference",
                provenance_kind="model_inferred",
                status="unverified",
                verification_state="unverified",
                model_revision="fixture-v1",
                prompt_revision="fixture-v1",
            ),
        )
        references = tuple(
            EvidenceReference(
                **scope.model_dump(),
                evidence_id=f"evidence-{rep.representation_id}",
                element_id="element-0",
                representation_id=rep.representation_id,
                asset_id=asset.asset_id,
                processing_revision="synthetic-producer-v1",
                integrity_hash=asset.content_sha256,
            )
            for rep in representations
        )
        chunk = Chunk(
            **scope.model_dump(),
            chunk_id=f"chunk-{kind}",
            title=f"Synthetic {kind}",
            content=f"synthetic {kind} fixture",
            content_hash=sha256(f"synthetic {kind} fixture".encode()).hexdigest(),
        )
        graph = PreparedContent(
            **scope.model_dump(),
            elements=elements,
            representations=representations,
            assets=(asset,),
            evidence_references=references,
            chunk_links=tuple(
                ChunkEvidenceLink(
                    **scope.model_dump(),
                    chunk_id=chunk.chunk_id,
                    element_id="element-0",
                    representation_id=rep.representation_id,
                    evidence_id=ref.evidence_id,
                )
                for rep, ref in zip(representations, references, strict=True)
            ),
        )
        await repository.publish_source(
            _CONTEXT,
            source=Source(workspace_id="development", source_id=scope.source_id, title=chunk.title),
            version=SourceVersion(**scope.model_dump(), content_hash=asset.content_sha256),
            chunks=[chunk],
            content=graph,
        )
        return {
            "source_id": scope.source_id,
            "version_id": scope.version_id,
            "chunk_id": chunk.chunk_id,
            "sha256": asset.content_sha256,
            "evidence_id": references[0].evidence_id,
        }
    finally:
        await repository.close()


def _verify(client: httpx.Client, record: dict[str, str], expected: bytes) -> dict[str, Any]:
    base = f"/api/v1/workspaces/development/sources/{record['source_id']}/versions/{record['version_id']}"
    response = client.get(f"{base}/chunks/{record['chunk_id']}/evidence")
    response.raise_for_status()
    listing = response.json()
    assert "storage_ref" not in response.text and "encryption_metadata_ref" not in response.text
    if record["source_id"].startswith("fixture-"):
        assert len(listing["items"]) == 3
        assert len({item["element"]["element_id"] for item in listing["items"]}) == 1
        assert {item["representation"]["representation_kind"] for item in listing["items"]} == {
            "original_source",
            "extracted_structure",
            "model_description",
        }
    for item in listing["items"]:
        ref = item["evidence"]
        download = client.get(f"{base}/evidence/{ref['evidence_id']}/content")
        assert download.status_code == 200 and download.content == expected
        assert sha256(download.content).hexdigest() == ref["integrity_hash"]
        if item.get("representation", {}).get("provenance_kind") == "model_inferred":
            assert item["representation"]["verification_state"] == "unverified"
            assert item["representation"]["status"] == "unverified"
    return {
        "source_id": record["source_id"],
        "version_id": record["version_id"],
        "representations": len(listing["items"]),
        "sha256": sha256(expected).hexdigest(),
        "http_status": 200,
    }


def _faults(client: httpx.Client, *, asset_root: Path, fixture: dict[str, str], payload: bytes) -> list[dict[str, Any]]:
    base = f"/api/v1/workspaces/development/sources/{fixture['source_id']}/versions/{fixture['version_id']}"
    target = f"{base}/evidence/{fixture['evidence_id']}/content"
    observations = []

    def check(label: str, path: str, status: int) -> None:
        response = client.get(path)
        assert response.status_code == status and response.content != payload
        observations.append({"case": label, "http_status": status, "error_code": response.json()["error"]["code"]})

    check("foreign_workspace", target.replace("/development/", "/foreign/"), 404)
    check("version_mismatch", target.replace("/versions/original/", "/versions/other/"), 409)
    blob = next(path for path in asset_root.rglob("*.blob") if path.read_bytes() == payload)
    try:
        blob.write_bytes(b"tampered disposable fixture")
        check("altered_blob", target, 503)
    finally:
        blob.write_bytes(payload)
    moved = blob.with_suffix(".held-for-proof")
    blob.rename(moved)
    try:
        check("missing_blob", target, 409)
    finally:
        moved.rename(blob)
    _verify(client, fixture, payload)
    return observations


def main() -> None:  # noqa: PLR0915
    """Create owned infrastructure, exercise real boundaries, restart, verify and clean up."""
    container = f"rag-content-proof-{uuid4().hex}"
    password = secrets.token_urlsafe(24)
    environment = {**os.environ, "POSTGRES_PASSWORD": password}
    report: dict[str, Any] = {
        "contract": "content-evidence-proof-v1",
        "baseline": "07705b1",
        "phases": [],
        "status": "FAIL",
        "implementation_sha256": _implementation_hashes(),
        "schema_revision": db_migrations.HEAD_REVISION,
        "migration_checksum": db_migrations.migration_checksum(revision=db_migrations.HEAD_REVISION),
        "postgres_image": _IMAGE,
    }
    api: subprocess.Popen[bytes] | None = None
    created = False
    with tempfile.TemporaryDirectory(prefix="rag-content-proof-") as directory:
        working = Path(directory)
        asset_root = working / "assets"
        try:
            db_port = _api_port()
            _docker(
                "run",
                "--detach",
                "--name",
                container,
                "--publish",
                f"127.0.0.1:{db_port}:5432",
                "-e",
                "POSTGRES_PASSWORD",
                "-e",
                "POSTGRES_DB=workbench",
                _IMAGE,
                environment=environment,
            )
            created = True
            assert int(_docker("port", container, "5432/tcp").rsplit(":", 1)[1]) == db_port
            admin = f"postgresql://postgres:{password}@127.0.0.1:{db_port}/workbench"
            app_dsn = f"postgresql://workbench_app:{password}@127.0.0.1:{db_port}/workbench"
            _wait_database(admin)
            db_migrations.migrate(admin)
            db_migrations.bootstrap_role(admin, password=password)

            async def initialize() -> None:
                repository = PostgresPersistence(app_dsn)
                await repository.start()
                try:
                    await repository.create_workspace(_CONTEXT, Workspace(workspace_id="development", name="Proof"))
                finally:
                    await repository.close()

            runner = asyncio.Runner(
                loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop
            )
            with runner:
                runner.run(initialize())
                fixtures = [
                    (runner.run(_publish_fixture(app_dsn, asset_root, payload=payload, kind=kind)), payload)
                    for kind, payload in (
                        ("binary", b"\x89PNG\r\n\x1a\n\x00\xffimmutable-original"),
                        ("mermaid", b"flowchart LR\r\n    A --> B\r\n"),
                    )
                ]
            assert any(path.read_bytes() == fixtures[1][1] for path in asset_root.rglob("*.staged"))
            port = _api_port()
            with (working / "api.log").open("wb") as log:
                api = _start_api(app_dsn=app_dsn, asset_root=asset_root, port=port, log=log)
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
                    original = (_ROOT / "docs-website/ENGINEERING.md").read_bytes()
                    upload = client.post(
                        "/api/v1/workspaces/development/documents",
                        headers={"Idempotency-Key": "existing_document_original"},
                        files={"file": ("ENGINEERING.md", original, "text/markdown")},
                    )
                    upload.raise_for_status()
                    first = upload.json()
                    source = first["source_id"]
                    chunks = client.get(f"/api/v1/workspaces/development/documents/{source}/chunks").json()["items"]
                    record = {
                        "source_id": source,
                        "version_id": first["source_version_id"],
                        "chunk_id": chunks[0]["chunk_id"],
                    }
                    report["existing_document"] = "docs-website/ENGINEERING.md"
                    report["phases"].append(
                        {
                            "phase": "before_restart",
                            "records": [
                                _verify(client, record, original),
                                *[_verify(client, item, payload) for item, payload in fixtures],
                            ],
                        }
                    )
                    assert not list(asset_root.rglob("*.staged"))
                    report["staged_sql_producer_recovery"] = True
                    report["fail_closed_cases"] = _faults(
                        client, asset_root=asset_root, fixture=fixtures[0][0], payload=fixtures[0][1]
                    )
                    replacement = original + b"\r\n<!-- Original-evidence version isolation proof. -->\r\n"
                    update = client.post(
                        "/api/v1/workspaces/development/documents",
                        headers={"Idempotency-Key": "existing_document_replacement"},
                        data={"source_id": source, "expected_active_version_id": first["source_version_id"]},
                        files={"file": ("ENGINEERING.md", replacement, "text/markdown")},
                    )
                    update.raise_for_status()
                    new = update.json()
                    assert new["source_version_id"] != first["source_version_id"]
                    _verify(client, record, original)
                    new_chunks = client.get(f"/api/v1/workspaces/development/documents/{source}/chunks").json()["items"]
                    new_record = {
                        "source_id": source,
                        "version_id": new["source_version_id"],
                        "chunk_id": new_chunks[0]["chunk_id"],
                    }
                    _verify(client, new_record, replacement)
                    report["version_isolation"] = True
                _stop_api(api)
                api = None
                _docker("restart", "--time", "10", container)
                _wait_database(admin)
                api = _start_api(app_dsn=app_dsn, asset_root=asset_root, port=port, log=log)
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
                    capabilities = client.get("/api/v1/capabilities").json()
                    assert capabilities["features"]["original_evidence"] is True
                    report["phases"].append(
                        {
                            "phase": "after_api_process_and_database_restart",
                            "records": [
                                _verify(client, record, original),
                                _verify(client, new_record, replacement),
                                *[_verify(client, item, payload) for item, payload in fixtures],
                            ],
                        }
                    )
                _stop_api(api)
                api = None
            report["status"] = "PASS"
        finally:
            if api is not None:
                _stop_api(api)
            if created:
                _docker("rm", "--force", "--volumes", container)
                report["owned_container_removed"] = True
            filename = "live-proof.json" if report["status"] == "PASS" else f"failed-proof-{uuid4().hex}.json"
            output = _ROOT / "tasks/evidence/content-2026-12-03" / filename
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--serve":
        _serve(int(sys.argv[2]))
    else:
        main()
