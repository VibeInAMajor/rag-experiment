"""Explicit local delta qualification; isolated by default and never an implicit main-corpus writer."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import secrets
import sys
import tempfile
import traceback
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic, time
from typing import Any
from uuid import uuid4

import httpx
from pydantic import JsonValue

from apps.workbench.chunking.chunking import ChunkingInput, ExactModelCounter, prepare_chunks
from apps.workbench.chunking.chunking_profiles import structural_token_profile
from apps.workbench.configuration.config import ApiSettings
from apps.workbench.configuration.document_processing import DocumentProcessingSettings, NativeModelGuardSettings
from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import ContentScope
from apps.workbench.content.preparation import prepare_content
from apps.workbench.embedding.embedding import (
    EmbeddingBatch,
    EmbeddingItem,
    EmbeddingProfile,
    EmbeddingRequest,
    prepare_embedding_request,
)
from apps.workbench.embedding.embedding_ingestion import EmbeddingIngestionService, embedding_candidate_input
from apps.workbench.embedding.embedding_jobs import EmbeddingCandidate
from apps.workbench.embedding.model_token_counter import LocalQwenTokenCounter
from apps.workbench.ingestion.delta_indexing import plan_chunk_reuse
from apps.workbench.ingestion.ingestion import IngestionService, UploadInput
from apps.workbench.parsing.parser_registry import ElementKind, FormatId, select_parser
from apps.workbench.parsing.parsing import (
    InspectedSource,
    ParsedDocument,
    ParsedElement,
    ProcessingClassification,
    SourceSpan,
    parse_source,
)
from apps.workbench.parsing.pdf.pdf_models import PdfBlock, PdfBox, PdfCell, PdfDocument, PdfPage
from apps.workbench.persistence.models import (
    Chunk,
    CorpusNotReady,
    DatabaseUnavailable,
    IngestionJob,
    Source,
    SourceVersion,
    Workspace,
    WorkspaceContext,
)
from apps.workbench.postgres import db_migrations
from apps.workbench.postgres.postgres import PostgresPersistence
from scripts.workbench_content_probe import _IMAGE, _api_port, _docker, _start_api, _stop_api, _wait_database
from scripts.workbench_embedding_backfill import BackfillRuntime, load_capacity_configuration, open_backfill_runtime
from scripts.workbench_embedding_qualify import _DEFAULT_CONTAINER, _DEFAULT_ENDPOINT

_ROOT = Path(__file__).resolve().parents[1]
_CONTEXT = WorkspaceContext(workspace_id="development", trace_id="delta-qualification")
_POLL_SECONDS = 0.2
_SUSTAINED_POLLS = 3
_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")
_TOPICS = (
    "Amber orchard",
    "Cedar glacier",
    "Copper lighthouse",
    "Silver meadow",
    "Coral observatory",
    "Violet harbor",
    "Boreal canopy",
    "Golden reservoir",
    "Ivory summit",
    "Scarlet aqueduct",
)


class DeltaProbeError(ValueError):
    """Expose a static proof failure without source text, secrets or vector values."""


def _hash(content: bytes) -> str:
    return sha256(content).hexdigest()


def _implementation_fingerprints() -> dict[str, str]:
    paths = (
        Path(__file__),
        _ROOT / "apps/workbench/ingestion/delta_indexing.py",
        _ROOT / "apps/workbench/embedding/embedding_ingestion.py",
        _ROOT / "apps/workbench/embedding/embedding_jobs.py",
        _ROOT / "apps/workbench/postgres/postgres_embeddings.py",
        _ROOT / "apps/workbench/embedding/embedding_capacity.py",
        _ROOT / "apps/workbench/embedding/embedding_adapters.py",
    )
    return {path.relative_to(_ROOT).as_posix(): _hash(path.read_bytes()) for path in paths}


def _write(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def _progress(phase: str, **counts: Any) -> None:
    print(json.dumps({"phase": phase, **counts}), flush=True)


def markdown_fixture(
    *,
    count: int = 100,
    edited: bool = False,
    paraphrased: bool = False,
    duplicate: bool = False,
    namespace: str = "primary",
) -> bytes:
    """Create stable structural boundaries and one explicit factual or paraphrase change."""
    sections = []
    for index in range(count):
        entity = f"{_TOPICS[index % len(_TOPICS)]} {namespace} asset {index:03d}"
        hours = 72 if edited and index == 42 else 12
        statement = f"The retention window for {entity} is {hours} hours."
        if paraphrased and index == 43:
            statement = f"Keep the records for {entity} for {hours} hours before expiry."
        sections.append(
            f"# {entity}\n\n{statement} Its owner is team {index:03d}. "
            "This fixture records an explicit synthetic policy, not a claim about the real deployment.\n"
        )
    if duplicate:
        sections.append(sections[10])
    return ("\n".join(sections) + "\n").encode("utf-8")


def python_fixture(*, count: int = 100, edited: bool = False) -> bytes:
    """Keep independent AST methods stable while inserting one indexed comment."""
    functions = []
    for index in range(count):
        lines = [
            f"def retention_record_{index:03d}():",
            f'    """Synthetic policy for independent record {index:03d}."""',
        ]
        if edited and index == 42:
            lines.append("    # Delta proof: this indexed comment changes one method input.")
        lines.extend(f"    field_{item:03d} = 'record {index:03d} value {item:03d}'" for item in range(48))
        lines.append("    return field_047")
        functions.append("\n".join(lines))
    return ("\n\n\n".join(functions) + "\n").encode()


def fixture_counts() -> dict[str, Any]:
    """Inspect real parser/chunker boundaries offline, without SQL or model calls."""
    result: dict[str, Any] = {}
    for name, old, new in (
        ("markdown", markdown_fixture(), markdown_fixture(edited=True)),
        ("python", python_fixture(), python_fixture(edited=True)),
    ):
        rows = []
        for data in (old, new):
            filename = "delta.md" if name == "markdown" else "delta.py"
            parsed = parse_source(data, safe_basename=filename)
            chunks = prepare_chunks(
                ChunkingInput(
                    parsed_document=parsed,
                    normalized_content=data.decode(),
                    workspace_id="development",
                    source_id="fixture",
                    source_version_id="version",
                ),
                profile=structural_token_profile(),
            )
            rows.append(chunks)
        old_hashes = {item.content_hash for item in rows[0]}
        result[name] = {
            "baseline_chunks": len(rows[0]),
            "edited_chunks": len(rows[1]),
            "unchanged_content_occurrences": sum(item.content_hash in old_hashes for item in rows[1]),
        }
    pdf_rows = []
    for edited in (False, True):
        _, parsed = _pdf_fixture(edited=edited)
        pdf_rows.append(
            prepare_chunks(
                ChunkingInput(
                    parsed_document=parsed,
                    normalized_content=parsed.extracted_text or "",
                    workspace_id="development",
                    source_id="pdf-fixture",
                    source_version_id="version",
                ),
                profile=structural_token_profile(),
            )
        )
    hashes = {item.content_hash for item in pdf_rows[0]}
    result["pdf_dto"] = {
        "baseline_chunks": len(pdf_rows[0]),
        "edited_chunks": len(pdf_rows[1]),
        "unchanged_content_occurrences": sum(item.content_hash in hashes for item in pdf_rows[1]),
        "producer": "explicit_fake_approved_DTO_not_PDF_parser_execution",
    }
    return {"status": "OFFLINE_FIXTURE_SHAPE", "fixtures": result, "provider_calls": 0}


def _pdf_fixture(*, edited: bool = False) -> tuple[bytes, ParsedDocument]:
    descriptor = select_parser(FormatId.PDF)
    texts = [
        f"Synthetic PDF DTO record {index:03d}. Observed retention is {72 if edited and index == 42 else 12} hours."
        for index in range(100)
    ]
    cells = (
        PdfCell(text="Metric", row_start=0, row_end=1, column_start=0, column_end=1, column_header=True),
        PdfCell(text="Value", row_start=0, row_end=1, column_start=1, column_end=2, column_header=True),
        PdfCell(text="Retention", row_start=1, row_end=2, column_start=0, column_end=1),
        PdfCell(text="72" if edited else "12", row_start=1, row_end=2, column_start=1, column_end=2),
    )
    texts[42] = "\n".join(cell.text for cell in cells)
    original = b"%PDF-1.7\n% Explicit fake approved DTO fixture, not a parsed PDF\n" + "\n".join(texts).encode()
    blocks = tuple(
        PdfBlock(
            block_id=f"block-{index:03d}",
            page=index // 10 + 1,
            kind="table" if index == 42 else "text",
            text=text,
            bbox=PdfBox(left=20.0, top=20.0 + (index % 10) * 50, right=500.0, bottom=50.0 + (index % 10) * 50),
            cells=cells if index == 42 else (),
            row_count=2 if index == 42 else 0,
            column_count=2 if index == 42 else 0,
        )
        for index, text in enumerate(texts)
    )
    pdf = PdfDocument(
        source_sha256=_hash(original),
        pages=tuple(PdfPage(number=index + 1, width=600.0, height=800.0) for index in range(10)),
        blocks=blocks,
        parser_seconds=0.0,
        cpu_seconds=0.0,
        peak_memory_bytes=0,
        assets_revision="fake-approved-dto-v1",
    )
    projection = "\n\n".join(texts)
    inspected = InspectedSource(
        original_name="delta-layout.pdf",
        safe_basename="delta-layout.pdf",
        declared_mime="application/pdf",
        verified_mime="application/pdf",
        format_id=FormatId.PDF,
        content_sha256=_hash(original),
        bytes_count=len(original),
        detector_revision="fake-approved-dto-v1",
        evidence_codes=("SYNTHETIC_DTO_FIXTURE",),
    )
    parsed = ParsedDocument(
        inspected_source=inspected,
        format_id=FormatId.PDF,
        parser_id=descriptor.parser_id,
        parser_revision=descriptor.parser_revision,
        source_sha256=_hash(original),
        detector_revision=inspected.detector_revision,
        elements=(
            ParsedElement(
                element_id="layout",
                order=0,
                kind=ElementKind.PDF_LAYOUT,
                text=projection,
                source_span=SourceSpan(start=0, end=len(projection)),
                line_start=1,
                line_end=len(projection.splitlines()),
            ),
        ),
        warning_codes=(),
        classification=ProcessingClassification(
            format_id=FormatId.PDF,
            element_kinds=(ElementKind.PDF_LAYOUT,),
            has_protected_spans=False,
            selection_reasons=("SYNTHETIC_DTO_FIXTURE",),
        ),
        pdf_document=pdf,
        extracted_text=projection,
        projection_sha256=_hash(projection.encode()),
    )
    return original, parsed


async def _publish_pdf_fixture(
    runtime: BackfillRuntime, target: _Target, *, edited: bool = False
) -> tuple[dict[str, Any], bytes]:
    original, parsed = _pdf_fixture(edited=edited)
    version_id = uuid4().hex
    prepared = prepare_chunks(
        ChunkingInput(
            parsed_document=parsed,
            normalized_content=parsed.extracted_text or "",
            workspace_id=_CONTEXT.workspace_id,
            source_id="pdf-dto-fixture",
            source_version_id=version_id,
        ),
        profile=structural_token_profile(),
    )
    chunks = [item.to_chunk(title="delta-layout.pdf") for item in prepared]
    scope = ContentScope(workspace_id=_CONTEXT.workspace_id, source_id="pdf-dto-fixture", version_id=version_id)
    graph = prepare_content(
        parsed=parsed, original=original, scope=scope, chunks=chunks, asset_store=LocalAssetStore(target.assets)
    )
    metadata: dict[str, JsonValue] = {
        "parser_id": parsed.parser_id,
        "parser_revision": parsed.parser_revision,
        "detector_revision": parsed.detector_revision,
        "parser_contract_revision": parsed.contract_revision,
        "format_id": "pdf",
        "normalization_policy": "fake-approved-extracted-projection-v1",
        "processing_profile": json.loads(json.dumps(asdict(prepared[0].decision))),
        "document_processing": {},
        "processing_profile_fingerprint": _hash(b"fake-approved-pdf-dto-r1"),
    }
    await runtime.persistence.publish_source(
        _CONTEXT,
        source=Source(
            workspace_id=_CONTEXT.workspace_id,
            source_id=scope.source_id,
            title="delta-layout.pdf",
            media_type="application/pdf",
            metadata={"fixture": "synthetic-approved-DTO"},
        ),
        version=SourceVersion(
            workspace_id=scope.workspace_id,
            source_id=scope.source_id,
            version_id=version_id,
            content_hash=_hash(original),
            metadata=metadata,
        ),
        chunks=chunks,
        content=graph,
    )
    return {
        "source_id": scope.source_id,
        "source_version_id": version_id,
        "chunk_count": len(chunks),
        "source_sha256": _hash(original),
        "accepted_monotonic": monotonic(),
    }, original


@dataclass
class _Target:
    run_id: str
    container_id: str
    admin_dsn: str = field(repr=False)
    app_dsn: str = field(repr=False)
    assets: Path = field(repr=False)
    port: int
    log: Any = field(repr=False)
    api: Any = field(default=None, repr=False)

    @property
    def base_url(self) -> str:
        """Return only this proof's attested child API origin."""
        return f"http://127.0.0.1:{self.port}"

    async def start_api(self) -> None:
        """Verify the existing probe-only startup nonce before HTTP mutations."""
        self.api = await asyncio.to_thread(
            _start_api, app_dsn=self.app_dsn, asset_root=self.assets, port=self.port, log=self.log
        )

    async def stop_api(self) -> None:
        """Stop only the Popen process returned by this proof's own launch."""
        if self.api is not None:
            await asyncio.to_thread(_stop_api, self.api)
            self.api = None

    async def restart_database(self) -> None:
        """Restart only the independently created immutable container ID."""
        await asyncio.to_thread(_docker, "restart", "--time", "10", self.container_id)
        await asyncio.to_thread(_wait_database, self.admin_dsn)


@asynccontextmanager
async def isolated_target() -> AsyncIterator[_Target]:
    """Create a separately owned database and private blobs; never restart a shared service."""
    run_id = uuid4().hex
    container = f"rag-delta-proof-{run_id}"
    password = secrets.token_urlsafe(24)
    container_id = ""
    target = None
    with tempfile.TemporaryDirectory(prefix="rag-delta-proof-") as directory:
        working = Path(directory)
        with (working / "api.log").open("wb") as log:
            try:
                _progress("isolated-container-start")
                port = _api_port()
                container_id = await asyncio.to_thread(
                    _docker,
                    "run",
                    "--detach",
                    "--name",
                    container,
                    "--label",
                    f"com.rag.delta.proof={run_id}",
                    "--publish",
                    f"127.0.0.1:{port}:5432",
                    "-e",
                    "POSTGRES_PASSWORD",
                    "-e",
                    "POSTGRES_DB=workbench",
                    _IMAGE,
                    environment={**os.environ, "POSTGRES_PASSWORD": password},
                )
                if re.fullmatch(r"[a-f0-9]{64}", container_id) is None:
                    raise DeltaProbeError("UNVERIFIED_DISPOSABLE_CONTAINER")
                _progress("isolated-container-created", container_id=container_id[:12])
                if int((await asyncio.to_thread(_docker, "port", container_id, "5432/tcp")).rsplit(":", 1)[1]) != port:
                    raise DeltaProbeError("DISPOSABLE_DATABASE_PORT_MISMATCH")
                admin = f"postgresql://postgres:{password}@127.0.0.1:{port}/workbench"
                application = f"postgresql://workbench_app:{password}@127.0.0.1:{port}/workbench"
                await asyncio.to_thread(_wait_database, admin)
                await asyncio.to_thread(db_migrations.migrate, admin)
                await asyncio.to_thread(db_migrations.bootstrap_role, admin, password=password)
                _progress("isolated-database-migrated", schema_revision=db_migrations.HEAD_REVISION)
                repository = PostgresPersistence(application)
                await repository.start()
                try:
                    for workspace in ("development", "delta-foreign"):
                        context = WorkspaceContext(workspace_id=workspace)
                        await repository.create_workspace(
                            context,
                            Workspace(
                                workspace_id=workspace,
                                name="Disposable delta qualification",
                                metadata={"delta_probe_run_id": run_id},
                            ),
                        )
                finally:
                    await repository.close()
                _progress("isolated-workspaces-created")
                target = _Target(
                    run_id=run_id,
                    container_id=container_id,
                    admin_dsn=admin,
                    app_dsn=application,
                    assets=working / "assets",
                    port=_api_port(),
                    log=log,
                )
                await target.start_api()
                _progress("isolated-api-started")
                yield target
            finally:
                if target is not None:
                    await target.stop_api()
                if container_id and re.fullmatch(r"[a-f0-9]{64}", container_id):
                    label = await asyncio.to_thread(
                        _docker, "inspect", "--format", '{{index .Config.Labels "com.rag.delta.proof"}}', container_id
                    )
                    if label != run_id:
                        raise DeltaProbeError("REFUSING_UNOWNED_CONTAINER_REMOVAL")
                    await asyncio.to_thread(_docker, "rm", "--force", "--volumes", container_id)


class _AuditedProvider:
    def __init__(self, runtime: BackfillRuntime, records: list[dict[str, Any]]) -> None:
        self.runtime, self.records = runtime, records

    async def warm_up_async(self) -> None:
        """Use the existing governed adapter, already warmed by the runtime owner."""
        await self.runtime.adapter.warm_up_async()

    async def close_async(self) -> None:
        """Retain the existing adapter's explicit lifecycle."""
        await self.runtime.adapter.close_async()

    async def embed(self, request: EmbeddingRequest) -> EmbeddingBatch:
        """Record real attempts and validated provider receipts, omitting inputs and vectors."""
        prepared = prepare_embedding_request(self.runtime.profile, request, self.runtime.counter)
        started = monotonic()
        record: dict[str, Any] = {
            "task_kind": request.task_kind,
            "workspace_id": request.workspace_id,
            "started_unix": time(),
            "requested_items": len(prepared),
            "requested_native_tokens": sum(item.token_count for item in prepared),
            "input_hashes": [item.input_hash for item in prepared],
            "item_ids": [item.item_id for item in prepared],
            "status": "FAILED_OR_CANCELLED",
        }
        self.records.append(record)
        try:
            batch = await self.runtime.adapter.embed(request)
            record.update(
                status="VALIDATED",
                provider_duration_ms=batch.duration_ms,
                usage_tokens=batch.usage_tokens,
                usage_provenance=batch.usage_provenance,
            )
            return batch
        finally:
            record["wall_duration_ms"] = (monotonic() - started) * 1000
            record["finished_unix"] = time()


def _worker(runtime: BackfillRuntime, records: list[dict[str, Any]]) -> EmbeddingIngestionService:
    return EmbeddingIngestionService(
        runtime.persistence,
        _AuditedProvider(runtime, records),
        profile=runtime.profile,
        counter=runtime.counter,
        lease_seconds=15,
    )


async def _upload(
    client: httpx.AsyncClient, content: bytes, *, filename: str, previous: dict[str, Any] | None = None
) -> dict[str, Any]:
    started = monotonic()
    started_unix = time()
    response = await client.post(
        "/api/v1/workspaces/development/documents",
        headers={"Idempotency-Key": uuid4().hex},
        files={"file": (filename, content, "text/x-python" if filename.endswith(".py") else "text/markdown")},
        data={"source_id": previous["source_id"], "expected_active_version_id": previous["source_version_id"]}
        if previous
        else None,
    )
    if response.status_code not in (200, 201):
        raise DeltaProbeError("QUALIFICATION_UPLOAD_FAILED")
    result = response.json()
    result.update(
        source_sha256=_hash(content),
        accepted_unix=time(),
        accepted_monotonic=monotonic(),
        upload_wall_ms=(monotonic() - started) * 1000,
        request_started_unix=started_unix,
        upload_response_observed_unix=time(),
    )
    job = await client.get(f"/api/v1/workspaces/development/jobs/{result['job_id']}")
    if job.status_code != 200:
        raise DeltaProbeError("CONFIRMED_UPLOAD_JOB_CLOCK_UNAVAILABLE")
    job_data = job.json()
    result["server_job_clock"] = {
        key: job_data.get(key) for key in ("created_at", "updated_at", "finished_at", "status", "stages")
    }
    return result


def _upload_observation(record: dict[str, Any]) -> dict[str, Any]:
    return {
        key: record[key]
        for key in (
            "source_id",
            "source_version_id",
            "job_id",
            "request_started_unix",
            "upload_response_observed_unix",
            "upload_wall_ms",
            "server_job_clock",
        )
    }


async def _source_chunks(
    repository: PostgresPersistence, context: WorkspaceContext, record: dict[str, Any]
) -> list[Chunk]:
    chunks = []
    after = None
    while True:
        page = await repository.list_active_chunks(
            context, source_id=record["source_id"], limit=100, after_chunk_id=after
        )
        if page is None or page.source_version_id != record["source_version_id"]:
            raise DeltaProbeError("SOURCE_VERSION_CHANGED_DURING_PROOF")
        chunks.extend(page.items)
        after = page.next_after
        if after is None:
            return chunks


async def _mapping_snapshot(
    repository: PostgresPersistence, context: WorkspaceContext, record: dict[str, Any], profile: EmbeddingProfile
) -> list[dict[str, Any]]:
    async with repository._transaction(context, operation="delta_probe_mappings", repeatable_read=True) as connection:
        return await (
            await connection.execute(
                "SELECT c.chunk_id,c.content,c.content_hash,c.metadata,m.processing_digest,m.input_hash,"
                "e.vector::text AS vector "
                "FROM workbench.chunks c JOIN workbench.chunk_embeddings m "
                "ON (c.workspace_id,c.source_id,c.version_id,c.chunk_id)="
                "(m.workspace_id,m.source_id,m.version_id,m.chunk_id) "
                "JOIN workbench.embedding_vectors e "
                "ON (e.workspace_id,e.profile_fingerprint,e.processing_digest,e.input_hash)="
                "(m.workspace_id,m.profile_fingerprint,m.processing_digest,m.input_hash) WHERE c.workspace_id=%s "
                "AND c.source_id=%s AND c.version_id=%s AND m.profile_fingerprint=%s "
                "ORDER BY (c.metadata->>'ordinal')::integer,c.chunk_id",
                (context.workspace_id, record["source_id"], record["source_version_id"], profile.fingerprint),
            )
        ).fetchall()


async def _candidates(
    repository: PostgresPersistence, context: WorkspaceContext, record: dict[str, Any]
) -> tuple[EmbeddingCandidate, ...]:
    async with repository._transaction(context, operation="delta_probe_candidates", repeatable_read=True) as connection:
        rows = await (
            await connection.execute(
                "SELECT c.workspace_id,c.source_id,c.version_id,c.chunk_id,c.content,c.content_hash,c.metadata,"
                "v.metadata AS version_metadata FROM workbench.chunks c JOIN workbench.source_versions v "
                "USING(workspace_id,source_id,version_id) WHERE c.workspace_id=%s AND c.source_id=%s "
                "AND c.version_id=%s ORDER BY (c.metadata->>'ordinal')::integer,c.chunk_id LIMIT 10001",
                (context.workspace_id, record["source_id"], record["source_version_id"]),
            )
        ).fetchall()
    if len(rows) > 10000:
        raise DeltaProbeError("SOURCE_CANDIDATES_EXCEED_BOUND")
    return tuple(EmbeddingCandidate.model_validate(row) for row in rows)


def _input_key(
    runtime: BackfillRuntime, candidate: EmbeddingCandidate, *, processing: DocumentProcessingSettings | None = None
) -> tuple[str, str]:
    return _candidate_key(candidate, profile=runtime.profile, counter=runtime.counter, processing=processing)


def _candidate_key(
    candidate: EmbeddingCandidate,
    *,
    profile: EmbeddingProfile,
    counter: ExactModelCounter,
    processing: DocumentProcessingSettings | None = None,
) -> tuple[str, str]:
    text, digest = embedding_candidate_input(candidate, profile, processing=processing)
    request = EmbeddingRequest(
        profile_id=profile.profile_id,
        profile_revision=profile.profile_revision,
        task_kind="document",
        workspace_id=candidate.workspace_id,
        trace_id="delta-input-audit",
        deadline=monotonic() + 30,
        items=(EmbeddingItem(item_id=candidate.chunk_id, text=text, input_hash=_hash(text.encode())),),
    )
    return digest, prepare_embedding_request(profile, request, counter)[0].input_hash


async def _plan(
    runtime: BackfillRuntime,
    context: WorkspaceContext,
    record: dict[str, Any],
    *,
    processing: DocumentProcessingSettings | None = None,
) -> dict[str, Any]:
    previous = await runtime.persistence.previous_source_chunks(
        context, source_id=record["source_id"], current_version_id=record["source_version_id"]
    )
    current = await _candidates(runtime.persistence, context, record)
    keys = tuple(dict.fromkeys(_input_key(runtime, item, processing=processing) for item in current))
    verified: set[tuple[str, str]] = set()
    for offset in range(0, len(keys), 128):
        verified.update(
            await runtime.persistence.lookup_embedding_cache(context, runtime.profile, keys=keys[offset : offset + 128])
        )
    plan = plan_chunk_reuse(
        previous,
        current,
        input_key=lambda item: _input_key(runtime, item, processing=processing),
        verified_cache_keys=frozenset(verified),
    )
    return {
        **plan.counts(),
        "old_source_version": plan.old_source_version,
        "new_source_version": plan.new_source_version,
        "skipped_reason": plan.skipped_reason,
        "verified_cache_key_count": len(verified),
    }


async def _incompatible_cache_checks(
    runtime: BackfillRuntime, record: dict[str, Any], *, model_directory: Path
) -> dict[str, Any]:
    candidates = await _candidates(runtime.persistence, _CONTEXT, record)
    keys = tuple(_input_key(runtime, item) for item in candidates)
    result = {}
    for field_name in ("model_digest", "tokenizer_digest", "query_instruction"):
        replacement = (
            "Explicitly changed test instruction" if field_name == "query_instruction" else _hash(field_name.encode())
        )
        changed = runtime.profile.model_copy(
            update={"profile_id": f"delta-incompatible-{field_name}", field_name: replacement}
        )
        # This is a SQL identity-negative check, never an attestation for running the wrong physical model.
        await runtime.persistence.register_embedding_profile(_CONTEXT, changed)
        try:
            found = await runtime.persistence.lookup_embedding_cache(_CONTEXT, changed, keys=keys)
            if found:
                raise DeltaProbeError("INCOMPATIBLE_PROFILE_CACHE_REUSE")
            result[field_name] = {
                "reused_vectors": 0,
                "provider_calls": 0,
                "test_boundary": "actual_SQL_profile_namespace",
            }
        finally:
            await runtime.persistence.register_embedding_profile(_CONTEXT, changed, enabled=False)
    prefix = "Delta prefix isolation: "
    processing = DocumentProcessingSettings(
        native_model_guard=NativeModelGuardSettings(
            enabled=True, prefix=prefix, local_asset_directory=str(model_directory)
        )
    )
    changed_candidates = []
    for candidate in candidates:
        configuration = dict(candidate.version_metadata.get("document_processing", {}))
        configuration["native_model_guard"] = {
            "enabled": True,
            "prefix_sha256": _hash(prefix.encode()),
            "suffix_sha256": _hash(b""),
            "include_heading_path": False,
        }
        changed_candidates.append(
            candidate.model_copy(
                update={"version_metadata": {**candidate.version_metadata, "document_processing": configuration}}
            )
        )
    altered = tuple(_input_key(runtime, item, processing=processing) for item in changed_candidates)
    if await runtime.persistence.lookup_embedding_cache(_CONTEXT, runtime.profile, keys=altered):
        raise DeltaProbeError("INCOMPATIBLE_PREFIX_CACHE_REUSE")
    result["prefix"] = {
        "reused_vectors": 0,
        "provider_calls": 0,
        "actual_formatted_inputs_counted": len(altered),
        "test_boundary": "actual_SQL_processing_and_input_key",
    }
    return result


async def _job_state(
    repository: PostgresPersistence, context: WorkspaceContext, record: dict[str, Any], profile: EmbeddingProfile
) -> dict[str, Any] | None:
    async with repository._transaction(context, operation="delta_probe_job", repeatable_read=True) as connection:
        return await (
            await connection.execute(
                "SELECT job_id,status,cursor,error_code,attempts FROM workbench.embedding_jobs WHERE workspace_id=%s "
                "AND source_id=%s AND version_id=%s AND profile_fingerprint=%s",
                (context.workspace_id, record["source_id"], record["source_version_id"], profile.fingerprint),
            )
        ).fetchone()


async def _drain(
    runtime: BackfillRuntime,
    worker: EmbeddingIngestionService,
    context: WorkspaceContext,
    record: dict[str, Any],
    *,
    deadline_seconds: float = 180,
) -> dict[str, Any]:
    await runtime.persistence.enqueue_embedding_backfill(
        context, runtime.profile, source_id=record["source_id"], version_id=record["source_version_id"]
    )
    before = worker.statistics()
    started = monotonic()
    while monotonic() - started < deadline_seconds:
        worked = await worker.process_one(
            context, source_id=record["source_id"], version_id=record["source_version_id"]
        )
        if not worked:
            job = await _job_state(runtime.persistence, context, record, runtime.profile)
            if job is not None and job["status"] == "completed":
                return {
                    "elapsed_ms": (monotonic() - started) * 1000,
                    "statistics": {name: value - before.get(name, 0) for name, value in worker.statistics().items()},
                    "job": job,
                    "coverage": (await runtime.persistence.embedding_coverage(context, runtime.profile)).model_dump(
                        mode="json"
                    ),
                }
            if job is not None and job["status"] in {"poisoned", "stale"}:
                raise DeltaProbeError("SOURCE_EMBEDDING_JOB_FAILED")
            await asyncio.sleep(_POLL_SECONDS)
    raise DeltaProbeError("SOURCE_EMBEDDING_DRAIN_CENSORED")


def _audit_citations(chunks: Sequence[Chunk], original: bytes, *, version_id: str) -> dict[str, Any]:
    decoded = original.decode("utf-8-sig")
    from apps.workbench.parsing.markdown_projection import project_markdown

    projection = project_markdown(decoded).text
    spans = []
    for chunk in chunks:
        span = chunk.metadata.get("source_span")
        if (
            not isinstance(span, dict)
            or chunk.version_id != version_id
            or chunk.metadata.get("source_sha256") != _hash(original)
        ):
            raise DeltaProbeError("CHUNK_CITATION_IDENTITY_MISMATCH")
        first, last = span.get("start"), span.get("end")
        if type(first) is not int or type(last) is not int or not 0 <= first < last <= len(decoded):
            raise DeltaProbeError("CHUNK_CITATION_SPAN_MISMATCH")
        projected = chunk.metadata.get("projection_span")
        if isinstance(projected, dict):
            start, end = projected.get("start"), projected.get("end")
            if type(start) is not int or type(end) is not int:
                raise DeltaProbeError("CHUNK_PROJECTION_SPAN_MISMATCH")
            excerpt = projection[start:end]
        else:
            excerpt = decoded[first:last]
        if excerpt != chunk.content or _hash(chunk.content.encode()) != chunk.content_hash:
            raise DeltaProbeError("CHUNK_CITATION_CONTENT_MISMATCH")
        spans.append((first, last))
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise DeltaProbeError("DUPLICATE_CHUNK_OCCURRENCE_ID")
    return {
        "chunk_count": len(chunks),
        "distinct_chunk_ids": len(chunks),
        "distinct_source_spans": len(set(spans)),
        "version_id": version_id,
        "source_sha256": _hash(original),
        "exact_source_projection_verified": True,
    }


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True)) / (math.hypot(*left) * math.hypot(*right))


def _drift(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, Any]:
    values = []
    for old, new in zip(before, after, strict=True):
        distance = max(0.0, 1 - _cosine(json.loads(old["vector"]), json.loads(new["vector"])))
        values.append(
            {
                "ordinal": new["metadata"]["ordinal"],
                "model_input_changed": old["input_hash"] != new["input_hash"],
                "one_minus_cosine": distance,
            }
        )
    return {"diagnostic_only": True, "automatic_reindex_threshold": None, "observations": values}


async def _query_vector(runtime: BackfillRuntime, records: list[dict[str, Any]], text: str) -> tuple[float, ...]:
    request = EmbeddingRequest(
        profile_id=runtime.profile.profile_id,
        profile_revision=runtime.profile.profile_revision,
        task_kind="query",
        workspace_id=_CONTEXT.workspace_id,
        trace_id="delta-query",
        deadline=monotonic() + 30,
        items=(EmbeddingItem(item_id="query", text=text, input_hash=_hash(text.encode())),),
    )
    return (await _AuditedProvider(runtime, records).embed(request)).vectors[0]


async def _correction_window(
    runtime: BackfillRuntime,
    worker: EmbeddingIngestionService,
    record: dict[str, Any],
    query: tuple[float, ...],
    expected_chunk_id: str,
    *,
    relevance_gate: bool = True,
    observation: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    observation = {} if observation is None else observation
    work = asyncio.create_task(_drain(runtime, worker, _CONTEXT, record))
    polls = []
    streak = 0
    first_correct = None
    first_ready = None
    last_poll = record["accepted_monotonic"]
    try:
        while monotonic() - record["accepted_monotonic"] < 180:
            poll_started = monotonic()
            error_class, sqlstate = None, None
            rank = None
            ranked_ids = []
            try:
                hits = await runtime.persistence.exact_embedding_search(_CONTEXT, runtime.profile, query, limit=10)
                if any(
                    hit.source_id == record["source_id"] and hit.version_id != record["source_version_id"]
                    for hit in hits
                ):
                    raise DeltaProbeError("STALE_ACTIVE_SOURCE_RETRIEVAL")
                correct = any(hit.chunk_id == expected_chunk_id for hit in hits[:5])
                if not hits:
                    raise DeltaProbeError("EMPTY_QUALIFIED_RETRIEVAL")
                ranked_ids = [hit.chunk_id for hit in hits]
                rank = next(
                    (position for position, hit in enumerate(hits, 1) if hit.chunk_id == expected_chunk_id), None
                )
                status = "CORRECT" if correct else "READY_RELEVANCE_MISS"
                streak = streak + 1 if correct or not relevance_gate else 0
                if first_ready is None:
                    first_ready = monotonic() - record["accepted_monotonic"]
                if correct and first_correct is None:
                    first_correct = monotonic() - record["accepted_monotonic"]
            except CorpusNotReady:
                status, streak = "NOT_READY", 0
            except DatabaseUnavailable as error:
                status, streak = "DATABASE_UNAVAILABLE", 0
                error_class = (
                    type(error.__context__).__name__ if error.__context__ is not None else type(error).__name__
                )
                sqlstate = getattr(error.__context__, "sqlstate", None)
                if sqlstate == "57014":
                    status = "QUERY_TIMEOUT"
            polls.append(
                {
                    "since_acceptance_seconds": monotonic() - record["accepted_monotonic"],
                    "status": status,
                    "read_elapsed_ms": (monotonic() - poll_started) * 1000,
                    "actual_poll_gap_seconds": poll_started - last_poll,
                    "error_class": error_class,
                    "sqlstate": sqlstate,
                    "target_rank_within_10": rank,
                    "ranked_chunk_ids": ranked_ids,
                }
            )
            last_poll = poll_started
            if streak >= _SUSTAINED_POLLS:
                drain = await work
                observation.update(
                    {
                        "clock_origin": (
                            "client observed completed synchronous upload response; server publication already finished"
                        ),
                        "poll_interval_seconds": _POLL_SECONDS,
                        "required_sustained_polls": _SUSTAINED_POLLS,
                        "relevance_gate": "frozen synthetic target required in top5"
                        if relevance_gate
                        else "rank diagnostic; current full-generation availability required",
                        "first_correct_seconds": first_correct,
                        "sustained_correct_seconds": polls[-1]["since_acceptance_seconds"] if relevance_gate else None,
                        "first_ready_seconds": first_ready,
                        "sustained_ready_seconds": polls[-1]["since_acceptance_seconds"],
                        "not_ready_polls": sum(item["status"] == "NOT_READY" for item in polls),
                        "query_timeout_polls": sum(item["status"] == "QUERY_TIMEOUT" for item in polls),
                        "unavailable_polls": sum(item["status"] == "DATABASE_UNAVAILABLE" for item in polls),
                        "stale_results": 0,
                        "censored": False,
                        "polls": polls,
                    }
                )
                return drain, observation
            if work.done():
                await work
            await asyncio.sleep(_POLL_SECONDS)
        raise DeltaProbeError("CORRECTION_WINDOW_CENSORED")
    finally:
        if not work.done():
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
        observation.setdefault("censored", True)
        observation.setdefault("polls", polls)
        observation.setdefault("clock_origin", "completed synchronous upload response observed by client")
        if work.done() and not work.cancelled() and work.exception() is None:
            observation.setdefault("completed_embedding_work", work.result())


async def _verify_original(client: httpx.AsyncClient, record: dict[str, Any], original: bytes) -> dict[str, Any]:
    response = await client.get(
        f"/api/v1/workspaces/development/sources/{record['source_id']}/versions/{record['source_version_id']}/original"
    )
    if (
        response.status_code != 200
        or response.content != original
        or response.headers.get("ETag") != f'"{_hash(original)}"'
    ):
        raise DeltaProbeError("IMMUTABLE_ORIGINAL_ROUNDTRIP_FAILED")
    return {
        "source_id": record["source_id"],
        "version_id": record["source_version_id"],
        "sha256": _hash(original),
        "http_status": 200,
    }


async def _python_pair(
    runtime: BackfillRuntime, worker: EmbeddingIngestionService, client: httpx.AsyncClient
) -> dict[str, Any]:
    original = python_fixture()
    baseline = await _upload(client, original, filename="delta-100.py")
    baseline_run = await _drain(runtime, worker, _CONTEXT, baseline)
    before = await _mapping_snapshot(runtime.persistence, _CONTEXT, baseline, runtime.profile)
    edited_bytes = python_fixture(edited=True)
    edited = await _upload(client, edited_bytes, filename="delta-100.py", previous=baseline)
    plan = await _plan(runtime, _CONTEXT, edited)
    changed = await _drain(runtime, worker, _CONTEXT, edited)
    if baseline["chunk_count"] != 100 or edited["chunk_count"] != 100 or changed["statistics"]["reused_chunks"] < 95:
        raise DeltaProbeError("PYTHON_ONE_EDIT_REUSE_GATE_FAILED")
    after = await _mapping_snapshot(runtime.persistence, _CONTEXT, edited, runtime.profile)
    chunks = await _source_chunks(runtime.persistence, _CONTEXT, edited)
    _progress(
        "python-one-edit",
        reused=changed["statistics"]["reused_chunks"],
        generated=changed["statistics"]["generated_inputs"],
    )
    return {
        "baseline": baseline_run,
        "delta": changed,
        "baseline_upload": _upload_observation(baseline),
        "updated_upload": _upload_observation(edited),
        "plan_before_inference": plan,
        "drift": _drift(before, after),
        "citations": _audit_citations(chunks, edited_bytes, version_id=edited["source_version_id"]),
        "baseline_original": await _verify_original(client, baseline, original),
        "new_original": await _verify_original(client, edited, edited_bytes),
    }


async def _pdf_pair(
    runtime: BackfillRuntime, worker: EmbeddingIngestionService, target: _Target, client: httpx.AsyncClient
) -> dict[str, Any]:
    baseline, original = await _publish_pdf_fixture(runtime, target)
    baseline_run = await _drain(runtime, worker, _CONTEXT, baseline)
    before = await _mapping_snapshot(runtime.persistence, _CONTEXT, baseline, runtime.profile)
    edited, edited_bytes = await _publish_pdf_fixture(runtime, target, edited=True)
    changed = await _drain(runtime, worker, _CONTEXT, edited)
    if baseline["chunk_count"] != 100 or edited["chunk_count"] != 100 or changed["statistics"]["reused_chunks"] < 95:
        raise DeltaProbeError("PDF_DTO_ONE_EDIT_REUSE_GATE_FAILED")
    after = await _mapping_snapshot(runtime.persistence, _CONTEXT, edited, runtime.profile)
    chunks = await _source_chunks(runtime.persistence, _CONTEXT, edited)
    _, parsed = _pdf_fixture(edited=True)
    projection = parsed.extracted_text or ""
    for chunk in chunks:
        span = chunk.metadata.get("source_span")
        start, end = (span.get("start"), span.get("end")) if isinstance(span, dict) else (None, None)
        if (
            not isinstance(span, dict)
            or type(start) is not int
            or type(end) is not int
            or chunk.metadata.get("source_span_basis") != "extracted_pdf_projection"
            or chunk.page is None
            or chunk.metadata.get("source_sha256") != _hash(edited_bytes)
        ):
            raise DeltaProbeError("PDF_DTO_CITATION_PROJECTION_MISMATCH")
        if chunk.metadata.get("block_kind") == "table":
            if parsed.pdf_document is None:
                raise DeltaProbeError("PDF_DTO_TABLE_MISSING")
            table = next(
                block for block in parsed.pdf_document.blocks if block.block_id == chunk.metadata.get("block_id")
            )
            expected_cells = [cell.model_dump(exclude_defaults=True) for cell in table.cells if cell.row_start == 1]
            if (
                chunk.metadata.get("original_cells") != expected_cells
                or chunk.metadata.get("original_excerpt") != "Retention\n72"
                or chunk.metadata.get("table_row_start") != 1
                or chunk.metadata.get("table_row_end") != 2
            ):
                raise DeltaProbeError("PDF_DTO_TABLE_CITATION_MISMATCH")
        elif chunk.metadata.get("original_excerpt") != projection[start:end]:
            raise DeltaProbeError("PDF_DTO_CITATION_PROJECTION_MISMATCH")
    _progress(
        "pdf-dto-one-edit",
        reused=changed["statistics"]["reused_chunks"],
        generated=changed["statistics"]["generated_inputs"],
    )
    return {
        "producer": "fake_approved_PDF_DTO_no_PDF_parser_or_visual_inference",
        "baseline": baseline_run,
        "delta": changed,
        "drift": _drift(before, after),
        "citations": {
            "count": len(chunks),
            "version_id": edited["source_version_id"],
            "original_byte_offsets_invented": False,
            "extracted_projection_and_pages_verified": True,
            "edited_table_cells_verified": True,
            "table_chunks": sum(item.metadata.get("block_kind") == "table" for item in chunks),
        },
        "baseline_original": await _verify_original(client, baseline, original),
        "new_original": await _verify_original(client, edited, edited_bytes),
    }


async def _tenant_cold_comparison(
    runtime: BackfillRuntime,
    target: _Target,
    records: list[dict[str, Any]],
    baseline: dict[str, Any],
    before: list[dict[str, Any]],
    original: bytes,
) -> dict[str, Any]:
    context = WorkspaceContext(workspace_id="delta-foreign", trace_id="delta-tenant-isolation")
    await runtime.persistence.register_embedding_profile(context, runtime.profile)
    keys = tuple(_input_key(runtime, item) for item in await _candidates(runtime.persistence, _CONTEXT, baseline))
    if await runtime.persistence.lookup_embedding_cache(context, runtime.profile, keys=keys):
        raise DeltaProbeError("CROSS_TENANT_CACHE_DISCLOSURE")
    result = await IngestionService(runtime.persistence, asset_store=LocalAssetStore(target.assets)).ingest(
        context,
        upload=UploadInput(
            content=original, filename="delta-100.md", declared_mime="text/markdown", idempotency_key=uuid4().hex
        ),
    )
    record = {"source_id": result.job.source_id, "source_version_id": result.job.effective_version_id}
    worker = _worker(runtime, records)
    cold = await _drain(runtime, worker, context, record)
    if cold["statistics"]["reused_chunks"] != 0 or cold["statistics"]["generated_inputs"] != 100:
        raise DeltaProbeError("TENANT_COPY_MUST_GENERATE_ITS_OWN_100_INPUTS")
    after = await _mapping_snapshot(runtime.persistence, context, record, runtime.profile)
    if [item["input_hash"] for item in before] != [item["input_hash"] for item in after]:
        raise DeltaProbeError("COLD_BASELINE_MODEL_INPUTS_ARE_NOT_PAIRED")
    distances = [
        max(0.0, 1 - _cosine(json.loads(left["vector"]), json.loads(right["vector"])))
        for left, right in zip(before, after, strict=True)
    ]
    _progress("tenant-cold-full-reindex", generated=cold["statistics"]["generated_inputs"], reused=0)
    return {
        "foreign_tenant_preexisting_cache_hits": 0,
        "compared_delta_source_version": baseline["source_version_id"],
        "comparison_includes_modified_input": True,
        "cold_full_reindex": cold,
        "paired_exact_model_inputs": len(distances),
        "maximum_one_minus_cosine": max(distances),
        "claim": "observed_paired_cold_provider_work_not_inferred_GPU_kernel_time",
    }


async def _partial_restart(
    runtime: BackfillRuntime, client: httpx.AsyncClient, records: list[dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any]]:
    record = await _upload(client, markdown_fixture(namespace="restart"), filename="delta-restart.md")
    await runtime.persistence.enqueue_embedding_backfill(
        _CONTEXT, runtime.profile, source_id=record["source_id"], version_id=record["source_version_id"]
    )
    worker = _worker(runtime, records)
    if not await worker.process_one(_CONTEXT, source_id=record["source_id"], version_id=record["source_version_id"]):
        raise DeltaProbeError("PARTIAL_RESTART_PAGE_NOT_PROCESSED")
    coverage = await runtime.persistence.embedding_coverage(_CONTEXT, runtime.profile)
    physical = await _mapping_snapshot(runtime.persistence, _CONTEXT, record, runtime.profile)
    if coverage.ready or not 0 < len(physical) < 100:
        raise DeltaProbeError("PARTIAL_SEMANTIC_GENERATION_WAS_VISIBLE")
    async with runtime.persistence._transaction(_CONTEXT, operation="delta_probe_restart_read") as connection:
        row = await (await connection.execute("SELECT pg_postmaster_start_time() AS started")).fetchone()
    return record, {
        "before_restart_worker": worker.statistics(),
        "before_restart_mapping_count": len(physical),
        "before_restart_coverage": coverage.model_dump(mode="json"),
        "before_postmaster_start": row["started"].isoformat() if row else None,
    }


async def _quality(
    runtime: BackfillRuntime, record: dict[str, Any], queries: dict[int, tuple[float, ...]]
) -> dict[str, Any]:
    from scripts.workbench_embedding_evaluate import score_ranking

    chunks = {item.metadata["ordinal"]: item for item in await _source_chunks(runtime.persistence, _CONTEXT, record)}
    cases: list[dict[str, Any]] = []
    for ordinal, vector in queries.items():
        hits = await runtime.persistence.exact_embedding_search(_CONTEXT, runtime.profile, vector, limit=10)
        if any(hit.source_id == record["source_id"] and hit.version_id != record["source_version_id"] for hit in hits):
            raise DeltaProbeError("STALE_QUALITY_CITATION")
        expected = chunks[ordinal]
        cases.append(
            {
                "expected_chunk_id": expected.chunk_id,
                "ordinal": ordinal,
                "metrics": {
                    str(cutoff): score_ranking({expected.chunk_id: 3}, [hit.chunk_id for hit in hits], cutoff=cutoff)
                    for cutoff in (1, 5, 10)
                },
                "hits": [
                    {
                        "chunk_id": hit.chunk_id,
                        "source_id": hit.source_id,
                        "version_id": hit.version_id,
                        "distance": hit.distance,
                        "input_hash": hit.input_hash,
                    }
                    for hit in hits
                ],
            }
        )
    return {
        "judgment": "frozen_agent_authored_synthetic_record_labels",
        "independent_quality_dataset": False,
        "recall_at_5": sum(item["metrics"]["5"]["recall"] for item in cases) / len(cases),
        "cases": cases,
    }


async def _isolated_run(arguments: argparse.Namespace, report: dict[str, Any]) -> None:  # noqa: PLR0915
    # Ordered qualification phases share private originals and one measured admission owner.
    calls: list[dict[str, Any]] = []
    report["provider_receipts"] = calls
    async with isolated_target() as target:
        report["isolated_run_id"] = target.run_id
        async with open_backfill_runtime(
            dsn=target.app_dsn,
            model_directory=arguments.model_directory,
            capacity_config=arguments.capacity_config,
            context=_CONTEXT,
            endpoint=arguments.endpoint,
            container=arguments.container,
        ) as runtime:
            await runtime.persistence.register_embedding_profile(_CONTEXT, runtime.profile)
            worker = _worker(runtime, calls)
            async with httpx.AsyncClient(
                base_url=target.base_url, timeout=60, trust_env=False, follow_redirects=False
            ) as client:
                original = markdown_fixture()
                baseline = await _upload(client, original, filename="delta-100.md")
                if baseline["chunk_count"] != 100:
                    raise DeltaProbeError("BASELINE_REQUIRES_EXACTLY_100_STRUCTURAL_CHUNKS")
                baseline_run = await _drain(runtime, worker, _CONTEXT, baseline)
                before = await _mapping_snapshot(runtime.persistence, _CONTEXT, baseline, runtime.profile)
                _progress(
                    "markdown-baseline", chunks=len(before), generated=baseline_run["statistics"]["generated_inputs"]
                )
                queries = {
                    ordinal: await _query_vector(
                        runtime,
                        calls,
                        f"{_TOPICS[ordinal % 10]} primary asset {ordinal:03d} retention window and team owner",
                    )
                    for ordinal in (10, 42, 43)
                }
                _progress("markdown-queries-embedded")
                baseline_quality = await _quality(runtime, baseline, queries)
                _progress("markdown-baseline-quality", recall_at_5=baseline_quality["recall_at_5"])
                edited_bytes = markdown_fixture(edited=True)
                edited = await _upload(client, edited_bytes, filename="delta-100.md", previous=baseline)
                chunks = await _source_chunks(runtime.persistence, _CONTEXT, edited)
                expected = next(chunk for chunk in chunks if chunk.metadata.get("ordinal") == 42)
                plan = await _plan(runtime, _CONTEXT, edited)
                _progress("markdown-delta-plan", **plan)
                pending: dict[str, Any] = {}
                report["pending_correction_window"] = pending
                changed_run, correction = await _correction_window(
                    runtime, worker, edited, queries[42], expected.chunk_id, observation=pending
                )
                if changed_run["statistics"]["reused_chunks"] < 95 or changed_run["statistics"]["generated_inputs"] > 5:
                    raise DeltaProbeError("ONE_EDIT_DID_NOT_REUSE_95_UNCHANGED_VECTORS")
                after = await _mapping_snapshot(runtime.persistence, _CONTEXT, edited, runtime.profile)
                report["markdown_one_edit"] = {
                    "baseline": baseline_run,
                    "delta": changed_run,
                    "baseline_upload": _upload_observation(baseline),
                    "updated_upload": _upload_observation(edited),
                    "plan_before_inference": plan,
                    "baseline_quality": baseline_quality,
                    "updated_quality": await _quality(runtime, edited, queries),
                    "correction_window": correction,
                    "drift": _drift(before, after),
                    "citations": _audit_citations(chunks, edited_bytes, version_id=edited["source_version_id"]),
                    "baseline_original": await _verify_original(client, baseline, original),
                    "new_original": await _verify_original(client, edited, edited_bytes),
                }
                report.pop("pending_correction_window", None)
                _progress(
                    "markdown-one-edit",
                    reused=changed_run["statistics"]["reused_chunks"],
                    generated=changed_run["statistics"]["generated_inputs"],
                )
                previous = edited
                for phase, payload in (
                    ("duplicate_add", markdown_fixture(edited=True, duplicate=True)),
                    ("duplicate_remove", edited_bytes),
                    ("paraphrase_control", markdown_fixture(edited=True, paraphrased=True)),
                ):
                    record = await _upload(client, payload, filename="delta-100.md", previous=previous)
                    plan = await _plan(runtime, _CONTEXT, record)
                    result = await _drain(runtime, worker, _CONTEXT, record)
                    active_chunks = await _source_chunks(runtime.persistence, _CONTEXT, record)
                    keys = [
                        _input_key(runtime, item) for item in await _candidates(runtime.persistence, _CONTEXT, record)
                    ]
                    duplicate_inputs = len(keys) - len(set(keys))
                    if phase in {"duplicate_add", "duplicate_remove"} and (
                        result["statistics"]["reused_chunks"] != len(active_chunks)
                        or result["statistics"]["generated_inputs"] != 0
                        or duplicate_inputs != (1 if phase == "duplicate_add" else 0)
                    ):
                        raise DeltaProbeError("EXACT_DUPLICATE_OCCURRENCE_CACHE_OR_PROVENANCE_GATE_FAILED")
                    report[phase] = {
                        "embedding": result,
                        "plan_before_inference": plan,
                        "duplicate_exact_model_input_occurrences": duplicate_inputs,
                        "citations": _audit_citations(active_chunks, payload, version_id=record["source_version_id"]),
                    }
                    previous = record
                report["paraphrase_control"]["quality"] = await _quality(runtime, previous, queries)
                paraphrase = await _mapping_snapshot(runtime.persistence, _CONTEXT, previous, runtime.profile)
                report["paraphrase_control"]["drift_vs_changed_definition"] = _drift(after, paraphrase)
                report["incompatible_reuse_checks"] = await _incompatible_cache_checks(
                    runtime, previous, model_directory=arguments.model_directory
                )
                report["tenant_copy_paired_full_reindex"] = await _tenant_cold_comparison(
                    runtime, target, calls, edited, after, edited_bytes
                )
                report["python_one_edit"] = await _python_pair(runtime, worker, client)
                report["pdf_dto_one_edit"] = await _pdf_pair(runtime, worker, target, client)
                restart, report["partial_restart"] = await _partial_restart(runtime, client, calls)
                report["provider_receipts"] = calls
                report["admission"] = runtime.governor.summary()
                report["profile_fingerprint"] = runtime.profile.fingerprint
                report["capacity_policy_digest"] = runtime.capacity.fingerprint
                report["index_generation"] = (await runtime.persistence.current_index_generation(_CONTEXT)).model_dump(
                    mode="json"
                )
                report["semantic_coverage"] = (
                    await runtime.persistence.embedding_coverage(_CONTEXT, runtime.profile)
                ).model_dump(mode="json")
                _write(arguments.output, report)
        await target.stop_api()
        await target.restart_database()
        await target.start_api()
        async with open_backfill_runtime(
            dsn=target.app_dsn,
            model_directory=arguments.model_directory,
            capacity_config=arguments.capacity_config,
            context=_CONTEXT,
            endpoint=arguments.endpoint,
            container=arguments.container,
        ) as runtime:
            resumed = _worker(runtime, calls)
            report["partial_restart"]["after_restart"] = await _drain(runtime, resumed, _CONTEXT, restart)
            async with runtime.persistence._transaction(_CONTEXT, operation="delta_probe_restart_read") as connection:
                row = await (await connection.execute("SELECT pg_postmaster_start_time() AS started")).fetchone()
            started = row["started"].isoformat() if row else None
            if started == report["partial_restart"]["before_postmaster_start"]:
                raise DeltaProbeError("DATABASE_RESTART_NOT_OBSERVED")
            report["partial_restart"]["after_postmaster_start"] = started
            if not report["partial_restart"]["after_restart"]["coverage"]["ready"]:
                raise DeltaProbeError("RECOVERED_GENERATION_NOT_COMPLETE")
            report["admission_after_recovery"] = runtime.governor.summary()
            report["semantic_coverage"] = (
                await runtime.persistence.embedding_coverage(_CONTEXT, runtime.profile)
            ).model_dump(mode="json")
            async with httpx.AsyncClient(base_url=target.base_url, timeout=30, trust_env=False) as client:
                report["retained_originals_after_restart"] = [
                    await _verify_original(client, baseline, original),
                    await _verify_original(client, edited, edited_bytes),
                ]
        _progress("restart-recovered", ready=True, provider_receipts=len(calls))
    report["owned_infrastructure_removed_after_exit"] = True


async def _inspect_main(arguments: argparse.Namespace) -> dict[str, Any]:
    if arguments.source_id is None or _IDENTIFIER.fullmatch(arguments.source_id) is None:
        raise DeltaProbeError("EXACT_MAIN_SOURCE_ID_REQUIRED")
    settings = ApiSettings.from_env()
    if settings.database_dsn is None:
        raise DeltaProbeError("EXPLICIT_APP_DATABASE_REQUIRED")
    profile, _ = load_capacity_configuration(arguments.capacity_config)
    repository = PostgresPersistence(settings.database_dsn.get_secret_value())
    await repository.start()
    try:
        detail = await repository.get_source_detail(_CONTEXT, source_id=arguments.source_id)
        if detail is None or detail.version is None:
            raise DeltaProbeError("MAIN_SOURCE_NOT_AVAILABLE")
        return {
            "status": "READ_ONLY_MAIN_INSPECTION",
            "source_id": arguments.source_id,
            "version_id": detail.version.version_id,
            "content_sha256": detail.version.content_hash,
            "chunk_count": detail.chunk_count,
            "provider_calls": 0,
            "writes": 0,
            "coverage": (await repository.embedding_coverage(_CONTEXT, profile)).model_dump(mode="json"),
        }
    finally:
        await repository.close()


async def _preflight_main_edit(
    repository: PostgresPersistence,
    profile: EmbeddingProfile,
    counter: ExactModelCounter,
    processing: DocumentProcessingSettings,
    *,
    source_id: str,
    version_id: str,
    filename: str,
    original: bytes,
    edited: bytes,
) -> dict[str, Any]:
    upload = UploadInput(
        content=edited, filename=filename, declared_mime="text/markdown", idempotency_key="delta_preflight_only"
    )
    now = datetime.now(UTC).isoformat()
    job = IngestionJob(
        workspace_id=_CONTEXT.workspace_id,
        job_id="delta-preflight",
        source_id=source_id,
        reserved_version_id="delta-preflight-version",
        operation="update",
        expected_active_version_id=version_id,
        status="chunking",
        stage="chunking",
        source_content_sha256=_hash(edited),
        created_at=now,
        updated_at=now,
    )
    service = IngestionService(repository, processing=processing, model_counter=counter)
    publication = service._prepare(
        upload=upload, parsed=parse_source(edited, safe_basename=filename, declared_type="text/markdown"), job=job
    )
    previous = await _candidates(repository, _CONTEXT, {"source_id": source_id, "source_version_id": version_id})
    current = tuple(
        EmbeddingCandidate(
            workspace_id=item.workspace_id,
            source_id=item.source_id,
            version_id=item.version_id,
            chunk_id=item.chunk_id,
            content=item.content,
            content_hash=item.content_hash,
            metadata=item.metadata,
            version_metadata=publication.version.metadata,
        )
        for item in publication.chunks
    )

    def key(item: EmbeddingCandidate) -> tuple[str, str]:
        return _candidate_key(item, profile=profile, counter=counter, processing=processing)

    keys = tuple(dict.fromkeys(key(item) for item in current))
    verified: set[tuple[str, str]] = set()
    for offset in range(0, len(keys), 128):
        verified.update(await repository.lookup_embedding_cache(_CONTEXT, profile, keys=keys[offset : offset + 128]))
    plan = plan_chunk_reuse(previous, current, input_key=key, verified_cache_keys=frozenset(verified))
    return {
        **plan.counts(),
        "old_chunk_count": len(previous),
        "new_chunk_count": len(current),
        "old_source_sha256": _hash(original),
        "new_source_sha256": _hash(edited),
        "native_counter_revision": counter.counter_revision,
        "provider_calls": 0,
        "writes": 0,
        "preparation_owner": "existing IngestionService._prepare / _prepare_publication",
        "exact_formatted_input_keys_verified_before_upload": True,
    }


async def _main_preflight(arguments: argparse.Namespace) -> dict[str, Any]:
    settings = ApiSettings.from_env()
    if settings.database_dsn is None:
        raise DeltaProbeError("EXPLICIT_APP_DATABASE_REQUIRED")
    profile, _ = load_capacity_configuration(arguments.capacity_config)
    counter = LocalQwenTokenCounter(arguments.model_directory)
    repository = PostgresPersistence(settings.database_dsn.get_secret_value())
    await repository.start()
    try:
        detail = await repository.get_source_detail(_CONTEXT, source_id=arguments.source_id)
        if (
            detail is None
            or detail.version is None
            or detail.version.version_id != arguments.expected_version_id
            or detail.version.content_hash != arguments.expected_source_sha256
        ):
            raise DeltaProbeError("MAIN_SOURCE_COMPARE_AND_SWAP_GUARD_FAILED")
        async with httpx.AsyncClient(
            base_url=f"http://{settings.host}:{settings.port}", timeout=30, trust_env=False
        ) as client:
            response = await client.get(
                f"/api/v1/workspaces/development/sources/{arguments.source_id}/versions/{arguments.expected_version_id}/original"
            )
            if response.status_code != 200 or _hash(response.content) != arguments.expected_source_sha256:
                raise DeltaProbeError("RETAINED_MAIN_ORIGINAL_HASH_GUARD_FAILED")
            return {
                "status": "READ_ONLY_MAIN_PREFLIGHT",
                **await _preflight_main_edit(
                    repository,
                    profile,
                    counter,
                    settings.document_processing,
                    source_id=arguments.source_id,
                    version_id=arguments.expected_version_id,
                    filename=detail.source.title,
                    original=response.content,
                    edited=_comment_edit(response.content),
                ),
            }
    finally:
        await repository.close()


def _comment_edit(original: bytes) -> bytes:
    marker = re.search(rb"(?m)^ {0,3}```bash[ \t]*\r?\n", original)
    comment = b"# Delta verification: immutable generations use exact input reuse."
    if marker is None or comment in original:
        raise DeltaProbeError("EXACT_CODE_FENCE_COMMENT_INSERTION_NOT_AVAILABLE")
    newline = marker.end() - 1
    terminator = b"\r\n" if original[:newline].endswith(b"\r") else b"\n"
    return original[: newline + 1] + comment + terminator + original[newline + 1 :]


def _qualified_isolated_proof(path: Path, profile: EmbeddingProfile) -> dict[str, Any]:
    with path.open("rb") as source:
        raw = source.read(10_485_761)
    if len(raw) > 10_485_760:
        raise DeltaProbeError("ISOLATED_PROOF_EXCEEDS_BOUND")
    data = json.loads(raw)
    if (
        not isinstance(data, dict)
        or data.get("status") != "PASS"
        or data.get("mode") != "isolated"
        or data.get("profile_fingerprint") != profile.fingerprint
        or not data.get("owned_infrastructure_removed_after_exit")
    ):
        raise DeltaProbeError("QUALIFIED_SAME_PROFILE_ISOLATED_PROOF_REQUIRED")
    if data.get("recipient_code_sha256") != _implementation_fingerprints():
        raise DeltaProbeError("ISOLATED_QUALIFICATION_CODE_CHANGED")
    if any(
        data[key]["delta"]["statistics"]["reused_chunks"] < 95
        for key in ("markdown_one_edit", "python_one_edit", "pdf_dto_one_edit")
    ):
        raise DeltaProbeError("ISOLATED_95_VECTOR_REUSE_GATE_REQUIRED")
    return {
        "sha256": _hash(raw),
        "profile_fingerprint": profile.fingerprint,
        "markdown_reused": data["markdown_one_edit"]["delta"]["statistics"]["reused_chunks"],
        "python_reused": data["python_one_edit"]["delta"]["statistics"]["reused_chunks"],
        "pdf_dto_reused": data["pdf_dto_one_edit"]["delta"]["statistics"]["reused_chunks"],
    }


async def _lexical_confirmation(client: httpx.AsyncClient, record: dict[str, Any]) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/workspaces/development/search",
        json={
            "query": "Delta verification immutable generations",
            "top_k": 5,
            "profile_id": "postgres-fts-baseline",
            "expected_profile_revision": "postgres-fts-baseline-r1",
        },
    )
    if response.status_code != 200:
        raise DeltaProbeError("MAIN_LEXICAL_SEARCH_UNAVAILABLE_AFTER_PUBLICATION")
    data = response.json()
    found = [
        hit
        for hit in data["results"]
        if hit["source_id"] == record["source_id"]
        and hit["source_version_id"] == record["source_version_id"]
        and "# Delta verification: immutable generations use exact input reuse." in hit["content"]
    ]
    if not found:
        raise DeltaProbeError("NEW_INDEXED_MAIN_COMMENT_NOT_FOUND_BY_LEXICAL_HTTP")
    return {
        "http_status": 200,
        "profile_id": data["profile_id"],
        "request_id": data["request_id"],
        "corpus_revision": data["corpus_revision"],
        "query_sha256": _hash(b"Delta verification immutable generations"),
        "new_version_hits": [
            {
                "chunk_id": hit["chunk_id"],
                "source_id": hit["source_id"],
                "source_version_id": hit["source_version_id"],
                "rank": hit["rank"],
            }
            for hit in found
        ],
    }


async def _main_update(arguments: argparse.Namespace, report: dict[str, Any]) -> None:  # noqa: PLR0915
    # Every mutation is fenced by an explicit main source, version, byte digest and completed isolated proof.
    settings = ApiSettings.from_env()
    if settings.database_dsn is None:
        raise DeltaProbeError("EXPLICIT_APP_DATABASE_REQUIRED")
    profile, _ = load_capacity_configuration(arguments.capacity_config)
    report["isolated_qualification"] = _qualified_isolated_proof(arguments.isolated_proof, profile)
    async with open_backfill_runtime(
        dsn=settings.database_dsn.get_secret_value(),
        model_directory=arguments.model_directory,
        capacity_config=arguments.capacity_config,
        context=_CONTEXT,
        endpoint=arguments.endpoint,
        container=arguments.container,
        processing=settings.document_processing,
    ) as runtime:
        detail = await runtime.persistence.get_source_detail(_CONTEXT, source_id=arguments.source_id)
        if (
            detail is None
            or detail.version is None
            or detail.version.version_id != arguments.expected_version_id
            or detail.version.content_hash != arguments.expected_source_sha256
        ):
            raise DeltaProbeError("MAIN_SOURCE_COMPARE_AND_SWAP_GUARD_FAILED")
        baseline_coverage = await runtime.persistence.embedding_coverage(_CONTEXT, runtime.profile)
        if not baseline_coverage.ready:
            raise DeltaProbeError("MAIN_FULL_SEMANTIC_BASELINE_REQUIRED_BEFORE_DELTA")
        before_corpus = await runtime.persistence.corpus_snapshot(_CONTEXT)
        old = {"source_id": arguments.source_id, "source_version_id": arguments.expected_version_id}
        before = await _mapping_snapshot(runtime.persistence, _CONTEXT, old, runtime.profile)
        calls: list[dict[str, Any]] = []
        report["provider_receipts"] = calls
        worker = EmbeddingIngestionService(
            runtime.persistence,
            _AuditedProvider(runtime, calls),
            profile=runtime.profile,
            counter=runtime.counter,
            processing=settings.document_processing,
            lease_seconds=15,
        )
        async with httpx.AsyncClient(
            base_url=f"http://{settings.host}:{settings.port}", timeout=60, trust_env=False, follow_redirects=False
        ) as client:
            response = await client.get(
                f"/api/v1/workspaces/development/sources/{arguments.source_id}/versions/{arguments.expected_version_id}/original"
            )
            if response.status_code != 200 or _hash(response.content) != arguments.expected_source_sha256:
                raise DeltaProbeError("RETAINED_MAIN_ORIGINAL_HASH_GUARD_FAILED")
            original = response.content
            edited = _comment_edit(original)
            preflight = await _preflight_main_edit(
                runtime.persistence,
                runtime.profile,
                runtime.counter,
                settings.document_processing,
                source_id=arguments.source_id,
                version_id=arguments.expected_version_id,
                filename=detail.source.title,
                original=original,
                edited=edited,
            )
            if not 0 < preflight["new_vectors"] <= max(1, preflight["new_chunk_count"] // 3):
                raise DeltaProbeError("MAIN_PREFLIGHT_REQUIRES_BROAD_REINDEX_INSTEAD_OF_SMALL_DELTA")
            report["predeclared_delta_preflight"] = preflight
            report["baseline_coverage"] = baseline_coverage.model_dump(mode="json")
            report["original_sha256"] = _hash(original)
            report["updated_sha256"] = _hash(edited)
            report["edit"] = "one indexed code-comment line inserted inside an existing bash fence"
            query = await _query_vector(
                runtime, calls, "Delta verification: immutable generations use exact input reuse"
            )
            record = await _upload(client, edited, filename=detail.source.title, previous=old)
            report["source_id"] = record["source_id"]
            report["old_source_version"] = old["source_version_id"]
            report["new_source_version"] = record["source_version_id"]
            _write(arguments.output, report)
            plan = await _plan(runtime, _CONTEXT, record, processing=settings.document_processing)
            chunks = await _source_chunks(runtime.persistence, _CONTEXT, record)
            changed = [
                chunk
                for chunk in chunks
                if "# Delta verification: immutable generations use exact input reuse." in chunk.content
            ]
            if len(changed) != 1:
                raise DeltaProbeError("MAIN_CODE_COMMENT_MUST_HAVE_ONE_EXACT_CITATION")
            pending: dict[str, Any] = {}
            report["pending_correction_window"] = pending
            drain, correction = await _correction_window(
                runtime, worker, record, query, changed[0].chunk_id, relevance_gate=False, observation=pending
            )
            report.pop("pending_correction_window", None)
            after = await _mapping_snapshot(runtime.persistence, _CONTEXT, record, runtime.profile)
            coverage = await runtime.persistence.embedding_coverage(_CONTEXT, runtime.profile)
            after_corpus = await runtime.persistence.corpus_snapshot(_CONTEXT)
            old_other = {
                row.source_id: row.active_version_id
                for row in before_corpus.documents
                if row.source_id != record["source_id"]
            }
            new_other = {
                row.source_id: row.active_version_id
                for row in after_corpus.documents
                if row.source_id != record["source_id"]
            }
            if old_other != new_other or len(before_corpus.documents) != len(after_corpus.documents):
                raise DeltaProbeError("UNRELATED_MAIN_SOURCE_VERSION_CHANGED")
            if (
                not coverage.ready
                or coverage.index_generation == baseline_coverage.index_generation
                or drain["statistics"]["generated_inputs"] != preflight["new_vectors"]
                or drain["statistics"]["reused_chunks"] != preflight["reused_vectors"]
            ):
                raise DeltaProbeError("MAIN_EXACT_ONE_INPUT_DELTA_OR_GENERATION_GATE_FAILED")
            report.update(
                plan_before_inference=plan,
                upload=_upload_observation(record),
                embedding=drain,
                correction_window=correction,
                final_coverage=coverage.model_dump(mode="json"),
                provider_receipts=calls,
                admission=runtime.governor.summary(),
                citations=_audit_citations(chunks, edited, version_id=record["source_version_id"]),
                drift=_drift(before, after),
                lexical_http=await _lexical_confirmation(client, record),
                original_roundtrips=[
                    await _verify_original(client, old, original),
                    await _verify_original(client, record, edited),
                ],
                other_active_versions_unchanged=True,
                source_count=len(after_corpus.documents),
                ordinary_API_profile="lexical",
                semantic_availability="complete current internal exact-vector generation; not a Dense HTTP activation",
            )
        report["status"] = "PASS"


def main() -> int:
    """Default to offline checks; main mutation requires exact caller-supplied scope and hash fences."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("fixtures", "isolated", "inspect-main", "main-preflight", "main-update"), default="fixtures"
    )
    parser.add_argument("--run", action="store_true")
    parser.add_argument(
        "--capacity-config", type=Path, default=_ROOT / ".cache/workbench-capacity/delta-calibration-2026-12-03.json"
    )
    parser.add_argument("--model-directory", type=Path, default=Path("A:/AI/TEI/qwen3-4b"))
    parser.add_argument("--endpoint", default=_DEFAULT_ENDPOINT)
    parser.add_argument("--container", default=_DEFAULT_CONTAINER)
    parser.add_argument("--source-id")
    parser.add_argument("--expected-version-id")
    parser.add_argument("--expected-source-sha256")
    parser.add_argument("--isolated-proof", type=Path)
    parser.add_argument("--output", type=Path, default=_ROOT / "tasks/evidence/delta-2026-12-03/live-proof.json")
    arguments = parser.parse_args()
    if arguments.mode in {"isolated", "main-update"} and not arguments.run:
        parser.error("--run explicitly authorizes the selected bounded local operation")
    if arguments.mode in {"main-update", "main-preflight"} and (
        arguments.source_id is None
        or _IDENTIFIER.fullmatch(arguments.source_id) is None
        or arguments.expected_version_id is None
        or _IDENTIFIER.fullmatch(arguments.expected_version_id) is None
        or arguments.expected_source_sha256 is None
        or re.fullmatch(r"[a-f0-9]{64}", arguments.expected_source_sha256) is None
        or (arguments.mode == "main-update" and arguments.isolated_proof is None)
    ):
        parser.error(
            "Main mutation additionally requires exact source ID, expected version ID, SHA256 and isolated PASS proof."
        )
    report: dict[str, Any] = {
        "contract": "delta-runtime-proof-v1",
        "recorded_at": datetime.now(UTC).isoformat(),
        "status": "FAIL",
        "mode": arguments.mode,
        "poll_interval_seconds": _POLL_SECONDS,
        "answer_generation": "NOT_TESTED",
        "kernel_gpu_time_avoided": "NOT_MEASURED",
        "schema_revision": db_migrations.HEAD_REVISION,
        "recipient_code_sha256": _implementation_fingerprints(),
    }
    try:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None) as runner:
            if arguments.mode == "fixtures":
                report.update(fixture_counts())
            elif arguments.mode == "inspect-main":
                report.update(runner.run(_inspect_main(arguments)))
            elif arguments.mode == "main-preflight":
                report.update(runner.run(_main_preflight(arguments)))
            elif arguments.mode == "main-update":
                runner.run(_main_update(arguments, report))
            else:
                runner.run(_isolated_run(arguments, report))
                report["status"] = "PASS"
    except Exception as error:
        report["failure_code"] = str(error) if isinstance(error, DeltaProbeError) else "DELTA_PROBE_UNAVAILABLE"
        report["failure_type"] = type(error).__name__
        report["failure_location"] = [
            {"file": Path(frame.filename).name, "line": frame.lineno, "function": frame.name}
            for frame in traceback.extract_tb(error.__traceback__)[-6:]
        ]
        contexts: list[dict[str, Any]] = []
        cause = error.__context__
        while cause is not None and len(contexts) < 4:
            contexts.append(
                {
                    "type": type(cause).__name__,
                    "sqlstate": getattr(cause, "sqlstate", None),
                    "location": [
                        {"file": Path(frame.filename).name, "line": frame.lineno, "function": frame.name}
                        for frame in traceback.extract_tb(cause.__traceback__)[-4:]
                    ],
                }
            )
            cause = cause.__context__
        report["failure_context_types"] = contexts
        _write(arguments.output, report)
        print(json.dumps({"status": "FAIL", "code": report["failure_code"]}), flush=True)
        return 1
    _write(arguments.output, report)
    print(json.dumps({"status": report["status"], "output": str(arguments.output)}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
