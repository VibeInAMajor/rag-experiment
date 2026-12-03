"""Provider-neutral, immutable content records and cross-reference validation."""

from __future__ import annotations

import re
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StringConstraints, field_validator, model_validator

from apps.workbench.contracts.schemas import ContractModel, Identifier
from apps.workbench.parsing.parser_registry import ElementKind

_Sha256 = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
_ErrorCode = Literal[
    "EVIDENCE_NOT_AVAILABLE",
    "EVIDENCE_VERSION_MISMATCH",
    "EVIDENCE_INCOMPLETE",
    "CONTENT_CONTRACT_VIOLATION",
    "ASSET_STORE_UNAVAILABLE",
    "ASSET_INTEGRITY_ERROR",
]
_ERROR_STATUS = {
    "EVIDENCE_NOT_AVAILABLE": 404,
    "EVIDENCE_VERSION_MISMATCH": 409,
    "EVIDENCE_INCOMPLETE": 409,
    "CONTENT_CONTRACT_VIOLATION": 422,
    "ASSET_STORE_UNAVAILABLE": 503,
    "ASSET_INTEGRITY_ERROR": 503,
}


def _media_type(value: str) -> str:
    if re.fullmatch(r"[a-z0-9!#$&^_.+-]+/[a-z0-9!#$&^_.+-]+", value) is None:
        raise ValueError("Invalid content media type")
    if value in {"text/html", "application/xhtml+xml", "image/svg+xml", "application/x-executable"}:
        raise ValueError("Executable representations are not supported")
    return value


class ContentError(Exception):
    """A payload-free failure safe to project through the existing HTTP envelope."""

    def __init__(self, code: _ErrorCode) -> None:
        self.code = code
        self.status_code = _ERROR_STATUS[code]
        self.retryable = self.status_code == 503
        super().__init__(code)


class _FrozenModel(ContractModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class ContentScope(_FrozenModel):
    """Exact immutable owner; scope originates from a server-resolved workspace."""

    workspace_id: Identifier
    source_id: Identifier
    version_id: Identifier


class SourceLocator(_FrozenModel):
    """Half-open bounds with explicit units and original/projection coordinates."""

    unit: Literal["byte", "codepoint", "line"]
    coordinate_space: Literal["original", "derived_projection"]
    start: int = Field(ge=0)
    end: int = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> SourceLocator:
        if self.end < self.start or (self.unit == "line" and self.start < 1):
            raise ValueError("Invalid source bounds")
        return self


class ContentBox(_FrozenModel):
    """Observed geometry in a declared page coordinate system."""

    page: int = Field(ge=1, le=100_000)
    coordinate_frame: Literal["top-left-unrotated-mediabox-points", "top-left-pixels"]
    page_width: float = Field(gt=0, le=1_000_000)
    page_height: float = Field(gt=0, le=1_000_000)
    left: float = Field(ge=0)
    top: float = Field(ge=0)
    right: float = Field(gt=0)
    bottom: float = Field(gt=0)

    @model_validator(mode="after")
    def _inside_page(self) -> ContentBox:
        # The existing PDF extraction contract retains up to one point of boundary tolerance.
        tolerance = 1 if self.coordinate_frame == "top-left-unrotated-mediabox-points" else 0
        if not (
            self.left < self.right <= self.page_width + tolerance
            and self.top < self.bottom <= self.page_height + tolerance
        ):
            raise ValueError("Invalid content geometry")
        return self


class DocumentElement(ContentScope):
    """
    One occurrence; parser kinds retain the central registry vocabulary.

    Page/table/visual/graph kinds describe stored content, without qualifying a parser.
    """

    element_id: Identifier
    parent_element_id: Identifier | None = None
    kind: ElementKind | Literal["document", "page", "table", "figure", "diagram", "chart", "code", "mermaid", "graph"]
    sequence: int = Field(ge=0, le=100_000)
    origin_type: Literal["direct_source", "deterministic_parse", "model_inferred", "human_verified"] = (
        "deterministic_parse"
    )
    source_span: SourceLocator | None = None
    page_range: tuple[int, int] | None = None
    bbox: ContentBox | None = None
    verification_state: Literal["observed", "unverified", "reviewed"] = "observed"
    processing_revision: Identifier
    warnings: tuple[Identifier, ...] = Field(default=(), max_length=64)
    related_element_ids: tuple[Identifier, ...] = Field(default=(), max_length=256)

    @model_validator(mode="after")
    def _provenance(self) -> DocumentElement:
        if self.origin_type == "model_inferred" and self.verification_state != "unverified":
            raise ValueError("Inferred content must remain unverified")
        if self.parent_element_id == self.element_id or self.element_id in self.related_element_ids:
            raise ValueError("An element cannot reference itself")
        if self.page_range is not None and not (1 <= self.page_range[0] <= self.page_range[1] <= 100_000):
            raise ValueError("Invalid page range")
        if (
            self.bbox is not None
            and self.page_range is not None
            and not self.page_range[0] <= self.bbox.page <= self.page_range[1]
        ):
            raise ValueError("Geometry belongs to a different page")
        return self


class RepresentationField(_FrozenModel):
    """A typed nullable extraction field with its own evidence and trust state."""

    name: Identifier
    field_type: Literal["string", "integer", "number", "boolean", "string_list"]
    value: str | int | float | bool | tuple[str, ...] | None
    nullable: bool = True
    provenance_kind: Literal["direct_source", "deterministic_parse", "model_inferred", "human_verified"]
    verification_state: Literal["observed", "unverified", "reviewed"]
    evidence_ids: tuple[Identifier, ...] = Field(default=(), max_length=64)

    @model_validator(mode="after")
    def _typed_value(self) -> RepresentationField:
        if self.value is None:
            if not self.nullable:
                raise ValueError("A required field cannot be unknown")
        else:
            expected = {
                "string": (str,),
                "integer": (int,),
                "number": (int, float),
                "boolean": (bool,),
                "string_list": (tuple,),
            }[self.field_type]
            if type(self.value) not in expected:
                raise ValueError("Extraction value does not match its declared type")
            if isinstance(self.value, str) and len(self.value) > 8192:
                raise ValueError("Extraction value is too large")
            if isinstance(self.value, tuple) and (len(self.value) > 128 or any(len(x) > 1024 for x in self.value)):
                raise ValueError("Extraction values are too large")
        if self.provenance_kind == "model_inferred" and self.verification_state != "unverified":
            raise ValueError("Inferred fields must remain unverified")
        return self


class ContentRepresentation(ContentScope):
    """One rendition of an occurrence, separate from original evidence bytes."""

    representation_id: Identifier
    element_id: Identifier
    representation_kind: Literal[
        "original_source",
        "OCR_text",
        "extracted_structure",
        "structured_graph",
        "deterministic_summary",
        "model_description",
        "retrieval_projection",
    ]
    encoding: Literal["utf-8", "binary"] = "utf-8"
    content_type: str = Field(default="text/plain", min_length=1, max_length=128)
    text: str | None = Field(default=None, max_length=1_048_576)
    asset_id: Identifier | None = None
    provenance_kind: Literal["direct_source", "deterministic_parse", "model_inferred", "human_verified"]
    processor_id: Identifier
    processor_revision: Identifier
    input_evidence_hashes: tuple[_Sha256, ...] = Field(default=(), max_length=64)
    schema_id: Identifier | None = None
    schema_revision: Identifier | None = None
    fields: tuple[RepresentationField, ...] = Field(default=(), max_length=128)
    confidence: float | None = Field(default=None, ge=0, le=1)
    status: Literal["ready", "unverified", "failed"] = "ready"
    source_span: SourceLocator | None = None
    projection_span: SourceLocator | None = None
    extraction_method: Identifier | None = None
    model_revision: Identifier | None = None
    prompt_revision: Identifier | None = None
    verification_state: Literal["observed", "unverified", "reviewed"] = "observed"

    @field_validator("content_type")
    @classmethod
    def _safe_media_type(cls, value: str) -> str:
        return _media_type(value)

    @model_validator(mode="after")
    def _representation_contract(self) -> ContentRepresentation:
        if (self.text is None) == (self.asset_id is None):
            raise ValueError("A representation needs exactly one text or asset payload")
        if self.text is not None and self.encoding != "utf-8":
            raise ValueError("Inline text requires UTF-8")
        if (self.schema_id is None) != (self.schema_revision is None) or (self.fields and self.schema_id is None):
            raise ValueError("Structured fields require a versioned schema")
        if len({item.name for item in self.fields}) != len(self.fields):
            raise ValueError("Duplicate extraction field")
        if self.provenance_kind == "model_inferred":
            if self.verification_state != "unverified" or self.status != "unverified":
                raise ValueError("Inferred representations must remain unverified")
            if self.representation_kind == "original_source":
                raise ValueError("A model inference cannot be original evidence")
        if self.representation_kind == "model_description" and self.provenance_kind != "model_inferred":
            raise ValueError("A model description must disclose inference")
        if self.provenance_kind in {"direct_source", "human_verified"} and any(
            item.provenance_kind == "model_inferred" for item in self.fields
        ):
            raise ValueError("Inferred fields cannot be promoted to direct or verified source")
        if self.source_span is not None and self.source_span.coordinate_space != "original":
            raise ValueError("Original offsets must use original coordinates")
        if self.projection_span is not None and self.projection_span.coordinate_space != "derived_projection":
            raise ValueError("Projection offsets must use projection coordinates")
        return self

    def project_fields(self) -> str:
        """Produce stable search text without changing field provenance or unknowns."""
        lines = []
        for item in self.fields:
            if item.value is None:
                continue
            value = ", ".join(item.value) if isinstance(item.value, tuple) else str(item.value)
            lines.append(f"{item.name}: {value}")
        return "\n".join(lines)


class DocumentAsset(ContentScope):
    """Immutable byte identity; storage_ref is internal and never an HTTP locator."""

    asset_id: Identifier
    content_sha256: _Sha256
    media_type: str = Field(min_length=1, max_length=128)
    byte_length: int = Field(ge=1, le=8_388_608)
    storage_ref: str = Field(pattern=r"^[a-f0-9]{32}$")
    derivation_parent_asset_id: Identifier | None = None
    bbox: ContentBox | None = None
    storage_state: Literal["staged", "committed", "orphaned"] = "staged"
    retention_class: Literal["original", "derived", "temporary"] = "original"
    encryption_metadata_ref: Identifier | None = None

    @field_validator("media_type")
    @classmethod
    def _safe_media_type(cls, value: str) -> str:
        return _media_type(value)

    @model_validator(mode="after")
    def _derivation(self) -> DocumentAsset:
        if self.derivation_parent_asset_id == self.asset_id:
            raise ValueError("An asset cannot derive from itself")
        if self.bbox is not None and self.derivation_parent_asset_id is None:
            raise ValueError("A crop needs its parent asset")
        return self


class EvidenceReference(ContentScope):
    """Exact version-bound evidence, never redirected to the currently active version."""

    evidence_id: Identifier
    element_id: Identifier
    representation_id: Identifier | None = None
    asset_id: Identifier | None = None
    locator: SourceLocator | None = None
    processing_revision: Identifier
    integrity_hash: _Sha256


class ChunkEvidenceLink(ContentScope):
    """Search projection mapping; original excerpts remain separate and bounded."""

    chunk_id: Identifier
    element_id: Identifier
    representation_id: Identifier
    evidence_id: Identifier
    original_excerpt: str | None = Field(default=None, max_length=32768)


class PreparedContent(ContentScope):
    """Validated graph emitted by an approved application adapter, before SQL publication."""

    elements: tuple[DocumentElement, ...] = Field(max_length=16384)
    representations: tuple[ContentRepresentation, ...] = Field(max_length=16384)
    assets: tuple[DocumentAsset, ...] = Field(max_length=256)
    evidence_references: tuple[EvidenceReference, ...] = Field(max_length=16384)
    chunk_links: tuple[ChunkEvidenceLink, ...] = Field(max_length=32768)

    @model_validator(mode="after")
    def _references(self) -> PreparedContent:
        if sum(len(item.text.encode("utf-8")) for item in self.representations if item.text is not None) > 52_428_800:
            raise ValueError("Prepared content text exceeds the publication bound")
        if len(self.model_dump_json().encode("utf-8")) > 67_108_864:
            raise ValueError("Prepared content metadata exceeds the publication bound")
        self._validate_scope()
        elements = {item.element_id: item for item in self.elements}
        assets = {item.asset_id: item for item in self.assets}
        representations = {item.representation_id: item for item in self.representations}
        evidence = {item.evidence_id: item for item in self.evidence_references}
        self._validate_elements(elements)
        self._validate_assets(assets)
        self._validate_representations(elements, assets, evidence)
        self._validate_evidence(elements, assets, representations)
        self._validate_links(representations, evidence)
        return self

    def _validate_scope(self) -> None:
        collections = (
            (self.elements, "element_id"),
            (self.representations, "representation_id"),
            (self.assets, "asset_id"),
            (self.evidence_references, "evidence_id"),
        )
        for records, key in collections:
            if len({getattr(item, key) for item in records}) != len(records):
                raise ValueError("Duplicate content identity")
            for item in records:
                if _scope_tuple(item) != _scope_tuple(self):
                    raise ValueError("Cross-scope content reference")

    def _validate_elements(self, elements: dict[str, DocumentElement]) -> None:
        for item in self.elements:
            if item.parent_element_id is not None and item.parent_element_id not in elements:
                raise ValueError("Missing parent element")
            if any(related not in elements for related in item.related_element_ids):
                raise ValueError("Missing related element")
            visited = {item.element_id}
            parent = item.parent_element_id
            while parent is not None:
                if parent not in elements:
                    raise ValueError("Missing parent element")
                if parent in visited:
                    raise ValueError("Cyclic element ancestry")
                visited.add(parent)
                parent = elements[parent].parent_element_id

    def _validate_assets(self, assets: dict[str, DocumentAsset]) -> None:
        for item in self.assets:
            if item.derivation_parent_asset_id is not None and item.derivation_parent_asset_id not in assets:
                raise ValueError("Missing derivation parent")
            visited = {item.asset_id}
            parent_asset = item.derivation_parent_asset_id
            while parent_asset is not None:
                if parent_asset not in assets:
                    raise ValueError("Missing derivation parent")
                if parent_asset in visited:
                    raise ValueError("Cyclic asset derivation")
                visited.add(parent_asset)
                parent_asset = assets[parent_asset].derivation_parent_asset_id

    def _validate_representations(
        self,
        elements: dict[str, DocumentElement],
        assets: dict[str, DocumentAsset],
        evidence: dict[str, EvidenceReference],
    ) -> None:
        for representation in self.representations:
            if representation.element_id not in elements:
                raise ValueError("Missing representation element")
            if representation.asset_id is not None and representation.asset_id not in assets:
                raise ValueError("Missing representation asset")
            if any(ref not in evidence for field in representation.fields for ref in field.evidence_ids):
                raise ValueError("Missing field evidence")

    def _validate_evidence(
        self,
        elements: dict[str, DocumentElement],
        assets: dict[str, DocumentAsset],
        representations: dict[str, ContentRepresentation],
    ) -> None:
        for ref in self.evidence_references:
            if ref.element_id not in elements:
                raise ValueError("Missing evidence element")
            representation = representations.get(ref.representation_id) if ref.representation_id is not None else None
            if ref.representation_id is not None and (
                representation is None or representation.element_id != ref.element_id
            ):
                raise ValueError("Evidence belongs to a different occurrence")
            effective_asset_id = ref.asset_id or (representation.asset_id if representation is not None else None)
            if effective_asset_id is not None:
                asset = assets.get(effective_asset_id)
                if asset is None or asset.content_sha256 != ref.integrity_hash:
                    raise ValueError("Evidence asset hash mismatch")
                if (
                    representation is not None
                    and representation.asset_id is not None
                    and representation.asset_id != asset.asset_id
                ):
                    raise ValueError("Evidence representation asset mismatch")
            elif (
                representation is not None
                and representation.text is not None
                and sha256(representation.text.encode("utf-8")).hexdigest() != ref.integrity_hash
            ):
                raise ValueError("Evidence text hash mismatch")

    def _validate_links(
        self, representations: dict[str, ContentRepresentation], evidence: dict[str, EvidenceReference]
    ) -> None:
        seen_links = set()
        per_chunk: dict[str, int] = {}
        for link in self.chunk_links:
            per_chunk[link.chunk_id] = per_chunk.get(link.chunk_id, 0) + 1
            if per_chunk[link.chunk_id] > 256:
                raise ValueError("Too many evidence links for one chunk")
            key = (link.chunk_id, link.element_id, link.representation_id, link.evidence_id)
            if key in seen_links or _scope_tuple(link) != _scope_tuple(self):
                raise ValueError("Duplicate or cross-scope chunk link")
            seen_links.add(key)
            representation = representations.get(link.representation_id)
            ref = evidence.get(link.evidence_id)
            if (
                representation is None
                or representation.element_id != link.element_id
                or ref is None
                or ref.element_id != link.element_id
            ):
                raise ValueError("Chunk evidence belongs to a different occurrence")


class ResolvedEvidence(_FrozenModel):
    """Authorized metadata lookup; byte availability is verified separately."""

    evidence: EvidenceReference
    element: DocumentElement
    representation: ContentRepresentation | None = None
    asset: DocumentAsset | None = None

    @model_validator(mode="after")
    def _consistent(self) -> ResolvedEvidence:
        records = (self.element, self.representation, self.asset)
        if any(item is not None and _scope_tuple(item) != _scope_tuple(self.evidence) for item in records):
            raise ValueError("Cross-scope resolved evidence")
        if self.element.element_id != self.evidence.element_id:
            raise ValueError("Resolved evidence belongs to a different occurrence")
        if self.representation is not None:
            if (
                self.representation.element_id != self.element.element_id
                or self.representation.representation_id != self.evidence.representation_id
            ):
                raise ValueError("Resolved representation identity mismatch")
        elif self.evidence.representation_id is not None:
            raise ValueError("Missing resolved representation")
        effective_asset_id = self.evidence.asset_id or (
            self.representation.asset_id if self.representation is not None else None
        )
        if self.asset is not None:
            if self.asset.asset_id != effective_asset_id or self.asset.content_sha256 != self.evidence.integrity_hash:
                raise ValueError("Resolved asset identity mismatch")
        elif effective_asset_id is not None:
            raise ValueError("Missing resolved asset")
        return self


def _scope_tuple(scope: ContentScope) -> tuple[str, str, str]:
    return scope.workspace_id, scope.source_id, scope.version_id
