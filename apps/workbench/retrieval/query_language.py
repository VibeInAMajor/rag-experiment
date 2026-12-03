"""Conservative question-prefix language hints; uncertainty never changes retrieval routing."""

import re
from typing import Literal

from apps.workbench.retrieval.query_analysis import decompose_query

QueryLanguage = Literal["en", "ru", "uk", "unknown"]
_PREFIX = re.compile(r"^\W*([^\W\d_]+)")
_ENGLISH = frozenset(
    ("what", "which", "when", "where", "why", "how", "who", "does", "did", "is", "are", "was", "were", "can")
)
_RUSSIAN = frozenset(("что", "какой", "какая", "какие", "когда", "почему", "где", "как", "кто", "чем", "сколько"))
_UKRAINIAN = frozenset(("що", "який", "яка", "які", "коли", "чому", "де", "як", "хто", "чим", "скільки"))
_VOCABULARIES: tuple[tuple[QueryLanguage, frozenset[str]], ...] = (
    ("en", _ENGLISH),
    ("ru", _RUSSIAN),
    ("uk", _UKRAINIAN),
)


def query_language_hint(query: str) -> QueryLanguage:
    """
    Return a language only for a unique recognized leading question word.

    :param query: Original question, validated by the existing bounded query-analysis contract.
    :returns: English, Russian, Ukrainian or explicit unknown; this heuristic is not a statistical detector.
    :raises ValueError: If the question violates the existing query-analysis input contract.
    """
    decompose_query(query, maximum=1)
    match = _PREFIX.match(query.strip().casefold())
    if match is None:
        return "unknown"
    word = match[1]
    matches: list[QueryLanguage] = []
    for language, vocabulary in _VOCABULARIES:
        if word in vocabulary:
            matches.append(language)
    return matches[0] if len(matches) == 1 else "unknown"
