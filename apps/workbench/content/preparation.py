"""Map the approved parser/chunker handoff to one immutable content graph."""

import hashlib
import json
from collections.abc import Sequence

from pydantic import ValidationError

from apps.workbench.chunking.chunking import ChunkingInput, _validate_source
from apps.workbench.chunking.chunking_profiles import ChunkingError
from apps.workbench.content.asset_store import AssetStorePort
from apps.workbench.content.content_models import (
    ChunkEvidenceLink,
    ContentBox,
    ContentError,
    ContentRepresentation,
    ContentScope,
    DocumentElement,
    EvidenceReference,
    PreparedContent,
    RepresentationField,
    SourceLocator,
)
from apps.workbench.parsing.markdown_projection import MarkdownProjection, project_markdown
from apps.workbench.parsing.parser_registry import ElementKind, FormatId, ParsingError, format_rules, select_parser
from apps.workbench.parsing.parsing import ParsedDocument, ParsedElement
from apps.workbench.parsing.pdf.pdf_models import PdfBlock, PdfDocument, PdfVisualRegion
from apps.workbench.persistence.models import Chunk

_REVISION = "parsed-content-v1"


def _identity(scope: ContentScope, *parts: str) -> str:
    return hashlib.sha256(json.dumps((*scope.model_dump().values(), *parts)).encode()).hexdigest()


def _input_hashes(parsed: ParsedDocument) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys((parsed.source_sha256, *((parsed.projection_sha256,) if parsed.projection_sha256 else ())))
    )


def _span(start: int, end: int, *, projected: bool = False, binary: bool = False) -> SourceLocator:
    return SourceLocator(
        unit="byte" if binary else "codepoint",
        coordinate_space="derived_projection" if projected else "original",
        start=start,
        end=end,
    )


def _element_locator(element: ParsedElement, projection: MarkdownProjection | None, *, pdf: bool) -> SourceLocator:
    start, end = element.source_span.start, element.source_span.end
    if projection is not None:
        start, end = projection.source_bounds(start, end)
    return _span(start, end, projected=pdf)


def _structure_representation(
    *,
    scope: ContentScope,
    element: DocumentElement,
    parsed: ParsedDocument,
    text: str,
    fields: tuple[RepresentationField, ...],
    projection_span: SourceLocator | None = None,
    schema_id: str = "parsed-element",
) -> ContentRepresentation:
    locator = element.source_span
    return ContentRepresentation(
        **scope.model_dump(),
        representation_id=_identity(scope, element.element_id, "structure"),
        element_id=element.element_id,
        representation_kind="extracted_structure",
        text=text,
        provenance_kind="deterministic_parse",
        processor_id=parsed.parser_id,
        processor_revision=parsed.parser_revision,
        input_evidence_hashes=_input_hashes(parsed),
        schema_id=schema_id,
        schema_revision="1",
        fields=fields,
        source_span=locator if locator is not None and locator.coordinate_space == "original" else None,
        projection_span=projection_span
        or (locator if locator is not None and locator.coordinate_space == "derived_projection" else None),
        extraction_method="approved_parser",
    )


def _field(name: str, value: str) -> RepresentationField:
    return RepresentationField(
        name=name,
        field_type="string",
        value=value,
        provenance_kind="deterministic_parse",
        verification_state="observed",
    )


def _integer_field(name: str, value: int) -> RepresentationField:
    return RepresentationField(
        name=name,
        field_type="integer",
        value=value,
        provenance_kind="deterministic_parse",
        verification_state="observed",
    )


def _parsed_elements(
    *, scope: ContentScope, parsed: ParsedDocument, original: bytes, root: DocumentElement
) -> tuple[list[DocumentElement], list[ContentRepresentation]]:
    identifiers = {item.element_id: _identity(scope, item.element_id) for item in parsed.elements}
    projection = project_markdown(original.decode("utf-8-sig")) if parsed.format_id is FormatId.MARKDOWN else None
    elements = [root]
    representations = [
        _structure_representation(
            scope=scope,
            element=root,
            parsed=parsed,
            text=json.dumps({"format": parsed.format_id.value, "element_count": len(parsed.elements)}, sort_keys=True),
            fields=(_field("format", parsed.format_id.value),),
        )
    ]
    for item in parsed.elements:
        element = DocumentElement(
            **scope.model_dump(),
            element_id=identifiers[item.element_id],
            parent_element_id=identifiers.get(item.parent_anchor or "", root.element_id),
            kind=item.kind,
            sequence=item.order + 1,
            source_span=_element_locator(item, projection, pdf=parsed.format_id is FormatId.PDF),
            processing_revision=_REVISION,
            warnings=item.warning_codes,
        )
        elements.append(element)
        representations.append(
            _structure_representation(
                scope=scope,
                element=element,
                parsed=parsed,
                text=item.text,
                fields=(_field("kind", item.kind.value),),
                projection_span=_span(item.source_span.start, item.source_span.end, projected=True)
                if projection is not None
                else None,
            )
        )
    return elements, representations


def _pdf_elements(
    *, scope: ContentScope, parsed: ParsedDocument, root: DocumentElement
) -> tuple[list[DocumentElement], list[ContentRepresentation]]:
    pdf = parsed.pdf_document
    if pdf is None:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    elements, representations = _parsed_elements(scope=scope, parsed=parsed, original=b"", root=root)
    layout = next(item for item in elements if item.kind is ElementKind.PDF_LAYOUT)
    offset = 0
    for block in pdf.blocks:
        element = DocumentElement(
            **scope.model_dump(),
            element_id=_identity(scope, "pdf-block", block.block_id),
            parent_element_id=layout.element_id,
            kind="table"
            if block.kind == "table"
            else ElementKind.HEADING
            if block.kind == "heading"
            else ElementKind.PARAGRAPH,
            sequence=len(elements),
            source_span=_span(offset, offset + len(block.text), projected=True),
            page_range=(block.page, block.page),
            bbox=_pdf_box(pdf, block),
            processing_revision=_REVISION,
            warnings=block.warning_codes,
        )
        elements.append(element)
        representations.append(
            _structure_representation(
                scope=scope,
                element=element,
                parsed=parsed,
                text=block.model_dump_json() if block.kind == "table" else block.text,
                fields=(
                    _field("block_kind", block.kind),
                    _field("block_id", block.block_id),
                    _integer_field("page", block.page),
                    RepresentationField(
                        name="heading_path",
                        field_type="string_list",
                        value=block.heading_path,
                        provenance_kind="deterministic_parse",
                        verification_state="observed",
                    ),
                    RepresentationField(
                        name="caption",
                        field_type="string",
                        value=block.caption,
                        provenance_kind="deterministic_parse",
                        verification_state="observed",
                    ),
                    *(
                        (
                            _integer_field("row_count", block.row_count),
                            _integer_field("column_count", block.column_count),
                        )
                        if block.kind == "table"
                        else ()
                    ),
                ),
                schema_id="pdf-table" if block.kind == "table" else "pdf-block",
            )
        )
        offset += len(block.text) + 2
    for region in pdf.visual_regions:
        element = DocumentElement(
            **scope.model_dump(),
            element_id=_identity(scope, "pdf-visual", region.region_id),
            parent_element_id=layout.element_id,
            kind="figure",
            sequence=len(elements),
            page_range=(region.page, region.page),
            bbox=_pdf_box(pdf, region),
            processing_revision=_REVISION,
            warnings=("VISUAL_SEMANTICS_UNPROCESSED",),
        )
        elements.append(element)
        representations.append(
            _structure_representation(
                scope=scope,
                element=element,
                parsed=parsed,
                text=region.model_dump_json(),
                fields=(_field("region_kind", region.kind), _field("processing_status", region.processing_status)),
                schema_id="pdf-visual-region",
            )
        )
    return elements, representations


def _pdf_box(pdf: PdfDocument, region: PdfBlock | PdfVisualRegion) -> ContentBox:
    page = pdf.pages[region.page - 1]
    return ContentBox(
        page=region.page,
        coordinate_frame=page.coordinate_frame,
        page_width=page.width,
        page_height=page.height,
        **region.bbox.model_dump(),
    )


def _chunk_owner(chunk: Chunk, elements: Sequence[DocumentElement], *, pdf: bool) -> DocumentElement:
    span = _metadata_span(chunk, "source_span", projected=pdf)
    if span is not None:
        candidates = [
            item
            for item in elements[1:]
            if item.source_span is not None
            and item.source_span.unit == span.unit
            and item.source_span.coordinate_space == span.coordinate_space
            and item.source_span.start <= span.start <= span.end <= item.source_span.end
        ]
        if candidates:
            return min(
                candidates, key=lambda item: item.source_span.end - item.source_span.start if item.source_span else 0
            )
    return elements[0]


def _metadata_span(chunk: Chunk, key: str, *, projected: bool = False) -> SourceLocator | None:
    value: object = chunk.metadata.get(key)
    if value is None:
        return None
    if isinstance(value, dict):
        start, end = value.get("start"), value.get("end")
        if type(start) is int and type(end) is int and 0 <= start <= end:
            return _span(start, end, projected=projected)
    raise ContentError("CONTENT_CONTRACT_VIOLATION")


def _projection(
    *, scope: ContentScope, chunk: Chunk, element: DocumentElement, parsed: ParsedDocument
) -> ContentRepresentation:
    derived = parsed.format_id is FormatId.PDF
    source_span = _metadata_span(chunk, "source_span", projected=derived)
    projection_span = _metadata_span(chunk, "projection_span", projected=True)
    return ContentRepresentation(
        **scope.model_dump(),
        representation_id=_identity(scope, "chunk-projection", chunk.chunk_id),
        element_id=element.element_id,
        representation_kind="retrieval_projection",
        text=chunk.content,
        provenance_kind="deterministic_parse",
        processor_id="qualified-chunker",
        processor_revision=_REVISION,
        input_evidence_hashes=_input_hashes(parsed),
        source_span=source_span if not derived else None,
        projection_span=source_span if derived else projection_span,
        extraction_method="approved_chunker",
    )


def _original_excerpt(chunk: Chunk, *, original: bytes, pdf: bool) -> str | None:
    if pdf:
        excerpt = chunk.metadata.get("original_excerpt")
        return excerpt if isinstance(excerpt, str) and len(excerpt) <= 32768 else None
    span = _metadata_span(chunk, "source_span")
    if span is None:
        return None
    excerpt = original.decode("utf-8-sig")[span.start : span.end]
    return excerpt if len(excerpt) <= 32768 else None


def _validate_handoff(parsed: ParsedDocument, original: bytes, scope: ContentScope, chunks: Sequence[Chunk]) -> None:
    if not isinstance(parsed, ParsedDocument) or not isinstance(original, bytes):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    try:
        descriptor = select_parser(parsed.format_id)
        if (descriptor.parser_id, descriptor.parser_revision) != (parsed.parser_id, parsed.parser_revision):
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        if hashlib.sha256(original).hexdigest() != parsed.source_sha256:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        text = parsed.extracted_text if parsed.format_id is FormatId.PDF else original.decode("utf-8-sig")
        _validate_source(
            ChunkingInput(
                parsed_document=parsed,
                normalized_content=text or "",
                workspace_id=scope.workspace_id,
                source_id=scope.source_id,
                source_version_id=scope.version_id,
            )
        )
        if parsed.inspected_source.bytes_count != len(original) or len(original) > descriptor.max_bytes:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        rule = next(item for item in format_rules() if item.format_id is parsed.format_id)
        if parsed.inspected_source.verified_mime != rule.verified_mime:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        if parsed.format_id is FormatId.PDF:
            if parsed.pdf_document is None or len(parsed.elements) != 1:
                raise ContentError("CONTENT_CONTRACT_VIOLATION")
            PdfDocument.model_validate_json(parsed.pdf_document.model_dump_json())
        if len(chunks) > 10_000 or any(not isinstance(item, Chunk) for item in chunks):
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        if len({item.chunk_id for item in chunks}) != len(chunks):
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        for chunk in chunks:
            _validate_chunk(chunk, scope=scope, parsed=parsed, original=original)
    except (ChunkingError, ParsingError, ValidationError, UnicodeError):
        raise ContentError("CONTENT_CONTRACT_VIOLATION") from None


def _validate_chunk(chunk: Chunk, *, scope: ContentScope, parsed: ParsedDocument, original: bytes) -> None:
    if (chunk.workspace_id, chunk.source_id, chunk.version_id) != (
        scope.workspace_id,
        scope.source_id,
        scope.version_id,
    ):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    expected = {
        "source_sha256": parsed.source_sha256,
        "parser_id": parsed.parser_id,
        "parser_revision": parsed.parser_revision,
        "parser_contract_revision": parsed.contract_revision,
    }
    if any(chunk.metadata.get(key) != value for key, value in expected.items()):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    if hashlib.sha256(chunk.content.encode("utf-8")).hexdigest() != chunk.content_hash:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    pdf = parsed.format_id is FormatId.PDF
    span = _metadata_span(chunk, "source_span", projected=pdf)
    text = parsed.extracted_text if pdf else original.decode("utf-8-sig")
    if span is None or text is None or not 0 <= span.start < span.end <= len(text):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    if pdf:
        _validate_pdf_chunk(chunk, parsed=parsed, span=span)
    elif parsed.format_id is FormatId.MARKDOWN:
        projection = project_markdown(text)
        projected = _metadata_span(chunk, "projection_span", projected=True)
        if (
            projected is None
            or not 0 <= projected.start < projected.end <= len(projection.text)
            or projection.source_bounds(projected.start, projected.end) != (span.start, span.end)
            or projection.text[projected.start : projected.end] != chunk.content
        ):
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
    elif text[span.start : span.end] != chunk.content:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")


def _validate_pdf_chunk(chunk: Chunk, *, parsed: ParsedDocument, span: SourceLocator) -> None:
    pdf = parsed.pdf_document
    if pdf is None:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    offset = 0
    for block in pdf.blocks:
        if block.block_id == chunk.metadata.get("block_id"):
            break
        offset += len(block.text) + 2
    else:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    page = pdf.pages[block.page - 1]
    expected_geometry = {
        "bbox": block.bbox.model_dump(),
        "coordinate_frame": page.coordinate_frame,
        "page_width": page.width,
        "page_height": page.height,
        "block_kind": block.kind,
    }
    if any(chunk.metadata.get(key) != value for key, value in expected_geometry.items()):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    excerpt = chunk.metadata.get("original_excerpt")
    if (
        chunk.page != block.page
        or chunk.metadata.get("page_number") != block.page
        or chunk.metadata.get("source_span_basis") != "extracted_pdf_projection"
        or not offset <= span.start < span.end <= offset + len(block.text)
        or not isinstance(excerpt, str)
        or hashlib.sha256(excerpt.encode("utf-8")).hexdigest() != chunk.metadata.get("original_excerpt_sha256")
        or hashlib.sha256(block.text.encode("utf-8")).hexdigest() != chunk.metadata.get("source_block_sha256")
    ):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    if block.kind == "table":
        start, end = chunk.metadata.get("table_row_start"), chunk.metadata.get("table_row_end")
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= block.row_count:
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
        cells = tuple(cell for cell in block.cells if cell.row_start < end and cell.row_end > start)
        expected = "\n".join(cell.text for cell in sorted(cells, key=lambda cell: (cell.row_start, cell.column_start)))
        if (
            excerpt != expected
            or chunk.metadata.get("original_cells") != [cell.model_dump(exclude_defaults=True) for cell in cells]
            or (span.start, span.end) != (offset, offset + len(block.text))
        ):
            raise ContentError("CONTENT_CONTRACT_VIOLATION")
    elif block.text[span.start - offset : span.end - offset] != excerpt:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")


def prepare_content(
    *,
    parsed: ParsedDocument,
    original: bytes,
    scope: ContentScope,
    chunks: Sequence[Chunk],
    asset_store: AssetStorePort,
) -> PreparedContent:
    """
    Verify the approved handoff and finalize bytes before the existing SQL transaction.

    SQL failure can leave a committed orphan. Collection requires an explicit grace
    interval and a fresh authoritative reference check; this function never deletes it.
    """
    _validate_handoff(parsed, original, scope, chunks)
    try:
        return _prepare_graph(parsed=parsed, original=original, scope=scope, chunks=chunks, asset_store=asset_store)
    except ValidationError:
        raise ContentError("CONTENT_CONTRACT_VIOLATION") from None


def _prepare_graph(
    *,
    parsed: ParsedDocument,
    original: bytes,
    scope: ContentScope,
    chunks: Sequence[Chunk],
    asset_store: AssetStorePort,
) -> PreparedContent:
    asset = asset_store.put_staged(
        content=original,
        scope=scope,
        media_type=parsed.inspected_source.verified_mime,
        expected_sha256=parsed.source_sha256,
    )
    root = DocumentElement(
        **scope.model_dump(),
        element_id=_identity(scope, "document"),
        kind="document",
        sequence=0,
        origin_type="direct_source",
        source_span=_span(0, len(original), binary=True),
        processing_revision=_REVISION,
    )
    if parsed.format_id is FormatId.PDF:
        elements, representations = _pdf_elements(scope=scope, parsed=parsed, root=root)
    else:
        elements, representations = _parsed_elements(scope=scope, parsed=parsed, original=original, root=root)
    representations.insert(
        0,
        ContentRepresentation(
            **scope.model_dump(),
            representation_id=_identity(scope, "original"),
            element_id=root.element_id,
            representation_kind="original_source",
            encoding="binary",
            content_type=asset.media_type,
            asset_id=asset.asset_id,
            provenance_kind="direct_source",
            processor_id="original-upload",
            processor_revision=_REVISION,
            input_evidence_hashes=(parsed.source_sha256,),
            source_span=root.source_span,
        ),
    )
    references = []
    links = []
    for chunk in chunks:
        element = _chunk_owner(chunk, elements, pdf=parsed.format_id is FormatId.PDF)
        representation = _projection(scope=scope, chunk=chunk, element=element, parsed=parsed)
        representations.append(representation)
        reference = EvidenceReference(
            **scope.model_dump(),
            evidence_id=_identity(scope, "chunk-evidence", chunk.chunk_id),
            element_id=element.element_id,
            representation_id=representation.representation_id,
            asset_id=asset.asset_id,
            locator=representation.source_span or representation.projection_span,
            processing_revision=_REVISION,
            integrity_hash=asset.content_sha256,
        )
        references.append(reference)
        links.append(
            ChunkEvidenceLink(
                **scope.model_dump(),
                chunk_id=chunk.chunk_id,
                element_id=element.element_id,
                representation_id=representation.representation_id,
                evidence_id=reference.evidence_id,
                original_excerpt=_original_excerpt(chunk, original=original, pdf=parsed.format_id is FormatId.PDF),
            )
        )
    graph = PreparedContent(
        **scope.model_dump(),
        elements=tuple(elements),
        representations=tuple(representations),
        assets=(asset,),
        evidence_references=tuple(references),
        chunk_links=tuple(links),
    )
    committed = asset_store.commit(scope=scope, asset=asset)
    asset_store.read(scope=scope, asset=committed)
    return graph.model_copy(update={"assets": (committed,)})
