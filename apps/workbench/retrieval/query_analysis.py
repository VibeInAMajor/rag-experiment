"""Bounded query hints adapted from Enterprise's source-neutral clause decomposition."""

import re

_MAX_QUERY_CHARACTERS = 8192
_MAX_QUERY_FACETS = 8
_QUOTED_CODE = re.compile(r"`([^`]+)`")
_IDENTIFIER = re.compile(r"(?:class\s+|def\s+)?([A-Za-z_]\w*(?:\.\w+)*)")
_CLAUSE = re.compile(r"[,;\n]+|(?<=[.!?])\s+")
_DEPENDENT_CLAUSE = re.compile(
    r"^(?:including|such as|in particular|with respect to|"
    r"включая|в том числе|с уч[её]том|зокрема|включно|у тому числі)\b",
    re.IGNORECASE,
)


def _subject_clauses(clauses: list[str]) -> list[str]:
    grouped: list[str] = []
    for clause in clauses:
        if grouped and _DEPENDENT_CLAUSE.match(clause):
            grouped[-1] += "; " + clause
        else:
            grouped.append(clause)
    return grouped


def decompose_query(query: str, *, maximum: int = _MAX_QUERY_FACETS) -> tuple[str, ...]:
    """
    Keep the complete query and bounded explicit clause hints without semantic inference.

    :param query: Original question, between one and 8,192 characters, without NUL or surrogate code points.
    :param maximum: Maximum total queries, between one and eight, including the original query.
    :returns: Unchanged original first, then distinct whole-clause groups preserving quoted code and modifiers.
    :raises ValueError: If query or the explicit query limit is invalid.
    """
    if (
        not isinstance(query, str)
        or not query.strip()
        or len(query) > _MAX_QUERY_CHARACTERS
        or "\0" in query
        or any(0xD800 <= ord(character) <= 0xDFFF for character in query)
        or type(maximum) is not int
        or not 1 <= maximum <= _MAX_QUERY_FACETS
    ):
        raise ValueError("INVALID_QUERY_ANALYSIS_INPUT")
    if maximum == 1:
        return (query,)
    quoted: list[str] = []

    def protect(match: re.Match[str]) -> str:
        quoted.append(match.group())
        return f"\0{len(quoted) - 1}\0"

    masked = _QUOTED_CODE.sub(protect, query)
    clauses = [part.strip() for part in _CLAUSE.split(masked) if part.strip()]
    clauses = [re.sub(r"\0(\d+)\0", lambda match: quoted[int(match[1])], clause) for clause in clauses]
    clauses = _subject_clauses(clauses)
    if len(clauses) < 2:
        return (query,)
    capacity = maximum - 1
    width = (len(clauses) + capacity - 1) // capacity
    groups = ["; ".join(clauses[start : start + width]) for start in range(0, len(clauses), width)]
    # A quoted selector can carry a shared subject, but a separately quoted clause retains its own subject.
    anchors = tuple(
        dict.fromkeys(
            match[1] for code in _QUOTED_CODE.finditer(query) if (match := _IDENTIFIER.match(code[1])) is not None
        )
    )
    hints = tuple(
        f"{' '.join(anchors)}: {group}" if anchors and _QUOTED_CODE.search(group) is None else group for group in groups
    )
    return tuple(dict.fromkeys((query, *hints)))
