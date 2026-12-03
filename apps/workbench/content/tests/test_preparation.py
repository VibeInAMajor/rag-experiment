"""Approved fake PDF handoffs prove coordinate lineage without running PDF inference."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import JsonValue

from apps.workbench.chunking.chunking import ChunkingInput, prepare_chunks
from apps.workbench.chunking.chunking_profiles import structural_token_profile
from apps.workbench.content import preparation
from apps.workbench.content.asset_store import LocalAssetStore
from apps.workbench.content.content_models import ContentError, ContentScope
from apps.workbench.parsing.parser_registry import ElementKind, FormatId, ParserDescriptor, parser_descriptors
from apps.workbench.parsing.parsing import (
    InspectedSource,
    ParsedDocument,
    ParsedElement,
    ProcessingClassification,
    SourceSpan,
    parse_source,
)
from apps.workbench.parsing.pdf.pdf_models import PdfBlock, PdfBox, PdfCell, PdfDocument, PdfPage, PdfVisualRegion
from apps.workbench.persistence.models import Chunk


def _scope() -> ContentScope:
    return ContentScope(workspace_id="development", source_id="document", version_id="version")


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


@pytest.fixture
def pdf_handoff(monkeypatch: pytest.MonkeyPatch) -> tuple[bytes, ParsedDocument, tuple[Chunk, ...]]:
    """Produce the reviewed PDF DTO shape directly; no real parser/GPU qualification is implied."""
    original = b"%PDF-1.7\r\nsynthetic binary evidence\x00\xff\r\n%%EOF"
    descriptor = next(item for item in parser_descriptors() if item.accepted_format_ids == (FormatId.PDF,))

    def approved(format_id: FormatId) -> ParserDescriptor:
        assert format_id is FormatId.PDF
        return replace(descriptor, available=True)

    monkeypatch.setattr(preparation, "select_parser", approved)
    pages = (PdfPage(number=1, width=200.0, height=300.0), PdfPage(number=2, width=400.0, height=500.0))
    cells = (
        PdfCell(text="Metric", row_start=0, row_end=1, column_start=0, column_end=1, column_header=True),
        PdfCell(text="Value", row_start=0, row_end=1, column_start=1, column_end=2, column_header=True),
        PdfCell(text="Capacity", row_start=1, row_end=2, column_start=0, column_end=1),
        PdfCell(text="12", row_start=1, row_end=2, column_start=1, column_end=2),
    )
    blocks = (
        PdfBlock(
            block_id="heading",
            page=1,
            kind="heading",
            text="Capacity report",
            bbox=PdfBox(left=10.0, top=10.0, right=190.0, bottom=25.0),
        ),
        PdfBlock(
            block_id="paragraph",
            page=2,
            kind="text",
            text="Capacity grew to 12 units.",
            bbox=PdfBox(left=10.0, top=10.0, right=400.5, bottom=35.0),
            heading_path=("Capacity report",),
        ),
        PdfBlock(
            block_id="table",
            page=2,
            kind="table",
            text="Metric\nValue\nCapacity\n12",
            bbox=PdfBox(left=10.0, top=100.0, right=200.0, bottom=170.0),
            cells=cells,
            row_count=2,
            column_count=2,
            caption="Observed capacity",
        ),
    )
    pdf = PdfDocument(
        source_sha256=_digest(original),
        pages=pages,
        blocks=blocks,
        parser_seconds=0.0,
        cpu_seconds=0.0,
        peak_memory_bytes=0,
        assets_revision="fake-fixture-v1",
        visual_regions=(
            PdfVisualRegion(
                region_id="visual",
                page=1,
                bbox=PdfBox(left=20.0, top=80.0, right=90.0, bottom=160.0),
                caption="Unprocessed picture",
            ),
        ),
    )
    text = "\n\n".join(block.text for block in blocks)
    inspected = InspectedSource(
        original_name="report.pdf",
        safe_basename="report.pdf",
        declared_mime="application/pdf",
        verified_mime="application/pdf",
        format_id=FormatId.PDF,
        content_sha256=_digest(original),
        bytes_count=len(original),
        detector_revision="fake-inspection-v1",
        evidence_codes=("PDF_SIGNATURE",),
    )
    parsed = ParsedDocument(
        inspected_source=inspected,
        format_id=FormatId.PDF,
        parser_id=descriptor.parser_id,
        parser_revision=descriptor.parser_revision,
        source_sha256=_digest(original),
        detector_revision=inspected.detector_revision,
        elements=(
            ParsedElement(
                element_id="pdf-layout",
                order=0,
                kind=ElementKind.PDF_LAYOUT,
                text=text,
                source_span=SourceSpan(start=0, end=len(text)),
                line_start=1,
                line_end=len(text.splitlines()),
            ),
        ),
        warning_codes=(),
        classification=ProcessingClassification(
            format_id=FormatId.PDF,
            element_kinds=(ElementKind.PDF_LAYOUT,),
            has_protected_spans=False,
            selection_reasons=("FAKE_APPROVED_DTO",),
        ),
        pdf_document=pdf,
        extracted_text=text,
        projection_sha256=_digest(text.encode()),
    )
    chunks = []
    offset = 0
    for block in blocks:
        if block.kind == "heading":
            offset += len(block.text) + 2
            continue
        excerpt = "Capacity\n12" if block.kind == "table" else block.text
        content = "| Metric | Value |\n| Capacity | 12 |" if block.kind == "table" else f"Capacity report\n{block.text}"
        metadata: dict[str, JsonValue] = {
            "source_span": {"start": offset, "end": offset + len(block.text)},
            "source_sha256": parsed.source_sha256,
            "parser_id": parsed.parser_id,
            "parser_revision": parsed.parser_revision,
            "parser_contract_revision": parsed.contract_revision,
            "block_id": block.block_id,
            "page_number": block.page,
            "source_span_basis": "extracted_pdf_projection",
            "original_excerpt": excerpt,
            "original_excerpt_sha256": _digest(excerpt.encode()),
            "source_block_sha256": _digest(block.text.encode()),
            "bbox": block.bbox.model_dump(),
            "coordinate_frame": pages[block.page - 1].coordinate_frame,
            "page_width": pages[block.page - 1].width,
            "page_height": pages[block.page - 1].height,
            "block_kind": block.kind,
        }
        if block.kind == "table":
            metadata.update(
                table_row_start=1,
                table_row_end=2,
                original_cells=[cell.model_dump(exclude_defaults=True) for cell in block.cells[2:]],
            )
        chunks.append(
            Chunk(
                **_scope().model_dump(),
                chunk_id=f"chunk_{block.block_id}",
                title="report.pdf",
                content=content,
                content_hash=_digest(content.encode()),
                page=block.page,
                metadata=metadata,
            )
        )
        offset += len(block.text) + 2
    return original, parsed, tuple(chunks)


def test_pdf_elements_preserve_pages_geometry_tables_and_projection_lineage(
    tmp_path: Path, pdf_handoff: tuple[bytes, ParsedDocument, tuple[Chunk, ...]]
) -> None:
    """PDF text locators reference extracted codepoints; the sole PDF-byte locator belongs to its root."""
    original, parsed, chunks = pdf_handoff
    store = LocalAssetStore(tmp_path)
    graph = preparation.prepare_content(
        parsed=parsed, original=original, scope=_scope(), chunks=chunks, asset_store=store
    )
    assert store.read(scope=_scope(), asset=graph.assets[0]) == original
    root = graph.elements[0]
    assert root.kind == "document"
    assert root.source_span is not None and root.source_span.unit == "byte"
    assert (root.source_span.start, root.source_span.end) == (0, len(original))
    for element in graph.elements[1:]:
        if element.source_span is not None:
            assert element.source_span.unit == "codepoint"
            assert element.source_span.coordinate_space == "derived_projection"
    paragraph_link = next(item for item in graph.chunk_links if item.chunk_id == "chunk_paragraph")
    paragraph = next(item for item in graph.elements if item.element_id == paragraph_link.element_id)
    assert paragraph.page_range == (2, 2)
    assert paragraph.bbox is not None
    assert (paragraph.bbox.page_width, paragraph.bbox.page_height, paragraph.bbox.right) == (400.0, 500.0, 400.5)
    table = next(item for item in graph.representations if item.schema_id == "pdf-table")
    assert table.source_span is None and table.projection_span is not None
    assert table.input_evidence_hashes == (parsed.source_sha256, parsed.projection_sha256)
    structure = json.loads(table.text or "")
    assert structure["cells"][3]["text"] == "12" and structure["row_count"] == 2
    rows = next(item for item in table.fields if item.name == "row_count")
    assert rows.field_type == "integer" and rows.value == 2
    visual = next(item for item in graph.elements if item.kind == "figure")
    assert visual.source_span is None and visual.bbox is not None and visual.bbox.page == 1
    assert visual.warnings == ("VISUAL_SEMANTICS_UNPROCESSED",)
    assert not any(item.element_id == visual.element_id for item in graph.chunk_links)
    for reference in graph.evidence_references:
        assert reference.locator is not None and reference.locator.coordinate_space == "derived_projection"
        assert reference.integrity_hash == _digest(original)
    for representation in graph.representations:
        if representation.representation_kind == "retrieval_projection":
            assert representation.source_span is None and representation.projection_span is not None


@pytest.mark.parametrize(
    "invalid",
    [
        "parser",
        "hash",
        "bytes",
        "projection",
        "element_span",
        "pdf_hash",
        "page",
        "chunk_hash",
        "excerpt",
        "cells",
        "geometry",
        "chunk_scope",
    ],
)
def test_malformed_pdf_handoffs_fail_before_any_asset_is_staged(
    tmp_path: Path, pdf_handoff: tuple[bytes, ParsedDocument, tuple[Chunk, ...]], invalid: str
) -> None:
    """Contradictory parser/chunker identities and offsets never create durable evidence."""
    original, parsed, chunks = pdf_handoff
    if invalid == "parser":
        parsed = replace(parsed, parser_revision="unapproved")
    elif invalid == "hash":
        parsed = replace(parsed, source_sha256="0" * 64)
    elif invalid == "bytes":
        parsed = replace(parsed, inspected_source=replace(parsed.inspected_source, bytes_count=len(original) + 1))
    elif invalid == "projection":
        parsed = replace(parsed, projection_sha256="0" * 64)
    elif invalid == "element_span":
        parsed = replace(
            parsed, elements=(replace(parsed.elements[0], source_span=SourceSpan(start=0, end=1_000_000)),)
        )
    elif invalid == "pdf_hash":
        assert parsed.pdf_document is not None
        parsed = replace(parsed, pdf_document=parsed.pdf_document.model_copy(update={"source_sha256": "0" * 64}))
    elif invalid == "page":
        chunks = (chunks[0].model_copy(update={"page": 1}), chunks[1])
    elif invalid == "chunk_hash":
        chunks = (chunks[0].model_copy(update={"content_hash": "0" * 64}), chunks[1])
    elif invalid == "excerpt":
        excerpt = "invented source claim"
        chunks = (
            chunks[0].model_copy(
                update={
                    "metadata": {
                        **chunks[0].metadata,
                        "original_excerpt": excerpt,
                        "original_excerpt_sha256": _digest(excerpt.encode()),
                    }
                }
            ),
            chunks[1],
        )
    elif invalid == "cells":
        chunks = (chunks[0], chunks[1].model_copy(update={"metadata": {**chunks[1].metadata, "original_cells": []}}))
    elif invalid == "geometry":
        chunks = (chunks[0].model_copy(update={"metadata": {**chunks[0].metadata, "page_width": 100.0}}), chunks[1])
    elif invalid == "chunk_scope":
        chunks = (chunks[0].model_copy(update={"workspace_id": "foreign"}), chunks[1])
    with pytest.raises(ContentError, match="CONTENT_CONTRACT_VIOLATION"):
        preparation.prepare_content(
            parsed=parsed, original=original, scope=_scope(), chunks=chunks, asset_store=LocalAssetStore(tmp_path)
        )
    assert not list(tmp_path.rglob("*.staged")) and not list(tmp_path.rglob("*.blob"))


def test_markdown_structure_retains_original_and_projection_coordinates(tmp_path: Path) -> None:
    """A removed comment changes projection coordinates without changing original evidence."""
    original = "# Заголовок\r\n\r\nBefore <!-- exact original comment --> after.\r\n".encode()
    parsed = parse_source(original, safe_basename="original.md")
    prepared = prepare_chunks(
        ChunkingInput(
            parsed_document=parsed,
            normalized_content=original.decode(),
            workspace_id=_scope().workspace_id,
            source_id=_scope().source_id,
            source_version_id=_scope().version_id,
        ),
        profile=structural_token_profile(),
    )
    graph = preparation.prepare_content(
        parsed=parsed,
        original=original,
        scope=_scope(),
        chunks=tuple(item.to_chunk(title="original.md") for item in prepared),
        asset_store=LocalAssetStore(tmp_path),
    )
    structure = next(
        item
        for item in graph.representations
        if item.representation_kind == "extracted_structure" and "Before" in (item.text or "")
    )
    assert structure.source_span is not None and structure.projection_span is not None
    assert structure.source_span.end > structure.projection_span.end
    assert "exact original comment" not in (structure.text or "")
    excerpt = original.decode()[structure.source_span.start : structure.source_span.end]
    assert "exact original comment" in excerpt
