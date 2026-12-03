"""Pure source observations and bounded occurrence deltas; SQL remains the reuse authority."""

import re
from collections import defaultdict, deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from apps.workbench.embedding.embedding_jobs import EmbeddingCacheKey, EmbeddingCandidate

_SHA256 = re.compile(r"[a-f0-9]{64}")
_MAX_OCCURRENCES = 10000


@dataclass(frozen=True)
class SourceObservation:
    """One explicitly observed source; names and timestamps never establish identity."""

    workspace_id: str
    source_id: str
    namespace: str
    version_id: str
    content_sha256: str
    processing_fingerprint: str
    profile_fingerprint: str
    name: str
    authorization_revision: str | None = None

    def __post_init__(self) -> None:
        if not all((self.workspace_id, self.source_id, self.namespace, self.version_id, self.name)) or any(
            _SHA256.fullmatch(value) is None
            for value in (self.content_sha256, self.processing_fingerprint, self.profile_fingerprint)
        ):
            raise ValueError("Invalid observed source identity")


def plan_source_change(
    previous: SourceObservation | None, current: SourceObservation | None, *, authorized_absence: bool = False
) -> Literal["NEW", "UNCHANGED", "CHANGED", "DELETED", "RENAME", "METADATA_ACL", "PROFILE_CHANGE"]:
    """Classify explicit observations; deletion requires an authorized source-list observation."""
    if type(authorized_absence) is not bool:
        raise ValueError("Absence authorization must be explicit")
    if current is None:
        if previous is None or not authorized_absence:
            raise ValueError("Deletion requires an explicitly authorized absence")
        return "DELETED"
    if previous is None:
        return "NEW"
    if (previous.workspace_id, previous.source_id, previous.namespace) != (
        current.workspace_id,
        current.source_id,
        current.namespace,
    ):
        raise ValueError("Source observations belong to different scopes")
    if (previous.profile_fingerprint, previous.processing_fingerprint) != (
        current.profile_fingerprint,
        current.processing_fingerprint,
    ):
        return "PROFILE_CHANGE"
    if previous.content_sha256 != current.content_sha256:
        return "CHANGED"
    if previous.authorization_revision != current.authorization_revision:
        return "METADATA_ACL"
    return "RENAME" if previous.name != current.name else "UNCHANGED"


@dataclass(frozen=True)
class ChunkDeltaMatch:
    """IDs only: the new occurrence always owns its offsets, ACL and evidence references."""

    current_chunk_id: str
    previous_chunk_id: str | None
    classification: Literal["unchanged", "modified", "added"]
    vector_action: Literal["reuse", "infer"]
    reason: Literal["verified_cache", "missing_vector", "new_input", "incompatible_profile"]


@dataclass(frozen=True)
class DeltaPlan:
    """Logical occurrence changes and distinct missing vector inputs, without inferred GPU savings."""

    workspace_id: str
    source_id: str
    old_source_version: str | None
    new_source_version: str | None
    matches: tuple[ChunkDeltaMatch, ...]
    removed: tuple[str, ...]
    inference_inputs: tuple[EmbeddingCacheKey, ...]
    skipped_reason: Literal["INCOMPATIBLE_PROFILE", "NO_OBSERVED_PREDECESSOR"] | None = None

    @property
    def unchanged(self) -> tuple[ChunkDeltaMatch, ...]:
        """Exact-input occurrence matches, including those whose vectors are missing."""
        return tuple(item for item in self.matches if item.classification == "unchanged")

    @property
    def modified(self) -> tuple[ChunkDeltaMatch, ...]:
        """Changed inputs associated through body identity or structural position."""
        return tuple(item for item in self.matches if item.classification == "modified")

    @property
    def added(self) -> tuple[ChunkDeltaMatch, ...]:
        """New occurrences without a retained predecessor match."""
        return tuple(item for item in self.matches if item.classification == "added")

    @property
    def reused_vectors(self) -> int:
        """Occurrence references supported by actual compatible cached vector rows."""
        return sum(item.vector_action == "reuse" for item in self.matches)

    @property
    def new_vectors(self) -> int:
        """Distinct inputs requiring inference; repeated occurrences can share one value."""
        return len(self.inference_inputs)

    def counts(self) -> dict[str, int]:
        """Project bounded operational counts without text, vectors or storage keys."""
        return {
            "unchanged": len(self.unchanged),
            "modified": len(self.modified),
            "added": len(self.added),
            "removed": len(self.removed),
            "reused_vectors": self.reused_vectors,
            "new_vectors": self.new_vectors,
        }


def _scope(items: Sequence[EmbeddingCandidate]) -> tuple[str, str, str] | None:
    if len(items) > _MAX_OCCURRENCES or len({item.chunk_id for item in items}) != len(items):
        raise ValueError("Occurrence count or identity is invalid")
    if not items:
        return None
    owner = (items[0].workspace_id, items[0].source_id, items[0].version_id)
    if any((item.workspace_id, item.source_id, item.version_id) != owner for item in items):
        raise ValueError("Occurrence scope is inconsistent")
    return owner


def _order(item: EmbeddingCandidate) -> tuple[int, str]:
    ordinal = item.metadata.get("ordinal", 0)
    if type(ordinal) is not int or not 0 <= ordinal < _MAX_OCCURRENCES:
        raise ValueError("Occurrence ordering is invalid")
    return ordinal, item.chunk_id


def _anchor(item: EmbeddingCandidate) -> tuple[str, ...]:
    symbol = item.metadata.get("qualified_symbol")
    if isinstance(symbol, str) and symbol:
        return ("symbol", symbol)
    symbols = item.metadata.get("symbols")
    if isinstance(symbols, list) and symbols:
        names = tuple(value.get("qualified_symbol") for value in symbols if isinstance(value, dict))
        if len(names) == len(symbols) and all(isinstance(name, str) and name for name in names):
            return ("symbols", *(str(name) for name in names))
    headings = item.metadata.get("heading_path")
    if isinstance(headings, list) and headings and all(isinstance(value, str) for value in headings):
        return ("heading", *headings)
    return ("ordinal", str(_order(item)[0]))


def _key(value: EmbeddingCacheKey) -> EmbeddingCacheKey:
    if (
        not isinstance(value, tuple)
        or len(value) != 2
        or any(not isinstance(part, str) or _SHA256.fullmatch(part) is None for part in value)
    ):
        raise ValueError("Reuse requires exact processing and model-input digests")
    return value


def _input_keys(
    items: Sequence[EmbeddingCandidate], input_key: Callable[[EmbeddingCandidate], EmbeddingCacheKey]
) -> dict[tuple[str, str], EmbeddingCacheKey]:
    keys: dict[tuple[str, str], EmbeddingCacheKey] = {}
    for item in items:
        identity = (item.version_id, item.chunk_id)
        key = _key(input_key(item))
        if identity in keys and keys[identity] != key:
            raise ValueError("An immutable occurrence changed its model input")
        keys[identity] = key
    return keys


def plan_chunk_reuse(
    previous: Sequence[EmbeddingCandidate],
    current: Sequence[EmbeddingCandidate],
    *,
    input_key: Callable[[EmbeddingCandidate], EmbeddingCacheKey],
    verified_cache_keys: frozenset[EmbeddingCacheKey],
    compatible: bool = True,
) -> DeltaPlan:
    """
    Match bounded occurrences using the existing embedder's exact-input callback.

    The caller must obtain verified_cache_keys from the tenant/profile-scoped SQL
    lookup for this plan. A logical unchanged match alone never authorizes reuse.
    Empty current input describes a caller-authorized removal plan, not a delete command.
    """
    old_scope, new_scope = _scope(previous), _scope(current)
    if type(compatible) is not bool:
        raise ValueError("Compatibility must be explicit")
    if old_scope is None and new_scope is None:
        raise ValueError("A source identity is required")
    if old_scope is not None and new_scope is not None and old_scope[:2] != new_scope[:2]:
        raise ValueError("Cross-source or cross-workspace reuse is forbidden")
    owner = new_scope or old_scope
    if owner is None:
        raise ValueError("A source identity is required")
    verified = frozenset(_key(value) for value in verified_cache_keys) if compatible else frozenset()
    old = sorted(previous, key=_order)
    new = sorted(current, key=_order)
    # A prior affix may be retained only as a hash. Incompatible fallback needs no old input reconstruction.
    keys = _input_keys((*old, *new) if compatible else new, input_key)
    exact: dict[EmbeddingCacheKey, deque[int]] = defaultdict(deque)
    anchors: dict[tuple[str, ...], deque[int]] = defaultdict(deque)
    bodies: dict[str, deque[int]] = defaultdict(deque)
    for old_position, item in enumerate(old):
        if compatible:
            exact[keys[item.version_id, item.chunk_id]].append(old_position)
        anchors[_anchor(item)].append(old_position)
        bodies[item.content_hash].append(old_position)
    used: set[int] = set()

    def take(queue: deque[int]) -> int | None:
        while queue and queue[0] in used:
            queue.popleft()
        if not queue:
            return None
        index = queue.popleft()
        used.add(index)
        return index

    matched: dict[str, tuple[int, Literal["unchanged", "modified"]]] = {}
    # Reserve all exact occurrences before associating changed structural positions.
    if compatible:
        for item in new:
            index = take(exact[keys[item.version_id, item.chunk_id]])
            if index is not None:
                matched[item.chunk_id] = (index, "unchanged")
    for item in new:
        if item.chunk_id in matched:
            continue
        index = take(bodies[item.content_hash])
        if index is None:
            index = take(anchors[_anchor(item)])
        if index is not None:
            matched[item.chunk_id] = (index, "modified")
    missing: dict[EmbeddingCacheKey, None] = {}
    matches = []
    for item in new:
        key = keys[item.version_id, item.chunk_id]
        match = matched.get(item.chunk_id)
        reusable = key in verified
        if not reusable:
            missing[key] = None
        matches.append(
            ChunkDeltaMatch(
                current_chunk_id=item.chunk_id,
                previous_chunk_id=old[match[0]].chunk_id if match else None,
                classification=match[1] if match else "added",
                vector_action="reuse" if reusable else "infer",
                reason="incompatible_profile"
                if not compatible
                else "verified_cache"
                if reusable
                else "missing_vector"
                if match and match[1] == "unchanged"
                else "new_input",
            )
        )
    return DeltaPlan(
        workspace_id=owner[0],
        source_id=owner[1],
        old_source_version=old_scope[2] if old_scope else None,
        new_source_version=new_scope[2] if new_scope else None,
        matches=tuple(matches),
        removed=tuple(item.chunk_id for index, item in enumerate(old) if index not in used),
        inference_inputs=tuple(missing),
        skipped_reason="INCOMPATIBLE_PROFILE" if not compatible else "NO_OBSERVED_PREDECESSOR" if not old else None,
    )
