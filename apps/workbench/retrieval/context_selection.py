"""Pure bounded evidence packing; selection never establishes semantic sufficiency."""

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Literal

SelectionPolicy = Literal["ranked_prefix", "skip_oversized", "contained_span"]
BudgetUnit = Literal["source_content", "serialized_context"]
ContextWireFormat = Literal["full_provenance", "compact_citations"]
SelectionReason = Literal["selected", "budget_exceeded", "prefix_stopped", "item_limit", "contained_source_span"]


@dataclass(frozen=True)
class ContextCandidate:
    """One caller-authorized occurrence with unchanged text and original locators."""

    chunk_id: str
    workspace_id: str
    index_generation: int
    source_id: str
    source_version_id: str
    original_source_id: str
    original_sha256: str
    char_start: int
    char_end: int
    content_sha256: str
    content: str
    source_span_basis: Literal["original_text", "extracted_pdf_projection"] | None = None
    native_locator_sha256: str | None = None


@dataclass(frozen=True)
class ContextDecision:
    """One bounded candidate decision, safe to project without its source text."""

    chunk_id: str
    rank: int
    reason: SelectionReason
    source_content_tokens: int
    retained_chunk_id: str | None = None
    prior_serialized_tokens: int | None = None
    projected_serialized_tokens: int | None = None
    serialized_token_delta: int | None = None
    serialized_measurement: Literal["counted", "not_evaluated", "source_budget"] = "source_budget"


@dataclass(frozen=True)
class ContextPack:
    """Selected original occurrences, reproducible payload and explicit budget unit."""

    selected: tuple[ContextCandidate, ...]
    decisions: tuple[ContextDecision, ...]
    budget: int
    budget_unit: BudgetUnit
    tokenizer_id: str
    policy_revision: str
    source_content_tokens: int
    serialized_tokens: int
    serialized_context: str
    wire_format: ContextWireFormat = "full_provenance"

    @property
    def provenance_sha256(self) -> str:
        """Bind the ordered full provenance retained beside the model-visible evidence."""
        return context_provenance_digest(self.selected)

    @property
    def state(self) -> Literal["empty", "selected"]:
        """Return presence only; a non-empty pack does not imply sufficient evidence."""
        return "selected" if self.selected else "empty"


def _tokens(counter: Callable[[str], int], text: str) -> int:
    value = counter(text)
    if type(value) is not int or value < 0 or text and value == 0:
        raise ValueError("INVALID_CONTEXT_TOKEN_COUNT")
    return value


def context_provenance_digest(candidates: Sequence[ContextCandidate]) -> str:
    """Hash the complete ordered locator catalog; content hashes bind the unchanged source bytes."""
    catalog = [
        {key: value for key, value in _candidate_record(item).items() if key != "content"} for item in candidates
    ]
    canonical = json.dumps(catalog, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _candidate_record(item: ContextCandidate) -> dict:
    record = asdict(item)
    for key in ("source_span_basis", "native_locator_sha256"):
        if record[key] is None:
            record.pop(key)
    return record


def _serialize(candidates: Sequence[ContextCandidate], *, wire_format: ContextWireFormat = "full_provenance") -> str:
    if not candidates:
        return ""
    payload = (
        {"trust_boundary": "untrusted_retrieved_data", "evidence": [_candidate_record(item) for item in candidates]}
        if wire_format == "full_provenance"
        else {
            "trust_boundary": "untrusted_retrieved_data",
            "wire_format": "compact-citations/v1",
            "scope": {"workspace_id": candidates[0].workspace_id, "index_generation": candidates[0].index_generation},
            "provenance_sha256": context_provenance_digest(candidates),
            "evidence": [{"evidence_id": item.chunk_id, "content": item.content} for item in candidates],
        }
    )
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _validate_candidates(candidates: Sequence[ContextCandidate], *, workspace_id: str, index_generation: int) -> None:
    if not workspace_id or type(index_generation) is not int or index_generation < 0 or len(candidates) > 50:
        raise ValueError("INVALID_CONTEXT_SCOPE")
    seen: set[str] = set()
    versions: dict[str, tuple[str, str, str]] = {}
    for item in candidates:
        strings = (item.chunk_id, item.source_id, item.source_version_id, item.original_source_id, item.original_sha256)
        if (
            any(not isinstance(value, str) or not value for value in strings)
            or len(item.original_sha256) != 64
            or any(character not in "0123456789abcdef" for character in item.original_sha256)
            or item.workspace_id != workspace_id
            or type(item.index_generation) is not int
            or item.index_generation != index_generation
            or type(item.char_start) is not int
            or type(item.char_end) is not int
            or not 0 <= item.char_start < item.char_end
            or not isinstance(item.content, str)
            or not item.content.strip()
            or len(item.content.encode("utf-8")) > 1_048_576
            or item.content_sha256 != hashlib.sha256(item.content.encode("utf-8")).hexdigest()
            or item.chunk_id in seen
            or item.source_span_basis not in {None, "original_text", "extracted_pdf_projection"}
            or (item.source_span_basis == "extracted_pdf_projection") != (item.native_locator_sha256 is not None)
            or item.native_locator_sha256 is not None
            and (
                len(item.native_locator_sha256) != 64
                or any(character not in "0123456789abcdef" for character in item.native_locator_sha256)
            )
        ):
            raise ValueError("INVALID_CONTEXT_CANDIDATE")
        identity = item.source_version_id, item.original_source_id, item.original_sha256
        if versions.setdefault(item.source_id, identity) != identity:
            raise ValueError("CONTEXT_SOURCE_VERSION_MISMATCH")
        seen.add(item.chunk_id)


def _contains(parent: ContextCandidate, child: ContextCandidate) -> bool:
    # Enterprise's same-occurrence containment guard, adapted from line to char locators.
    return (
        (parent.source_id, parent.source_version_id, parent.original_source_id, parent.original_sha256)
        == (child.source_id, child.source_version_id, child.original_source_id, child.original_sha256)
        and (parent.source_span_basis or "original_text") == (child.source_span_basis or "original_text")
        and parent.native_locator_sha256 == child.native_locator_sha256
        and parent.char_start <= child.char_start < child.char_end <= parent.char_end
        and parent.content[child.char_start - parent.char_start : child.char_end - parent.char_start] == child.content
    )


def select_context(
    candidates: Sequence[ContextCandidate],
    *,
    workspace_id: str,
    index_generation: int,
    budget: int,
    token_counter: Callable[[str], int],
    tokenizer_id: str,
    policy: SelectionPolicy = "ranked_prefix",
    budget_unit: BudgetUnit = "serialized_context",
    max_items: int = 10,
    wire_format: ContextWireFormat = "full_provenance",
) -> ContextPack:
    """
    Pack authorized ranked occurrences without labels, inference or source mutation.

    :param candidates: At most 50 unique ranked source occurrences, already authorized by the caller.
    :param workspace_id: Required workspace identity for every occurrence; this check is not authorization.
    :param index_generation: Required non-negative persisted generation for every occurrence.
    :param budget: Positive maximum in the explicitly declared budget unit.
    :param token_counter: Deterministic local counter for the declared tokenizer; no network is needed.
    :param tokenizer_id: Non-empty versioned counter identity recorded with the pack.
    :param policy: Ranked prefix by default; explicit experimental alternatives skip overflow or contained spans.
    :param budget_unit: Full serialized evidence envelope by default. Source-content-only supports historical replay.
    :param max_items: Maximum selected whole chunks, between 1 and 50; defaults to 10.
    :param wire_format: Full provenance by default; compact citations retain the complete sidecar and catalog hash.
    :returns: Original selected candidates, all candidate decisions and both token measurements.
    :raises ValueError: If policy, limits, scope, provenance or token counts are inconsistent.
    """
    if (
        type(budget) is not int
        or budget < 1
        or type(max_items) is not int
        or not 1 <= max_items <= 50
        or not isinstance(tokenizer_id, str)
        or not tokenizer_id.strip()
        or policy not in {"ranked_prefix", "skip_oversized", "contained_span"}
        or budget_unit not in {"source_content", "serialized_context"}
        or wire_format not in {"full_provenance", "compact_citations"}
    ):
        raise ValueError("INVALID_CONTEXT_POLICY")
    _validate_candidates(candidates, workspace_id=workspace_id, index_generation=index_generation)
    selected: list[ContextCandidate] = []
    decisions: list[ContextDecision] = []
    used = 0
    serialized_used = 0
    stopped = False
    for rank, item in enumerate(candidates, start=1):
        cost = _tokens(token_counter, item.content)
        retained = next((parent for parent in selected if _contains(parent, item)), None)
        prior_serialized = serialized_used if budget_unit == "serialized_context" else None
        projected_serialized = None
        reason: SelectionReason
        if stopped:
            reason = "prefix_stopped"
        elif policy == "contained_span" and retained is not None:
            reason = "contained_source_span"
        elif len(selected) >= max_items:
            reason = "item_limit"
        else:
            if budget_unit == "source_content":
                projected = used + cost
            else:
                projected_serialized = _tokens(token_counter, _serialize([*selected, item], wire_format=wire_format))
                projected = projected_serialized
            if projected > budget:
                reason = "budget_exceeded"
                stopped = policy == "ranked_prefix"
            else:
                selected.append(item)
                used += cost
                if projected_serialized is not None:
                    serialized_used = projected_serialized
                reason = "selected"
        decisions.append(
            ContextDecision(
                chunk_id=item.chunk_id,
                rank=rank,
                reason=reason,
                source_content_tokens=cost,
                retained_chunk_id=retained.chunk_id if reason == "contained_source_span" and retained else None,
                prior_serialized_tokens=prior_serialized,
                projected_serialized_tokens=projected_serialized,
                serialized_token_delta=projected_serialized - prior_serialized
                if projected_serialized is not None and prior_serialized is not None
                else None,
                serialized_measurement="source_budget"
                if budget_unit == "source_content"
                else "counted"
                if projected_serialized is not None
                else "not_evaluated",
            )
        )
    serialized = _serialize(selected, wire_format=wire_format)
    return ContextPack(
        selected=tuple(selected),
        decisions=tuple(decisions),
        budget=budget,
        budget_unit=budget_unit,
        tokenizer_id=tokenizer_id,
        policy_revision=f"{policy}/v1",
        source_content_tokens=used,
        serialized_tokens=_tokens(token_counter, serialized) if serialized else 0,
        serialized_context=serialized,
        wire_format=wire_format,
    )


def verify_context_wire(
    pack: ContextPack,
    *,
    workspace_id: str,
    index_generation: int,
    native_locators: Mapping[str, Mapping[str, object]] | None = None,
) -> None:
    """
    Verify exact wire evidence against its unchanged scoped provenance sidecar.

    :param pack: Typed pack containing both model-visible bytes and full selected original occurrences.
    :param workspace_id: Required caller-authorized workspace; this check does not grant access.
    :param index_generation: Required immutable index generation.
    :param native_locators: Exact native metadata for every selected PDF projection. The caller separately verifies
        the qualified original PDF and its page/block/cell evidence; projection coordinates are never binary offsets.
    :raises ValueError: If scope, provenance, wire format or canonical evidence bytes differ.
    """
    _validate_candidates(pack.selected, workspace_id=workspace_id, index_generation=index_generation)
    for item in pack.selected:
        if item.source_span_basis == "extracted_pdf_projection":
            locator = (native_locators or {}).get(item.chunk_id)
            if locator is None:
                raise ValueError("CONTEXT_NATIVE_LOCATOR_REQUIRED")
            canonical = json.dumps(
                dict(locator), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            )
            page = locator.get("page_number")
            block = locator.get("block_id")
            if (
                len(canonical.encode()) > 1_048_576
                or hashlib.sha256(canonical.encode()).hexdigest() != item.native_locator_sha256
                or locator.get("source_span_basis") != "extracted_pdf_projection"
                or locator.get("source_span") != {"start": item.char_start, "end": item.char_end}
                or locator.get("retrieval_sha256") != item.content_sha256
                or locator.get("source_sha256") != item.original_sha256
                or not isinstance(page, int)
                or isinstance(page, bool)
                or page < 1
                or not isinstance(block, str)
                or not block
            ):
                raise ValueError("CONTEXT_NATIVE_LOCATOR_MISMATCH")
    if pack.wire_format not in {"full_provenance", "compact_citations"} or pack.serialized_context != _serialize(
        pack.selected, wire_format=pack.wire_format
    ):
        raise ValueError("CONTEXT_WIRE_SIDECAR_MISMATCH")
