"""Original-query retention and bounded multilingual clause hints from the pinned donor."""

import pytest

from apps.workbench.retrieval.query_analysis import decompose_query


def test_original_query_and_complete_tail_survive_bounded_clause_grouping() -> None:
    """Every clause remains represented when the facet cap forces grouping."""
    query = "; ".join(f"Required clause {index}" for index in range(19))
    queries = decompose_query(query, maximum=4)
    assert queries[0] == query and len(queries) == 4
    assert all(f"Required clause {index}" in " ".join(queries[1:]) for index in range(19))
    assert decompose_query(query, maximum=1) == (query,)


def test_quoted_signatures_do_not_split_and_hints_keep_their_source_subject() -> None:
    """Code commas stay literal and a separately quoted clause retains its own subject."""
    query = "Explain `Cache.fetch(key, default)`; cache eviction; `Store.write(key, value)` behavior"
    queries = decompose_query(query)
    assert queries == (
        query,
        "Explain `Cache.fetch(key, default)`",
        "Cache.fetch Store.write: cache eviction",
        "`Store.write(key, value)` behavior",
    )


@pytest.mark.parametrize("modifier", ["including exact limits", "в том числе точные пределы", "зокрема точні межі"])
def test_dependent_modifiers_remain_with_their_subject(modifier: str) -> None:
    """Supported language modifiers do not become independent global searches."""
    query = f"Explain capacity, {modifier}; explain cancellation"
    assert decompose_query(query)[1:] == (f"Explain capacity; {modifier}", "explain cancellation")


@pytest.mark.parametrize("query", ["", "  ", "x" * 8193, "private\0text", "private\ud800text"])
def test_invalid_query_is_rejected_without_echoing_it(query: str) -> None:
    """Malformed or oversized query content stays out of the refusal text."""
    with pytest.raises(ValueError, match="^INVALID_QUERY_ANALYSIS_INPUT$"):
        decompose_query(query)


@pytest.mark.parametrize("maximum", [0, 9, True, 2.0])
def test_query_count_is_strictly_bounded(maximum: int) -> None:
    """Boolean, fractional and excess query caps cannot bypass the explicit bound."""
    with pytest.raises(ValueError, match="^INVALID_QUERY_ANALYSIS_INPUT$"):
        decompose_query("original; clause", maximum=maximum)


def test_single_clause_and_repeated_clauses_do_not_manufacture_extra_queries() -> None:
    """Only distinct explicit clause hints augment the unchanged original."""
    assert decompose_query("ordinary original question?") == ("ordinary original question?",)
    assert decompose_query("same; same") == ("same; same", "same")
