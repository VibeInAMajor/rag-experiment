"""Wire measurements and cache eligibility cannot cause implicit asset downloads or content egress."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from agent_runtime.adapters import input_measurement, prompt_cache
from agent_runtime.adapters.input_measurement import estimate_visible_tokens, measure_input
from agent_runtime.configuration import CachePolicy, load_profiles


def _select(
    input_json: str, *, scope: str = "approved-public-source", **changes: object
) -> prompt_cache.StaticPromptCache:
    return prompt_cache.select_prompt_cache(
        profile=replace(load_profiles({})["semantic-review"], **changes),
        instructions="Trusted rubric.",
        response_format={"type": "json_schema", "schema": {"type": "object"}},
        input_json=input_json,
        policy=CachePolicy(layout="scoped-reference", scope=scope, data_reuse_allowed=True),
    )


def test_missing_or_corrupt_tokenizer_assets_never_trigger_a_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(tmp_path))
    input_measurement._local_encoding.cache_clear()
    assert estimate_visible_tokens("Private source text") is None
    assert list(tmp_path.iterdir()) == []
    path = input_measurement._encoding_path()
    assert path is not None
    path.write_bytes(b"not the verified encoding")
    input_measurement._local_encoding.cache_clear()
    assert estimate_visible_tokens("Private source text") is None
    assert path.read_bytes() == b"not the verified encoding"
    selected = _select('{"mode":"judge_evidence","question":"Q","reference":{},"candidate":{"text":"C"}}')
    assert selected.key is None and selected.observation is not None
    assert selected.observation.eligibility == "tokenizer_unavailable"


def test_measurement_is_redacted_and_discloses_nonbilling_upper_bound_when_assets_are_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TIKTOKEN_CACHE_DIR", str(tmp_path))
    input_measurement._local_encoding.cache_clear()
    original = json.dumps(
        {
            "question": "private-question",
            "reference": {"facts": ["private-reference"]},
            "candidate": {"text": "private-candidate"},
            "context": ["private-context"],
            "answer": "private-answer",
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    payload: dict[str, object] = {
        "instructions": "private-rubric",
        "input": original,
        "text": {"format": {"type": "object"}},
    }
    wire = json.dumps(payload, separators=(",", ":")).encode()
    observed = measure_input(payload=payload, wire=wire, instructions="private-rubric", input_json=original)
    assert observed.wire_bytes == len(wire)
    assert observed.input_bytes == len(original.encode())
    assert observed.estimated_input_tokens == len(wire)
    assert observed.token_estimate_method == "utf8-upper-bound/v1"
    assert observed.candidate_bytes is not None and observed.reference_bytes is not None
    assert observed.context_bytes is not None and observed.answer_bytes is not None
    assert observed.estimates_additive is observed.billable is False
    assert "private" not in observed.model_dump_json()


def test_scoped_route_binds_reference_schema_model_scope_and_preserves_unique_suffix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(prompt_cache, "estimate_visible_tokens", lambda text: 1200 if len(text) > 100 else 4)
    reference = "A verified source distinguishes the account, reporting period and currency. " * 4
    first = json.dumps({"mode": "judge_evidence", "question": "Q", "reference": reference, "candidate": "first"})
    other = first.replace('"first"', '"second"')
    initial, changed_candidate = _select(first), _select(other)
    assert initial.key == changed_candidate.key
    assert initial.user_prefix == changed_candidate.user_prefix
    assert initial.user_prefix is not None and initial.user_suffix is not None
    assert initial.user_prefix + initial.user_suffix == first
    assert initial.key != _select(first, scope="another-approved-source").key
    assert initial.key != _select(first, model="gpt-6.2-sol").key
    assert initial.key != _select(first, profile_id="semantic-review-6.2").key
    assert initial.key != _select(first.replace("judge_evidence", "judge_context")).key
    assert initial.key != _select(first.replace("reporting period", "different period")).key
    changed_schema = prompt_cache.select_prompt_cache(
        profile=load_profiles({})["semantic-review"],
        instructions="Trusted rubric.",
        response_format={"type": "json_schema", "schema": {"type": "string"}},
        input_json=first,
        policy=CachePolicy(layout="scoped-reference", scope="approved-public-source", data_reuse_allowed=True),
    )
    assert changed_schema.key != initial.key
    assert "verified source" not in repr(initial)
    assert "approved-public-source" not in repr(initial)


@pytest.mark.parametrize(
    "policy",
    [
        CachePolicy(layout="disabled"),
        CachePolicy(layout="scoped-reference"),
        CachePolicy(layout="scoped-reference", scope="approved-scope", data_reuse_allowed=False),
    ],
)
def test_disabled_or_unauthorized_cache_policy_cannot_create_a_data_breakpoint(policy: CachePolicy) -> None:
    selected = prompt_cache.select_prompt_cache(
        profile=load_profiles({})["semantic-review"],
        instructions="Trusted rubric.",
        response_format={"schema": {}},
        input_json='{"mode":"judge_evidence","reference":{},"candidate":{}}',
        policy=policy,
    )
    assert selected.key is None and selected.user_prefix is None and selected.user_suffix is None
    assert selected.observation is not None
    assert selected.observation.eligibility in {"disabled", "scope_required"}
