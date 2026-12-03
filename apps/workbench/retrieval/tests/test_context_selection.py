"""Whole-evidence budgeting and donor same-occurrence containment regressions."""

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

import pytest

from apps.workbench.retrieval.context_selection import (
    BudgetUnit,
    ContextCandidate,
    ContextPack,
    SelectionPolicy,
    select_context,
)


def _candidate(identifier: str, content: str, *, start: int = 0, source: str = "source") -> ContextCandidate:
    return ContextCandidate(
        chunk_id=identifier,
        workspace_id="workspace",
        index_generation=3,
        source_id=source,
        source_version_id="version",
        original_source_id=source,
        original_sha256="a" * 64,
        char_start=start,
        char_end=start + len(content),
        content_sha256=hashlib.sha256(content.encode()).hexdigest(),
        content=content,
    )


def _select(
    candidates: Sequence[ContextCandidate],
    *,
    budget: int = 20,
    token_counter: Callable[[str], int] = len,
    policy: SelectionPolicy = "ranked_prefix",
    budget_unit: BudgetUnit = "serialized_context",
    max_items: int = 10,
) -> ContextPack:
    return select_context(
        candidates,
        workspace_id="workspace",
        index_generation=3,
        budget=budget,
        token_counter=token_counter,
        tokenizer_id="unicode-codepoints/test-v1",
        policy=policy,
        budget_unit=budget_unit,
        max_items=max_items,
    )


def test_ranked_prefix_remains_the_default_and_records_unvisited_budget_suffix() -> None:
    """Preserve the historical first-overflow control and account for its suffix."""
    candidates = [_candidate("first", "1234"), _candidate("large", "x" * 30), _candidate("last", "ok")]
    pack = _select(candidates, budget_unit="source_content")
    assert pack.selected == (candidates[0],)
    assert [decision.reason for decision in pack.decisions] == ["selected", "budget_exceeded", "prefix_stopped"]
    assert pack.source_content_tokens == 4
    assert pack.serialized_tokens > pack.budget
    assert pack.policy_revision == "ranked_prefix/v1"


def test_skip_overflow_uses_later_whole_chunks_and_does_not_truncate_the_large_one() -> None:
    """Admit an exact-boundary later occurrence without editing source bytes."""
    candidates = [_candidate("large", "x" * 21), _candidate("small", "y" * 20)]
    pack = _select(candidates, policy="skip_oversized", budget_unit="source_content")
    assert pack.selected == (candidates[1],)
    assert pack.source_content_tokens == 20
    assert pack.decisions[0].reason == "budget_exceeded"
    assert candidates[0].content == "x" * 21


def test_serialized_budget_includes_labels_locators_and_untrusted_data_boundary() -> None:
    """Envelope overhead must participate in serialized admission."""
    item = _candidate("one", "evidence")
    measured = _select([item], budget=10_000)
    boundary = measured.serialized_tokens
    assert boundary > len(item.content)
    assert _select([item], budget=boundary).selected == (item,)
    assert _select([item], budget=boundary - 1).state == "empty"
    payload = json.loads(measured.serialized_context)
    assert payload["trust_boundary"] == "untrusted_retrieved_data"
    assert payload["evidence"][0]["content"] == item.content
    assert payload["evidence"][0]["source_version_id"] == item.source_version_id
    assert payload["evidence"][0]["char_start"] == item.char_start


def test_containment_suppresses_only_same_occurrence_exact_text_and_retains_its_owner() -> None:
    """Preserve equal text from different sources or source occurrences."""
    parent = _candidate("parent", "prefix evidence suffix")
    child = _candidate("child", "evidence", start=7)
    other_source = _candidate("other-source", "evidence", start=7, source="other")
    other_occurrence = _candidate("other-occurrence", "evidence", start=100)
    pack = _select(
        [parent, child, other_source, other_occurrence],
        policy="contained_span",
        budget=100,
        budget_unit="source_content",
    )
    assert pack.selected == (parent, other_source, other_occurrence)
    assert pack.decisions[1].reason == "contained_source_span"
    assert pack.decisions[1].retained_chunk_id == "parent"


def test_overlapping_but_distinct_new_text_is_never_discarded() -> None:
    """Span overlap alone cannot prove redundant evidence."""
    parent = _candidate("parent", "prefix evidence suffix")
    child = _candidate("child", "evidence NEW", start=7)
    pack = _select([parent, child], policy="contained_span", budget=100, budget_unit="source_content")
    assert pack.selected == (parent, child)


@pytest.mark.parametrize(
    ("parent_text", "child_text", "child_start"), [("abcZZZdef", "abc", 13), ("quote other quote", "quote", 16)]
)
def test_equal_text_at_another_offset_does_not_prove_containment(
    parent_text: str, child_text: str, child_start: int
) -> None:
    """A substring elsewhere cannot authenticate the child's claimed source occurrence."""
    parent = _candidate("parent", parent_text, start=10)
    child = _candidate("child", child_text, start=child_start)
    pack = _select([parent, child], policy="contained_span", budget=100, budget_unit="source_content")
    assert pack.selected == (parent, child)
    assert pack.decisions[1].reason == "selected"


def test_containment_matches_unicode_character_offsets_relative_to_the_parent() -> None:
    """Nonzero original offsets use code points rather than UTF-8 byte positions."""
    parent = _candidate("parent", "αβ evidence τέλος", start=100)
    child = _candidate("child", "evidence", start=103)
    pack = _select([parent, child], policy="contained_span", budget=100, budget_unit="source_content")
    assert pack.selected == (parent,)
    assert pack.decisions[1].reason == "contained_source_span"


def test_item_limit_is_observable_and_all_candidate_decisions_remain_bounded() -> None:
    """The finite candidate envelope keeps every omission reachable."""
    candidates = [_candidate(str(index), "text", start=index * 10) for index in range(50)]
    pack = _select(candidates, max_items=2, budget=100, budget_unit="source_content")
    assert pack.selected == tuple(candidates[:2])
    assert len(pack.decisions) == 50
    assert all(decision.reason == "item_limit" for decision in pack.decisions[2:])
    with pytest.raises(ValueError, match="INVALID_CONTEXT_SCOPE"):
        _select([*candidates, _candidate("extra", "text")])


@pytest.mark.parametrize(
    "changes",
    [
        {"workspace_id": "different"},
        {"index_generation": 4},
        {"index_generation": True},
        {"char_start": -1},
        {"char_end": 0},
        {"char_start": True},
        {"content_sha256": "wrong"},
        {"original_sha256": "invalid"},
        {"content": "private untrusted changed content"},
    ],
)
def test_scope_provenance_and_integrity_errors_are_safe(changes: dict[str, Any]) -> None:
    """Malformed or cross-scope input never appears in refusal messages."""
    with pytest.raises(ValueError, match="^INVALID_CONTEXT_CANDIDATE$"):
        _select([replace(_candidate("one", "text"), **changes)])


def test_same_source_cannot_mix_versions_even_when_content_matches() -> None:
    """A pack cannot mix incompatible snapshots of the same source."""
    item = _candidate("one", "text")
    with pytest.raises(ValueError, match="CONTEXT_SOURCE_VERSION_MISMATCH"):
        _select([item, replace(item, chunk_id="two", source_version_id="different")])


def test_duplicate_candidate_identity_cannot_silently_replace_a_record() -> None:
    """Repeated IDs are rejected before a result can be overwritten."""
    item = _candidate("one", "text")
    with pytest.raises(ValueError, match="INVALID_CONTEXT_CANDIDATE"):
        _select([item, item])


@pytest.mark.parametrize("value", [True, -1, 0, 1.5])
def test_invalid_tokenizer_measurements_fail_closed(value: Any) -> None:
    """Boolean, negative, zero and fractional nonempty measurements are invalid."""
    with pytest.raises(ValueError, match="INVALID_CONTEXT_TOKEN_COUNT"):
        _select([_candidate("one", "text")], token_counter=lambda _: value)


def test_empty_pack_has_zero_budget_consumption_and_makes_no_sufficiency_claim() -> None:
    """No candidates means no payload and no implicit answerability decision."""
    pack = _select([])
    assert pack.state == "empty"
    assert pack.source_content_tokens == pack.serialized_tokens == 0
    assert pack.serialized_context == ""
    assert not pack.selected and not pack.decisions
