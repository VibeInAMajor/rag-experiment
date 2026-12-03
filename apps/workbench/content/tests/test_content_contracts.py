"""Typed content retains identity, coordinate lineage and inferred/observed separation."""

from hashlib import sha256

import pytest
from pydantic import ValidationError

from apps.workbench.content.content_models import (
    ChunkEvidenceLink,
    ContentBox,
    ContentRepresentation,
    ContentScope,
    DocumentAsset,
    DocumentElement,
    EvidenceReference,
    PreparedContent,
    RepresentationField,
    ResolvedEvidence,
    SourceLocator,
)
from apps.workbench.parsing.parser_registry import ElementKind


def _scope() -> dict[str, str]:
    return ContentScope(workspace_id="workspace", source_id="source", version_id="version").model_dump()


def _element(element_id: str = "paragraph", **changes: object) -> DocumentElement:
    values = {
        **_scope(),
        "element_id": element_id,
        "kind": ElementKind.PARAGRAPH,
        "sequence": 0,
        "processing_revision": "parse-v1",
        **changes,
    }
    return DocumentElement.model_validate(values)


def _representation(**changes: object) -> ContentRepresentation:
    return ContentRepresentation.model_validate(
        {
            **_scope(),
            "representation_id": "projection",
            "element_id": "paragraph",
            "representation_kind": "retrieval_projection",
            "text": "Observed sentence.",
            "provenance_kind": "deterministic_parse",
            "processor_id": "parser",
            "processor_revision": "v1",
            **changes,
        }
    )


def _asset(**changes: object) -> DocumentAsset:
    return DocumentAsset.model_validate(
        {
            **_scope(),
            "asset_id": "original",
            "content_sha256": sha256(b"original").hexdigest(),
            "media_type": "application/pdf",
            "byte_length": 8,
            "storage_ref": "a" * 32,
            **changes,
        }
    )


def _graph(**changes: object) -> PreparedContent:
    representation = _representation()
    evidence = EvidenceReference.model_validate(
        {
            **_scope(),
            "evidence_id": "evidence",
            "element_id": "paragraph",
            "representation_id": "projection",
            "processing_revision": "v1",
            "integrity_hash": sha256(b"Observed sentence.").hexdigest(),
        }
    )
    link = ChunkEvidenceLink(
        **_scope(), chunk_id="chunk", element_id="paragraph", representation_id="projection", evidence_id="evidence"
    )
    return PreparedContent.model_validate(
        {
            **_scope(),
            "elements": (_element(),),
            "representations": (representation,),
            "assets": (),
            "evidence_references": (evidence,),
            "chunk_links": (link,),
            **changes,
        }
    )


def test_three_representations_share_one_occurrence_without_promoting_inference() -> None:
    """Serialized renditions preserve their common occurrence and distinct trust states."""
    inferred = _representation(
        representation_id="description",
        representation_kind="model_description",
        provenance_kind="model_inferred",
        verification_state="unverified",
        status="unverified",
        text="A possible interpretation.",
    )
    original = _representation(
        representation_id="raw",
        representation_kind="original_source",
        provenance_kind="direct_source",
        text=None,
        asset_id="original",
        encoding="binary",
        content_type="application/pdf",
    )
    graph = _graph(representations=(_representation(), inferred, original), assets=(_asset(),))
    restored = PreparedContent.model_validate_json(graph.model_dump_json())
    assert len(restored.elements) == 1
    assert {item.element_id for item in restored.representations} == {"paragraph"}
    assert restored.representations[1].status == "unverified"
    assert restored.representations[1].provenance_kind == "model_inferred"
    assert restored.elements[0].kind == ElementKind.PARAGRAPH
    with pytest.raises(ValidationError, match="frozen"):
        restored.elements[0].sequence = 2


@pytest.mark.parametrize(
    "changes",
    [
        {"provenance_kind": "model_inferred"},
        {"representation_kind": "model_description", "provenance_kind": "direct_source"},
        {"text": "inline", "asset_id": "original"},
        {"text": None},
        {"content_type": "text/html"},
        {"content_type": "image/svg+xml"},
        {"content_type": "text/plain\r\nX-Injected: true"},
        {"text": "x" * 1_048_577},
        {"source_span": SourceLocator(unit="codepoint", coordinate_space="derived_projection", start=0, end=4)},
        {"projection_span": SourceLocator(unit="codepoint", coordinate_space="original", start=0, end=4)},
    ],
)
def test_invalid_payload_and_trust_states_are_refused(changes: dict[str, object]) -> None:
    """Ambiguous payloads, executable MIME and promoted inference are inadmissible."""
    with pytest.raises(ValidationError):
        _representation(**changes)


def test_original_and_projection_offsets_are_distinct_and_unknowns_remain_null() -> None:
    """Search projection omits unknown fields while retaining original coordinates."""
    representation = _representation(
        source_span=SourceLocator(unit="byte", coordinate_space="original", start=10, end=30),
        projection_span=SourceLocator(unit="codepoint", coordinate_space="derived_projection", start=0, end=18),
        schema_id="table",
        schema_revision="v1",
        fields=(
            RepresentationField(
                name="label",
                field_type="string",
                value="Capacity",
                provenance_kind="deterministic_parse",
                verification_state="observed",
            ),
            RepresentationField(
                name="amount",
                field_type="number",
                value=None,
                provenance_kind="deterministic_parse",
                verification_state="unverified",
            ),
        ),
    )
    assert representation.project_fields() == "label: Capacity"
    assert representation.fields[1].value is None
    assert representation.source_span is not None and representation.source_span.start == 10
    assert representation.projection_span is not None and representation.projection_span.start == 0
    assert _element().bbox is None


@pytest.mark.parametrize(("field_type", "value"), [("integer", True), ("number", "12"), ("string", 3)])
def test_declared_field_type_is_enforced(field_type: str, value: object) -> None:
    """Numeric text and boolean integers do not silently change extraction types."""
    with pytest.raises(ValidationError):
        RepresentationField.model_validate(
            {
                "name": "value",
                "field_type": field_type,
                "value": value,
                "provenance_kind": "direct_source",
                "verification_state": "observed",
            }
        )


def test_inferred_field_cannot_be_wrapped_as_direct_source() -> None:
    """An outer direct-source label cannot launder an inferred field."""
    field = RepresentationField(
        name="claim",
        field_type="string",
        value="possible",
        provenance_kind="model_inferred",
        verification_state="unverified",
    )
    with pytest.raises(ValidationError, match="promoted"):
        _representation(provenance_kind="direct_source", schema_id="claim", schema_revision="v1", fields=(field,))


@pytest.mark.parametrize(
    "changes",
    [
        {"elements": (_element(workspace_id="foreign"),)},
        {"elements": (_element(), _element())},
        {"elements": (_element(parent_element_id="missing"),)},
        {"elements": (_element(parent_element_id="parent"), _element("parent", parent_element_id="paragraph"))},
        {"elements": (_element(related_element_ids=("missing",)),)},
        {"representations": (_representation(element_id="missing"),)},
        {
            "assets": (
                _asset(derivation_parent_asset_id="other"),
                _asset(asset_id="other", derivation_parent_asset_id="original"),
            )
        },
    ],
)
def test_invalid_graphs_fail_before_publication(changes: dict[str, object]) -> None:
    """Scope, occurrence identity and acyclic parent ownership are publication gates."""
    with pytest.raises(ValidationError):
        _graph(**changes)


def test_many_chunks_can_map_to_one_element_and_evidence() -> None:
    """Several search chunks may share one occurrence without duplicate links."""
    graph = _graph()
    original = graph.chunk_links[0]
    links = (original, original.model_copy(update={"chunk_id": "second"}))
    assert len(_graph(chunk_links=links).chunk_links) == 2
    with pytest.raises(ValidationError, match="Duplicate"):
        _graph(chunk_links=(original, original))


def test_corrupt_evidence_hash_and_foreign_resolution_are_refused() -> None:
    """Integrity and scope are checked independently of syntactically valid IDs."""
    graph = _graph()
    evidence = graph.evidence_references[0]
    with pytest.raises(ValidationError, match="hash mismatch"):
        _graph(evidence_references=(evidence.model_copy(update={"integrity_hash": "0" * 64}),))
    with pytest.raises(ValidationError, match="Cross-scope"):
        ResolvedEvidence(
            evidence=evidence, element=_element(workspace_id="foreign"), representation=graph.representations[0]
        )


def test_geometry_requires_frame_page_dimensions_and_ordered_bounds() -> None:
    """Out-of-page geometry and reversed source spans cannot appear as facts."""
    with pytest.raises(ValidationError):
        ContentBox(
            page=1,
            coordinate_frame="top-left-pixels",
            page_width=100.0,
            page_height=100.0,
            left=10.0,
            top=10.0,
            right=110.0,
            bottom=20.0,
        )
    with pytest.raises(ValidationError):
        SourceLocator(unit="byte", coordinate_space="original", start=10, end=9)


def test_structure_only_and_metadata_only_graphs_do_not_invent_chunks() -> None:
    """Valid empty projections remain distinct from searchable content."""
    structure = _graph(representations=(), evidence_references=(), chunk_links=())
    metadata = _graph(elements=(), representations=(), evidence_references=(), chunk_links=())
    assert structure.elements and not structure.chunk_links
    assert not metadata.elements and not metadata.chunk_links


def test_total_projection_text_has_a_publication_bound() -> None:
    """Individually valid renditions cannot grow one publication without bound."""
    text = "x" * 1_048_576
    representations = tuple(_representation(representation_id=f"projection_{index}", text=text) for index in range(51))
    with pytest.raises(ValidationError, match="publication bound"):
        _graph(representations=representations)


def test_inferred_original_source_and_verified_fields_are_rejected() -> None:
    """Explicitly unverified inference still cannot become an original-byte representation."""
    with pytest.raises(ValidationError, match="original evidence"):
        _representation(
            representation_kind="original_source",
            provenance_kind="model_inferred",
            status="unverified",
            verification_state="unverified",
        )
    with pytest.raises(ValidationError, match="remain unverified"):
        RepresentationField(
            name="claim",
            field_type="string",
            value="inferred",
            provenance_kind="model_inferred",
            verification_state="reviewed",
        )


def test_implicit_asset_reference_preserves_integrity_and_resolved_identity() -> None:
    """Omitting a redundant asset ID cannot bypass the asset-backed representation hash."""
    asset = _asset()
    raw = _representation(
        representation_id="raw",
        representation_kind="original_source",
        text=None,
        asset_id=asset.asset_id,
        provenance_kind="direct_source",
        encoding="binary",
    )
    ref = EvidenceReference.model_validate(
        {
            **_scope(),
            "evidence_id": "raw-evidence",
            "element_id": "paragraph",
            "representation_id": "raw",
            "processing_revision": "v1",
            "integrity_hash": asset.content_sha256,
        }
    )
    graph = _graph(representations=(raw,), assets=(asset,), evidence_references=(ref,), chunk_links=())
    assert graph.evidence_references[0].asset_id is None
    assert ResolvedEvidence(evidence=ref, element=_element(), representation=raw, asset=asset).asset == asset
    with pytest.raises(ValidationError, match="hash mismatch"):
        _graph(
            representations=(raw,),
            assets=(asset,),
            chunk_links=(),
            evidence_references=(ref.model_copy(update={"integrity_hash": "0" * 64}),),
        )
    with pytest.raises(ValidationError, match="Missing resolved asset"):
        ResolvedEvidence(evidence=ref, element=_element(), representation=raw)
