"""Small version-bound evidence API; internal blob references never cross the wire."""

import asyncio
import re
import unicodedata
from collections.abc import Callable
from typing import Any, Literal
from urllib.parse import quote

from fastapi import FastAPI, Request
from pydantic import Field
from starlette.responses import JSONResponse, Response

from apps.workbench.api.boundary import error_response, request_meta
from apps.workbench.content.content_models import (
    ContentBox,
    ContentError,
    ContentRepresentation,
    DocumentElement,
    EvidenceReference,
    ResolvedEvidence,
)
from apps.workbench.content.evidence import EvidenceService
from apps.workbench.contracts.schemas import ContractModel, ErrorResponse, Identifier, Meta
from apps.workbench.persistence.models import WorkspaceContext

_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")
_BYTE_RANGE = re.compile(r"bytes=([0-9]{1,8})-([0-9]{1,8})?")
_TIMEOUT_SECONDS = 10


class EvidenceAssetDescriptor(ContractModel):
    """Only public byte identity and observed geometry; no storage or encryption locators."""

    asset_id: Identifier
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    media_type: str
    byte_length: int = Field(ge=1, le=8_388_608)
    derivation_parent_asset_id: Identifier | None = None
    bbox: ContentBox | None = None


class EvidenceItem(ContractModel):
    evidence: EvidenceReference
    element: DocumentElement
    representation: ContentRepresentation | None = None
    asset: EvidenceAssetDescriptor | None = None


class ChunkEvidenceResponse(Meta):
    workspace_id: Identifier
    source_id: Identifier
    version_id: Identifier
    chunk_id: Identifier
    items: list[EvidenceItem] = Field(min_length=1, max_length=256)


class SourceVersionItem(ContractModel):
    version_id: Identifier
    status: Literal["active", "superseded"]
    created_at: str
    content_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    original_available: bool
    original_byte_length: int | None = Field(default=None, ge=1, le=8_388_608)


class SourceVersionsResponse(Meta):
    workspace_id: Identifier
    source_id: Identifier
    items: list[SourceVersionItem] = Field(max_length=100)
    next_after_version_id: Identifier | None = None


def _project(record: ResolvedEvidence) -> EvidenceItem:
    asset = record.asset
    return EvidenceItem(
        evidence=record.evidence,
        element=record.element,
        representation=record.representation,
        asset=EvidenceAssetDescriptor(
            asset_id=asset.asset_id,
            content_sha256=asset.content_sha256,
            media_type=asset.media_type,
            byte_length=asset.byte_length,
            derivation_parent_asset_id=asset.derivation_parent_asset_id,
            bbox=asset.bbox,
        )
        if asset is not None
        else None,
    )


def _identifiers(*values: str) -> None:
    if any(_IDENTIFIER.fullmatch(value) is None for value in values):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")


def _version_page_parameters(source_id: str, limit: int, after_version_id: str | None) -> None:
    _identifiers(source_id)
    if after_version_id is not None:
        _identifiers(after_version_id)
    if not 1 <= limit <= 100:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")


def _range(content: bytes, value: str | None) -> tuple[bytes, dict[str, str], int]:
    if value is None:
        return content, {}, 200
    match = _BYTE_RANGE.fullmatch(value)
    if match is None:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    start = int(match[1])
    end = int(match[2]) + 1 if match[2] is not None else len(content)
    if not 0 <= start < end <= len(content):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    return content[start:end], {"Content-Range": f"bytes {start}-{end - 1}/{len(content)}"}, 206


def _range_header(request: Request) -> str | None:
    values = request.headers.getlist("range")
    if len(values) > 1:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    return values[0] if values else None


def _download_filename(value: str | None, *, version_id: str) -> str:
    if (
        value is not None
        and 1 <= len(value) <= 255
        and len(value.encode("utf-8", errors="replace")) <= 255
        and value == value.strip()
        and value not in {".", ".."}
        and not any(character in value for character in '/\\:<>"|?*')
        and not any(unicodedata.category(character) in {"Cc", "Cf", "Cs"} for character in value)
    ):
        return value
    return f"original-{version_id}.bin"


def _binary_response(
    content: bytes, *, digest: str, requested_range: str | None, filename: str = "evidence.bin"
) -> Response:
    body, headers, status = _range(content, requested_range)
    fallback = filename if filename.isascii() else "original.bin"
    disposition = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"
    return Response(
        body,
        status_code=status,
        media_type="application/octet-stream",
        headers={
            **headers,
            "Content-Disposition": disposition,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Accept-Ranges": "bytes",
            "ETag": f'"{digest}"',
        },
    )


class EvidenceRoutes:
    def __init__(
        self,
        *,
        service: EvidenceService,
        context: Callable[[Request, str], WorkspaceContext],
        failure: Callable[[Request, Exception], JSONResponse],
        ensure_running: Callable[[], None],
    ) -> None:
        self.service = service
        self.context = context
        self.failure = failure
        self.ensure_running = ensure_running

    def _error(self, request: Request, error: Exception) -> JSONResponse:
        if isinstance(error, ContentError):
            response = error_response(
                request_meta(request),
                status=error.status_code,
                code=error.code,
                message="The requested evidence could not be resolved.",
                retryable=error.retryable,
            )
        elif isinstance(error, TimeoutError):
            response = error_response(
                request_meta(request),
                status=503,
                code="ASSET_STORE_UNAVAILABLE",
                message="Evidence storage is unavailable.",
                retryable=True,
            )
        else:
            response = self.failure(request, error)
        response.headers["Cache-Control"] = "no-store"
        return response

    async def versions(
        self,
        request: Request,
        response: Response,
        workspace_id: str,
        source_id: str,
        limit: int = 25,
        after_version_id: str | None = None,
    ) -> SourceVersionsResponse | JSONResponse:
        """List retained published versions, checking byte availability independently from metadata."""
        try:
            context = self.context(request, workspace_id)
            self.ensure_running()
            _version_page_parameters(source_id, limit, after_version_id)
            async with asyncio.timeout(_TIMEOUT_SECONDS):
                page = await self.service.list_versions(
                    context, source_id=source_id, limit=limit, after_version_id=after_version_id
                )
            self.ensure_running()
            response.headers["Cache-Control"] = "no-store"
            return SourceVersionsResponse(
                **request_meta(request).model_dump(),
                workspace_id=context.workspace_id,
                source_id=source_id,
                items=[SourceVersionItem(**item.model_dump()) for item in page.items],
                next_after_version_id=page.next_after_version_id,
            )
        except Exception as error:
            return self._error(request, error)

    async def original(self, request: Request, workspace_id: str, source_id: str, version_id: str) -> Response:
        """Download the exact original for this version, preserving its version-owned filename."""
        try:
            context = self.context(request, workspace_id)
            self.ensure_running()
            _identifiers(source_id, version_id)
            requested_range = _range_header(request)
            async with asyncio.timeout(_TIMEOUT_SECONDS):
                original, content = await self.service.original(context, source_id=source_id, version_id=version_id)
            self.ensure_running()
            return _binary_response(
                content,
                digest=original.content_sha256,
                requested_range=requested_range,
                filename=_download_filename(original.filename, version_id=version_id),
            )
        except Exception as error:
            return self._error(request, error)

    async def chunk(
        self, request: Request, response: Response, workspace_id: str, source_id: str, version_id: str, chunk_id: str
    ) -> ChunkEvidenceResponse | JSONResponse:
        """Describe exact linked evidence without a client-controlled storage location."""
        try:
            context = self.context(request, workspace_id)
            self.ensure_running()
            _identifiers(source_id, version_id, chunk_id)
            async with asyncio.timeout(_TIMEOUT_SECONDS):
                records = await self.service.list_chunk(
                    context, source_id=source_id, version_id=version_id, chunk_id=chunk_id
                )
            self.ensure_running()
            response.headers["Cache-Control"] = "no-store"
            return ChunkEvidenceResponse(
                **request_meta(request).model_dump(),
                workspace_id=context.workspace_id,
                source_id=source_id,
                version_id=version_id,
                chunk_id=chunk_id,
                items=[_project(record) for record in records],
            )
        except Exception as error:
            return self._error(request, error)

    async def content(
        self, request: Request, workspace_id: str, source_id: str, version_id: str, evidence_id: str
    ) -> Response:
        """Download verified bytes as an inert attachment, with optional single bounded byte range."""
        try:
            context = self.context(request, workspace_id)
            self.ensure_running()
            _identifiers(source_id, version_id, evidence_id)
            requested_range = _range_header(request)
            async with asyncio.timeout(_TIMEOUT_SECONDS):
                record, content = await self.service.resolve(
                    context, source_id=source_id, version_id=version_id, evidence_id=evidence_id
                )
            self.ensure_running()
            return _binary_response(content, digest=record.evidence.integrity_hash, requested_range=requested_range)
        except Exception as error:
            return self._error(request, error)


def register_evidence_routes(app: FastAPI, routes: EvidenceRoutes) -> None:
    """Register additive read seams without altering search responses or historic chunk data."""
    versions = "/api/v1/workspaces/{workspace_id}/sources/{source_id}/versions/{version_id}"
    errors: dict[int | str, dict[str, Any]] = {status: {"model": ErrorResponse} for status in (409, 422)}
    app.add_api_route(
        versions + "/chunks/{chunk_id}/evidence",
        routes.chunk,
        response_model=ChunkEvidenceResponse,
        response_model_exclude_none=True,
        name="chunk_evidence",
        responses=errors,
    )
    binary = {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}
    app.add_api_route(
        versions.removesuffix("/{version_id}"),
        routes.versions,
        response_model=SourceVersionsResponse,
        name="source_versions",
        responses=errors,
    )
    app.add_api_route(
        versions + "/original",
        routes.original,
        response_class=Response,
        name="version_original",
        responses={200: {"content": binary}, 206: {"content": binary}, **errors},
        openapi_extra={
            "parameters": [
                {
                    "name": "Range",
                    "in": "header",
                    "required": False,
                    "schema": {"type": "string", "pattern": "^bytes=[0-9]{1,8}-[0-9]{0,8}$"},
                    "description": "One bounded byte range after verification of the complete original.",
                }
            ]
        },
    )
    app.add_api_route(
        versions + "/evidence/{evidence_id}/content",
        routes.content,
        response_class=Response,
        name="evidence_content",
        responses={200: {"content": binary}, 206: {"content": binary}, **errors},
        openapi_extra={
            "parameters": [
                {
                    "name": "Range",
                    "in": "header",
                    "required": False,
                    "schema": {"type": "string", "pattern": "^bytes=[0-9]{1,8}-[0-9]{0,8}$"},
                    "description": "One bounded byte range; the full asset is verified before slicing.",
                }
            ]
        },
    )
