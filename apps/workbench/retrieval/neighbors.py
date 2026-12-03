"""Bounded whole-occurrence navigation within an explicitly frozen indexed source catalogue."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from apps.workbench.retrieval.context_selection import ContextCandidate, _validate_candidates

_HASH = re.compile(r"[a-f0-9]{64}")
_MAX_CATALOGUE_ITEMS = 10_000
_MAX_CATALOGUE_BYTES = 50 * 1024 * 1024
_DIRECTIONS: tuple[tuple[Literal["previous", "next"], int], ...] = (("previous", -1), ("next", 1))


@dataclass(frozen=True)
class NeighborCatalogue:
    """Caller-authorized indexed occurrences and their frozen retrieval identity, not a source resolver."""

    workspace_id: str
    index_generation: int
    profile_fingerprint: str
    candidates: tuple[ContextCandidate, ...]


@dataclass(frozen=True)
class NeighborOrigin:
    """The exact indexed anchor admitting a whole neighboring occurrence; no inferred native score."""

    chunk_id: str
    origin: Literal["native_dense", "source_neighbor"]
    parent_chunk_id: str
    parent_rank: int
    direction: Literal["anchor", "previous", "next"]


@dataclass(frozen=True)
class NeighborDecision:
    """One bounded source-navigation attempt, including explicit missing and limited neighbors."""

    parent_chunk_id: str
    parent_rank: int
    direction: Literal["previous", "next"]
    chunk_id: str | None
    reason: Literal[
        "selected",
        "already_present",
        "missing_neighbor",
        "neighbor_limit",
        "gap_exceeded",
        "unsupported_coordinate_plane",
    ]


@dataclass(frozen=True)
class NeighborExpansion:
    """Original anchors first and bounded additional indexed occurrences with complete origin decisions."""

    candidates: tuple[ContextCandidate, ...]
    origins: tuple[NeighborOrigin, ...]
    decisions: tuple[NeighborDecision, ...]
    profile_fingerprint: str
    policy_revision: Literal["source-adjacent/v1"] = "source-adjacent/v1"


def _catalogue_members(
    catalogue: NeighborCatalogue, *, workspace_id: str, index_generation: int
) -> dict[str, ContextCandidate]:
    if len(catalogue.candidates) > _MAX_CATALOGUE_ITEMS:
        raise ValueError("NEIGHBOR_CATALOGUE_LIMIT")
    members: dict[str, ContextCandidate] = {}
    versions: dict[str, tuple[str, str, str]] = {}
    total_bytes = 0
    for item in catalogue.candidates:
        _validate_candidates((item,), workspace_id=workspace_id, index_generation=index_generation)
        identity = item.source_version_id, item.original_source_id, item.original_sha256
        if item.chunk_id in members or versions.setdefault(item.source_id, identity) != identity:
            raise ValueError("NEIGHBOR_CATALOGUE_SOURCE_CONFLICT")
        total_bytes += len(item.content.encode())
        if total_bytes > _MAX_CATALOGUE_BYTES:
            raise ValueError("NEIGHBOR_CATALOGUE_LIMIT")
        members[item.chunk_id] = item
    return members


def expand_source_neighbors(
    anchors: Sequence[ContextCandidate],
    catalogue: NeighborCatalogue,
    *,
    workspace_id: str,
    index_generation: int,
    profile_fingerprint: str,
    max_neighbors: int = 25,
    max_gap_characters: int = 32768,
) -> NeighborExpansion:
    """
    Append bounded immediate indexed neighbors without changing original anchor order or evidence bytes.

    :param anchors: At most fifty original ranked occurrences; anchors plus neighbor allowance must fit fifty.
    :param catalogue: Caller-authorized complete indexed catalogue, at most 10,000 occurrences and 50 MiB.
    :param workspace_id: Required workspace identity for the catalogue and every occurrence.
    :param index_generation: Required immutable index generation for all supplied occurrences.
    :param profile_fingerprint: Required SHA256 retrieval-profile identity, matching the frozen catalogue.
    :param max_neighbors: Maximum additional unique occurrences, default 25, with total candidate cap 50.
    :param max_gap_characters: Maximum original-character gap to a neighboring indexed occurrence, default 32,768.
    :returns: Anchors-first pool and decisions; native PDF block-local anchors explicitly remain unexpanded.
    :raises ValueError: If limits, indexed material, scope, generation, profile or source versions conflict.
    """
    if (
        type(max_neighbors) is not int
        or not 0 <= max_neighbors <= 50
        or len(anchors) + max_neighbors > 50
        or type(max_gap_characters) is not int
        or not 0 <= max_gap_characters <= 32768
    ):
        raise ValueError("INVALID_NEIGHBOR_LIMIT")
    if (
        not isinstance(profile_fingerprint, str)
        or _HASH.fullmatch(profile_fingerprint) is None
        or type(catalogue.index_generation) is not int
        or (catalogue.workspace_id, catalogue.index_generation, catalogue.profile_fingerprint)
        != (workspace_id, index_generation, profile_fingerprint)
    ):
        raise ValueError("NEIGHBOR_CATALOGUE_IDENTITY_MISMATCH")
    _validate_candidates(anchors, workspace_id=workspace_id, index_generation=index_generation)
    members = _catalogue_members(catalogue, workspace_id=workspace_id, index_generation=index_generation)
    if any(members.get(item.chunk_id) != item for item in anchors):
        raise ValueError("NEIGHBOR_ANCHOR_MATERIAL_CHANGED")
    sources: dict[str, list[ContextCandidate]] = {}
    for item in catalogue.candidates:
        if item.source_span_basis in {None, "original_text"}:
            sources.setdefault(item.source_id, []).append(item)
    positions: dict[str, int] = {}
    for occurrences in sources.values():
        occurrences.sort(key=lambda item: (item.char_start, item.char_end, item.chunk_id))
        positions.update({item.chunk_id: position for position, item in enumerate(occurrences)})
    selected = list(anchors)
    selected_ids = {item.chunk_id for item in anchors}
    origins = [
        NeighborOrigin(item.chunk_id, "native_dense", item.chunk_id, rank, "anchor")
        for rank, item in enumerate(anchors, start=1)
    ]
    decisions: list[NeighborDecision] = []
    for rank, anchor in enumerate(anchors, start=1):
        if anchor.source_span_basis == "extracted_pdf_projection":
            decisions.extend(
                NeighborDecision(anchor.chunk_id, rank, direction, None, "unsupported_coordinate_plane")
                for direction, _offset in _DIRECTIONS
            )
            continue
        occurrences = sources[anchor.source_id]
        for direction, offset in _DIRECTIONS:
            position = positions[anchor.chunk_id] + offset
            neighbor = occurrences[position] if 0 <= position < len(occurrences) else None
            reason: Literal["selected", "already_present", "missing_neighbor", "neighbor_limit", "gap_exceeded"]
            if neighbor is None:
                reason = "missing_neighbor"
            elif neighbor.chunk_id in selected_ids:
                reason = "already_present"
            elif len(selected) - len(anchors) >= max_neighbors:
                reason = "neighbor_limit"
            elif (
                max(0, neighbor.char_start - anchor.char_end, anchor.char_start - neighbor.char_end)
                > max_gap_characters
            ):
                reason = "gap_exceeded"
            else:
                selected.append(neighbor)
                selected_ids.add(neighbor.chunk_id)
                origins.append(NeighborOrigin(neighbor.chunk_id, "source_neighbor", anchor.chunk_id, rank, direction))
                reason = "selected"
            decisions.append(
                NeighborDecision(anchor.chunk_id, rank, direction, neighbor.chunk_id if neighbor else None, reason)
            )
    return NeighborExpansion(tuple(selected), tuple(origins), tuple(decisions), profile_fingerprint)
