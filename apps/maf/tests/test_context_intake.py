"""Whole-context intake remains bounded and offline before provider construction."""

import asyncio
import json
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import JsonValue

from agent_runtime import cli
from agent_runtime.agents.registration import VerdictRejected
from agent_runtime.agents.semantic_judge.agent import JUDGE_MODES
from agent_runtime.agents.semantic_judge.contracts import JudgeContextInput, JudgeEvidenceInput, JudgeEvidenceResult
from agent_runtime.agents.semantic_judge.validation import validate_verdict
from agent_runtime.agents.semantic_judge.violations import VerdictRule
from agent_runtime.configuration import ModelProfile, RunPolicy, load_profiles
from agent_runtime.contracts import MAX_REQUEST_BYTES, ErrorCode, InvocationRequest, InvocationResult
from agent_runtime.runtime import AgentApplication, AgentRuntime, _admit_input

_APPROVED = RunPolicy(allow_external=True, data_classification="synthetic")


def _fragment(index: int, *, size: int) -> dict[str, JsonValue]:
    prefix = f"Synthetic fragment {index:02}: "
    text = prefix + "x" * (size - len(prefix))
    start = index * 10_000
    return {
        "id": f"fragment-{index}",
        "start": start,
        "end": start + len(text),
        "text": text,
        "sha256": sha256(text.encode()).hexdigest(),
    }


def _request(
    *, profile_id: str = "semantic-review", fragments: int = 10, fragment_size: int = 1_800
) -> InvocationRequest:
    return InvocationRequest(
        schema_version=1,
        request_id="whole-context-intake",
        agent_id="semantic-judge",
        profile_id=profile_id,
        input={
            "mode": "judge_context",
            "question": "Does this complete synthetic context establish the requested marker?",
            "language": "en",
            "reference": {
                "revision": "synthetic-reference",
                "answerability": "answerable",
                "constraints": [],
                "facts": [{"id": "marker", "statement": "The marker is cobalt.", "required": True}],
            },
            "context": [_fragment(index, size=fragment_size) for index in range(fragments)],
        },
    )


def _offline_result(
    request: InvocationRequest, *, policy: RunPolicy | None = None, profiles: dict[str, ModelProfile] | None = None
) -> InvocationResult:
    factory = Mock(side_effect=AssertionError("Intake constructed a provider runtime"))
    application = AgentApplication(factory, load_profiles({}) if profiles is None else profiles)
    result = asyncio.run(application.invoke(request, policy=RunPolicy() if policy is None else policy, environ={}))
    assert result.output is None
    assert result.metadata.requests == 0
    factory.assert_not_called()
    return result


@pytest.mark.parametrize("profile_id", ["semantic-review", "semantic-review-6.2"])
def test_whole_ten_fragment_context_over_old_stdin_limit_reaches_egress_gate(
    profile_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = _request(profile_id=profile_id)
    payload = request.model_dump_json().encode()
    assert 16_384 < len(payload) <= 32_768 < MAX_REQUEST_BYTES == 262_144
    monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(payload), encoding="utf-8"))

    parsed = cli._read_request()
    validated, input_json = _admit_input(
        parsed, agent=JUDGE_MODES["judge_context"], profile=load_profiles({})[profile_id], policy=_APPROVED
    )

    assert parsed == request
    assert isinstance(validated, JudgeContextInput)
    assert len(validated.context) == 10
    assert json.loads(input_json) == request.input
    result = _offline_result(parsed)
    assert result.error is not None and result.error.code == ErrorCode.EGRESS_DISABLED
    # A default-budget invocation also passes cost admission, stopping before provider creation at the missing-key gate.
    no_key = _offline_result(parsed, policy=_APPROVED)
    assert no_key.error is not None and no_key.error.code == ErrorCode.MISSING_CREDENTIALS


@pytest.mark.parametrize("configured_effort", ["low", "medium", "high", "xhigh", "max"])
def test_both_sol_models_and_every_configured_effort_share_new_intake_caps(configured_effort: str) -> None:
    profiles = load_profiles({"MAF_OPENAI_REASONING_EFFORT": configured_effort})
    assert len(profiles) == 10
    assert {profile.model for profile in profiles.values()} == {"gpt-6.1-sol", "gpt-6.2-sol"}
    assert RunPolicy().max_cost_usd == Decimal("0.90")
    for profile in profiles.values():
        assert profile.max_input_tokens == 196_608
        assert profile.max_output_tokens == 32_000
        assert profile.timeout_seconds == 90
        assert profile.max_response_bytes == 1_048_576
        assert profile.estimated_max_cost_usd == Decimal("0.892672")
        request = _request(profile_id=profile.profile_id)
        validated, serialized = _admit_input(
            request, agent=JUDGE_MODES["judge_context"], profile=profile, policy=_APPROVED
        )
        assert isinstance(validated, JudgeContextInput)
        assert len(validated.context) == 10
        assert json.loads(serialized) == request.input


def test_same_whole_context_is_rejected_by_legacy_input_profile_without_truncation() -> None:
    request = _request()
    profiles = load_profiles({})
    profiles[request.profile_id] = replace(profiles[request.profile_id], max_input_tokens=16_384)
    before = request.model_dump_json()

    result = _offline_result(request, profiles=profiles)

    assert result.error is not None and result.error.code == ErrorCode.INVALID_INPUT
    assert request.model_dump_json() == before
    assert len(JudgeContextInput.model_validate(request.input).context) == 10


def test_valid_whole_context_over_conservative_input_cap_is_rejected_before_provider() -> None:
    request = _request(fragments=6, fragment_size=32_000)
    # The transport can carry this whole envelope, and its individual fragments satisfy the unchanged schema.
    assert len(request.model_dump_json().encode()) <= MAX_REQUEST_BYTES
    assert len(JudgeContextInput.model_validate(request.input).context) == 6
    before = request.model_dump_json()

    result = _offline_result(request, policy=_APPROVED)

    assert result.error is not None and result.error.code == ErrorCode.INVALID_INPUT
    assert request.model_dump_json() == before


def test_cli_rejects_one_byte_above_new_envelope_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _request().model_dump_json().encode().ljust(MAX_REQUEST_BYTES) + b" "
    assert len(payload) == MAX_REQUEST_BYTES + 1
    monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(payload), encoding="utf-8"))
    with pytest.raises(ValueError, match="byte limit"):
        cli._read_request()


@pytest.mark.parametrize("text", ["x" * 32_768, "🧭" * 32_768])
def test_full_32768_character_source_survives_cli_and_offline_admission(
    text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = _request(fragments=1).model_dump(mode="json")
    data["input"]["context"] = [
        {
            "id": "whole-source",
            "start": 100,
            "end": 100 + len(text),
            "text": text,
            "sha256": sha256(text.encode()).hexdigest(),
        }
    ]
    request = InvocationRequest.model_validate(data)
    payload = request.model_dump_json().encode()
    assert 32_768 < len(payload) < MAX_REQUEST_BYTES
    monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(payload), encoding="utf-8"))
    parsed = cli._read_request()
    assert parsed == request
    assert parsed.input["context"] == data["input"]["context"]
    result = _offline_result(parsed, policy=_APPROVED)
    assert result.error is not None and result.error.code == ErrorCode.MISSING_CREDENTIALS


@pytest.mark.parametrize(
    ("budget", "error"),
    [
        ("0.892671", ErrorCode.BUDGET_EXCEEDED),
        ("0.90", ErrorCode.MISSING_CREDENTIALS),
        ("1.000001", ErrorCode.CONFIGURATION_ERROR),
    ],
)
def test_new_reserve_and_unchanged_hard_budget_limit_stop_before_provider(budget: str, error: ErrorCode) -> None:
    result = _offline_result(_request(), policy=replace(_APPROVED, max_cost_usd=Decimal(budget)))
    assert result.error is not None and result.error.code == error


def test_32768_character_unicode_quote_survives_mock_runtime_response_and_source_checks() -> None:
    marker = "The marker is cobalt."
    text = "🧭" * (32_768 - len(marker)) + marker
    data = _request(fragments=1).model_dump(mode="json")
    data["input"]["context"] = [
        {
            "id": "whole-source",
            "start": 100,
            "end": 100 + len(text),
            "text": text,
            "sha256": sha256(text.encode()).hexdigest(),
        }
    ]
    request = InvocationRequest.model_validate(data)
    quote = {"source_id": "whole-source", "start": None, "end": None, "text": text}
    reply = {
        "mode": "judge_context",
        "sufficiency": "sufficient",
        "rationale": "The source records the marker.",
        "constraint_assessments": [],
        "fact_assessments": [{"fact_id": "marker", "status": "supported", "quotes": [quote]}],
        "spans": [{"kind": "useful", "quote": quote}],
    }
    serialized = json.dumps(reply, ensure_ascii=False)
    assert 131_072 < len(serialized.encode()) < 1_048_576
    runtime = AsyncMock(spec=AgentRuntime)
    runtime.invoke.return_value = serialized
    app = AgentApplication(lambda: runtime, load_profiles({}))
    result = asyncio.run(app.invoke(request, policy=_APPROVED, environ={"OPENAI_API_KEY": "offline-test-key"}))
    assert result.outcome == "ok" and result.error is None
    assert result.metadata.output_schema_revision == "judge_context/3"
    assert result.output is not None
    assert result.output["spans"][0]["quote"] == {**quote, "start": 100, "end": 100 + len(text)}
    runtime.invoke.assert_called_once()


def test_response_over_one_mib_still_fails_without_retries() -> None:
    runtime = AsyncMock(spec=AgentRuntime)
    runtime.invoke.return_value = "x" * (1_048_576 + 1)
    app = AgentApplication(lambda: runtime, load_profiles({}))
    result = asyncio.run(app.invoke(_request(), policy=_APPROVED, environ={"OPENAI_API_KEY": "offline-test-key"}))
    assert result.error is not None and result.error.code == ErrorCode.RESPONSE_TOO_LARGE
    assert result.output is None
    runtime.invoke.assert_called_once()


@pytest.mark.parametrize("violation", ["thirteen_fragments", "oversized_excerpt", "incorrect_hash"])
def test_expanded_total_intake_does_not_relax_fragment_or_hash_contracts(violation: str) -> None:
    request = _request()
    data = request.model_dump(mode="json")
    if violation == "thirteen_fragments":
        data["input"]["context"] = [_fragment(index, size=1_800) for index in range(13)]
    elif violation == "oversized_excerpt":
        data["input"]["context"][0] = _fragment(0, size=32_769)
    else:
        data["input"]["context"][0]["sha256"] = "0" * 64
    altered = InvocationRequest.model_validate(data)
    before = altered.model_dump_json()

    result = _offline_result(altered, policy=_APPROVED)

    assert result.error is not None and result.error.code == ErrorCode.INVALID_INPUT
    assert altered.model_dump_json() == before


@pytest.mark.parametrize("violated_scope", [False, True])
def test_one_complete_fact_with_other_fact_missing_remains_direct_only_with_valid_scope(violated_scope: bool) -> None:
    ship = "Ship B" if violated_scope else "Ship A"
    text = f"{ship} launches in July."
    request = JudgeEvidenceInput.model_validate(
        {
            "mode": "judge_evidence",
            "question": "When and where does Ship A launch?",
            "language": "en",
            "candidate": {
                "id": "candidate",
                "start": 0,
                "end": len(text),
                "text": text,
                "sha256": sha256(text.encode()).hexdigest(),
            },
            "sources": [],
            "reference": {
                "revision": "two-facts",
                "answerability": "answerable",
                "constraints": [{"id": "ship", "description": "Ship A's launch."}],
                "facts": [
                    {"id": "date", "statement": "Ship A launches in July.", "required": True},
                    {"id": "port", "statement": "Ship A launches at North Port.", "required": True},
                ],
            },
        }
    )
    verdict = JudgeEvidenceResult.model_validate(
        {
            "mode": "judge_evidence",
            "category": "direct",
            "grade": 3,
            "contradiction": False,
            "constraint_assessments": [
                {"constraint_id": "ship", "status": "violated" if violated_scope else "satisfied"}
            ],
            "fact_assessments": [
                {
                    "fact_id": "date",
                    "status": "supported",
                    "quotes": [{"source_id": "candidate", "start": 0, "end": len(text), "text": text}],
                },
                {"fact_id": "port", "status": "missing", "quotes": []},
            ],
            "spans": [],
            "rationale": "The date is complete, the port is missing; ship identity is a separate scope condition.",
        }
    )
    if violated_scope:
        with pytest.raises(VerdictRejected) as failure:
            validate_verdict(request, verdict)
        assert failure.value.rule == VerdictRule.DIRECT_EVIDENCE_VIOLATES_SCOPE
    else:
        result = validate_verdict(request, verdict)
        assert isinstance(result, JudgeEvidenceResult)
        assert result.grade == 3 and result.fact_assessments[1].status == "missing"
