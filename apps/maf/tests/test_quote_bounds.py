"""Provider schemas and local diagnostics agree on bounded Unicode evidence."""

from hashlib import sha256
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pydantic import TypeAdapter, ValidationError

from agent_runtime.agents.registration import VerdictRejected
from agent_runtime.agents.semantic_judge.agent import JUDGE_MODES
from agent_runtime.agents.semantic_judge.contracts import (
    ClaimAssessment,
    Excerpt,
    JudgeContextInput,
    JudgeContextResult,
    Quote,
    _ClaimText,
    _QuoteText,
    _ReferenceAnswer,
    _ShortText,
)
from agent_runtime.agents.semantic_judge.validation import validate_verdict
from agent_runtime.agents.semantic_judge.violations import VerdictRule
from agent_runtime.runtime import _schema_failure


def _dereference(root: dict, field: dict) -> dict:
    while "$ref" in field:
        field = root["$defs"][field["$ref"].removeprefix("#/$defs/")]
    return field


def _quote(text: str, **offsets: int | None) -> dict:
    return {"source_id": "fragment", "text": text, "start": None, "end": None, **offsets}


@pytest.mark.parametrize("mode", tuple(JUDGE_MODES))
def test_all_output_schemas_expose_quote_and_short_text_bounds(mode: str) -> None:
    schema = JUDGE_MODES[mode].output_schema.model_json_schema()
    quote = _dereference(schema, schema["$defs"]["Quote"]["properties"]["text"])
    rationale = _dereference(schema, schema["properties"]["rationale"])
    assert quote == {"type": "string", "minLength": 1, "maxLength": 32_768}
    assert rationale == {"type": "string", "minLength": 1, "maxLength": 600}


def _patterns(value: object) -> list[str]:
    if isinstance(value, dict):
        patterns = [value["pattern"]] if "pattern" in value else []
        return patterns + [pattern for item in value.values() for pattern in _patterns(item)]
    if isinstance(value, list):
        return [pattern for item in value for pattern in _patterns(item)]
    return []


@pytest.mark.parametrize("mode", tuple(JUDGE_MODES))
def test_all_input_and_output_schemas_omit_regex_lookaround(mode: str) -> None:
    for model in (JUDGE_MODES[mode].input_schema, JUDGE_MODES[mode].output_schema):
        schema = model.model_json_schema()
        Draft202012Validator.check_schema(schema)
        assert all(token not in pattern for pattern in _patterns(schema) for token in ("(?=", "(?!", "(?<=", "(?<!"))


@pytest.mark.parametrize(
    ("annotation", "limit", "empty_rule", "length_rule"),
    [
        (_QuoteText, 32_768, VerdictRule.QUOTE_TEXT_EMPTY, VerdictRule.QUOTE_TEXT_TOO_LONG),
        (_ClaimText, 1_024, VerdictRule.QUOTE_TEXT_EMPTY, VerdictRule.QUOTE_TEXT_TOO_LONG),
        (_ShortText, 600, VerdictRule.TEXT_EMPTY, VerdictRule.TEXT_TOO_LONG),
        (_ReferenceAnswer, 600, VerdictRule.TEXT_EMPTY, VerdictRule.TEXT_TOO_LONG),
    ],
    ids=["quote", "claim", "short", "reference"],
)
def test_json_schema_and_local_unicode_length_boundaries_agree(
    annotation: Any, limit: int, empty_rule: VerdictRule, length_rule: VerdictRule
) -> None:
    adapter = TypeAdapter(annotation)
    schema = adapter.json_schema()
    assert schema == {"type": "string", "minLength": 1, "maxLength": limit}
    validator = Draft202012Validator(schema)
    for text in ("x", "Ж", "🧭", "Ж" * (limit - 1), "🧭" * limit, "x" * (limit - 1) + "\n"):
        assert validator.is_valid(text)
        assert adapter.validate_python(text) == text
    for text in ("", "Ж" * (limit + 1), "🧭" * (limit + 1), "x" * limit + "\n"):
        assert not validator.is_valid(text)
        with pytest.raises(ValidationError) as rejected:
            adapter.validate_python(text)
        rule_error = rejected.value.errors()[0]["ctx"]["error"]
        assert isinstance(rule_error, VerdictRejected)
        assert rule_error.rule == (empty_rule if not text else length_rule)
    for text in (" \n\t", "\u2003\u3000"):
        with pytest.raises(ValidationError) as rejected:
            adapter.validate_python(text)
        rule_error = rejected.value.errors()[0]["ctx"]["error"]
        assert isinstance(rule_error, VerdictRejected)
        assert rule_error.rule == empty_rule


@pytest.mark.parametrize("text", ["x" * 32_768, "🧭" * 32_768, "x" * 32_767 + "\n"])
def test_full_length_quote_resolves_exactly_against_large_unicode_excerpt(text: str) -> None:
    excerpt = Excerpt(
        id="fragment", text=text, start=137, end=137 + len(text), sha256=sha256(text.encode()).hexdigest()
    )
    request = JudgeContextInput(
        mode="judge_context",
        language="en",
        question="What color was recorded?",
        reference={"revision": "offline", "answerability": "unknown", "facts": [], "constraints": []},
        context=[excerpt],
    )
    verdict = JudgeContextResult.model_validate(
        {
            "mode": "judge_context",
            "sufficiency": "insufficient",
            "rationale": "No requested fact is established.",
            "constraint_assessments": [],
            "fact_assessments": [],
            "spans": [{"kind": "irrelevant", "quote": _quote(text)}],
        }
    )
    result = validate_verdict(request, verdict)
    assert isinstance(result, JudgeContextResult)
    resolved = result.spans[0].quote
    assert (resolved.start, resolved.end, resolved.text) == (137, 137 + len(text), text)


@pytest.mark.parametrize("text", ["x" * 32_769, "🧭" * 32_769, "x" * 32_768 + "\n"])
def test_oversized_quote_retains_safe_verdict_rule(text: str) -> None:
    with pytest.raises(ValidationError) as rejected:
        Quote.model_validate(_quote(text))
    assert _schema_failure(rejected.value, Quote) == (VerdictRule.QUOTE_TEXT_TOO_LONG.value, "text")


@pytest.mark.parametrize("text", ["", " \n\t", "\u2003\u3000"])
def test_quote_nonblank_guard_retains_safe_rule(text: str) -> None:
    with pytest.raises(ValidationError) as rejected:
        Quote.model_validate(_quote(text))
    assert _schema_failure(rejected.value, Quote) == (VerdictRule.QUOTE_TEXT_EMPTY.value, "text")


def test_claim_text_retains_its_separate_1024_character_limit() -> None:
    schema = ClaimAssessment.model_json_schema()
    field = _dereference(schema, schema["properties"]["text"])
    assert field == {"type": "string", "minLength": 1, "maxLength": 1_024}
    payload = {"id": "claim", "text": "🧭" * 1_024, "status": "unknown", "fact_ids": [], "quotes": []}
    assert ClaimAssessment.model_validate(payload).text == payload["text"]
    with pytest.raises(ValidationError) as rejected:
        ClaimAssessment.model_validate({**payload, "text": "🧭" * 1_025})
    assert _schema_failure(rejected.value, ClaimAssessment) == (VerdictRule.QUOTE_TEXT_TOO_LONG.value, "text")


def test_raised_quote_limit_does_not_accept_incorrect_source_or_offsets() -> None:
    text = "🧭" * 32_768
    quote = Quote.model_validate(_quote(text, start=137, end=137 + len(text)))
    source = Excerpt(
        id="fragment",
        text="x" * len(text),
        start=137,
        end=137 + len(text),
        sha256=sha256(("x" * len(text)).encode()).hexdigest(),
    )
    request = JudgeContextInput(
        mode="judge_context",
        language="en",
        question="What color was recorded?",
        reference={"revision": "offline", "answerability": "unknown", "facts": [], "constraints": []},
        context=[source],
    )
    verdict = JudgeContextResult.model_validate(
        {
            "mode": "judge_context",
            "sufficiency": "insufficient",
            "rationale": "No requested fact is established.",
            "constraint_assessments": [],
            "fact_assessments": [],
            "spans": [{"kind": "irrelevant", "quote": quote}],
        }
    )
    with pytest.raises(ValueError, match="supplied interval"):
        validate_verdict(request, verdict)


def test_schema_revisions_change_without_changing_the_prompts() -> None:
    assert {mode: agent.output_schema_revision for mode, agent in JUDGE_MODES.items()} == {
        "derive_reference": "derive_reference/4",
        "judge_evidence": "judge_evidence/3",
        "judge_context": "judge_context/3",
        "judge_answer": "judge_answer/3",
    }
    assert {mode: agent.prompt_revision for mode, agent in JUDGE_MODES.items()} == {
        "derive_reference": "derive_reference/2",
        "judge_evidence": "judge_evidence/5",
        "judge_context": "judge_context/1",
        "judge_answer": "judge_answer/3",
    }
