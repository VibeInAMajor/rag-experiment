"""Bounded indexed-only adjacency, source authority and native-origin separation."""

from collections.abc import Sequence
from dataclasses import replace
from hashlib import sha256

import pytest

from apps.workbench.retrieval.context_selection import ContextCandidate
from apps.workbench.retrieval.neighbors import NeighborCatalogue, NeighborExpansion, expand_source_neighbors


def _candidate(identifier: str, start: int, *, source: str = "source") -> ContextCandidate:
    return ContextCandidate(
        chunk_id=identifier,
        workspace_id="workspace",
        index_generation=3,
        source_id=source,
        source_version_id="version",
        original_source_id=source,
        original_sha256="a" * 64,
        char_start=start,
        char_end=start + len(identifier),
        content_sha256=sha256(identifier.encode()).hexdigest(),
        content=identifier,
    )


def _expand(
    anchors: Sequence[ContextCandidate],
    items: Sequence[ContextCandidate],
    *,
    max_neighbors: int = 25,
    max_gap_characters: int = 32768,
) -> NeighborExpansion:
    return expand_source_neighbors(
        anchors,
        NeighborCatalogue("workspace", 3, "b" * 64, tuple(items)),
        workspace_id="workspace",
        index_generation=3,
        profile_fingerprint="b" * 64,
        max_neighbors=max_neighbors,
        max_gap_characters=max_gap_characters,
    )


def test_middle_neighbors_are_whole_same_source_occurrences_with_explicit_parent_origin() -> None:
    """A bounded navigation edge never pretends to be another native dense score."""
    previous, anchor, following, foreign = (
        _candidate("previous", 0),
        _candidate("anchor", 20),
        _candidate("following", 40),
        _candidate("foreign", 30, source="other"),
    )
    pack = _expand([anchor], [foreign, following, previous, anchor])
    assert pack.candidates == (anchor, previous, following)
    assert [origin.origin for origin in pack.origins] == ["native_dense", "source_neighbor", "source_neighbor"]
    assert all(origin.parent_chunk_id == "anchor" and origin.parent_rank == 1 for origin in pack.origins)
    assert [decision.reason for decision in pack.decisions] == ["selected", "selected"]


def test_caps_missing_neighbors_overlap_and_gap_limits_remain_explicit() -> None:
    """Adjacency preserves overlapping original occurrences and reports every bounded omission."""
    left, middle, far = _candidate("left", 0), _candidate("middle", 2), _candidate("far", 100)
    limited = _expand([middle], [left, middle, far], max_neighbors=1)
    assert limited.candidates == (middle, left)
    assert [decision.reason for decision in limited.decisions] == ["selected", "neighbor_limit"]
    gap = _expand([left], [left, far], max_gap_characters=0)
    assert [decision.reason for decision in gap.decisions] == ["missing_neighbor", "gap_exceeded"]


@pytest.mark.parametrize(
    "neighbor",
    [
        replace(_candidate("neighbor", 20), workspace_id="other"),
        replace(_candidate("neighbor", 20), index_generation=4),
        replace(_candidate("neighbor", 20), source_version_id="stale"),
        replace(_candidate("neighbor", 20), original_sha256="c" * 64),
    ],
)
def test_foreign_or_stale_catalogue_material_cannot_expand_an_anchor(neighbor: ContextCandidate) -> None:
    """Workspace, generation, source-version and original-hash identity remain mandatory."""
    anchor = _candidate("anchor", 0)
    with pytest.raises(ValueError):
        _expand([anchor], [anchor, neighbor])


def test_missing_changed_anchor_and_conflicting_profile_are_rejected_without_private_text() -> None:
    """The catalogue must authenticate the actual anchor and declared retrieval profile."""
    anchor = _candidate("private-anchor", 0)
    with pytest.raises(ValueError, match="NEIGHBOR_ANCHOR_MATERIAL_CHANGED"):
        _expand([anchor], [])
    catalogue = NeighborCatalogue("workspace", 3, "c" * 64, (anchor,))
    with pytest.raises(ValueError, match="NEIGHBOR_CATALOGUE_IDENTITY_MISMATCH"):
        expand_source_neighbors(
            [anchor], catalogue, workspace_id="workspace", index_generation=3, profile_fingerprint="b" * 64
        )


def test_shared_neighbor_is_not_duplicated_and_original_anchor_order_is_retained() -> None:
    """Different anchor paths cannot manufacture duplicate source occurrences."""
    first, shared, last = _candidate("first", 0), _candidate("shared", 20), _candidate("last", 40)
    pack = _expand([last, first], [first, shared, last])
    assert pack.candidates == (last, first, shared)
    assert sum(decision.reason == "already_present" for decision in pack.decisions) == 1
    assert _expand([], [first]).candidates == ()


def test_invalid_limits_and_duplicate_catalogue_members_fail_closed() -> None:
    """Candidate and catalogue bounds are enforced before any source navigation."""
    anchor = _candidate("anchor", 0)
    with pytest.raises(ValueError, match="INVALID_NEIGHBOR_LIMIT"):
        _expand([anchor], [anchor], max_neighbors=50)
    with pytest.raises(ValueError, match="NEIGHBOR_CATALOGUE_SOURCE_CONFLICT"):
        _expand([anchor], [anchor, anchor])


def test_block_local_pdf_coordinates_never_masquerade_as_source_neighbors() -> None:
    """New native PDF provenance cannot alias globally ordered original-text positions."""
    anchor = replace(
        _candidate("anchor", 0), source_span_basis="extracted_pdf_projection", native_locator_sha256="a" * 64
    )
    other = replace(
        _candidate("other-block", 20), source_span_basis="extracted_pdf_projection", native_locator_sha256="b" * 64
    )
    pack = _expand([anchor], [anchor, other])
    assert pack.candidates == (anchor,)
    assert [decision.reason for decision in pack.decisions] == ["unsupported_coordinate_plane"] * 2
