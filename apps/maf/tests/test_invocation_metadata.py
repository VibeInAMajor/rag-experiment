import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from agent_runtime.configuration import load_profiles, usage_accounting_observation
from agent_runtime.contracts import (
    AccountingObservation,
    CacheObservation,
    InputMeasurement,
    InvocationMetadata,
    InvocationResult,
    QuotaObservation,
    Usage,
    serialize_invocation_result,
)


def _result() -> InvocationResult:
    usage = Usage(input_tokens=100, output_tokens=10, cached_input_tokens=30, cached_write_input_tokens=20)
    profile = load_profiles({})["semantic-review"]
    return InvocationResult(
        request_id="offline-request",
        agent_id="structured-smoke",
        profile_id=profile.profile_id,
        outcome="ok",
        output={"marker": "cobalt"},
        error=None,
        metadata=InvocationMetadata(
            runtime_revision="offline",
            elapsed_ms=10,
            configured_model=profile.model,
            model=profile.model,
            usage=usage,
            requests=1,
            estimated_cost_kind="exact_categories",
            cache=CacheObservation(
                policy_fingerprint="a" * 64,
                layout_revision="no-breakpoint/v1",
                eligibility="static_prefix_too_short",
                prefix_tokens=317,
            ),
            input_measurement=InputMeasurement(
                wire_bytes=1000, instructions_bytes=100, schema_bytes=300, input_bytes=200
            ),
            quota=QuotaObservation(request_limit=100, request_remaining=99, retry_after_seconds=0.5),
            accounting=usage_accounting_observation(profile, profile.model, usage),
        ),
    )


def test_default_serialization_preserves_strict_legacy_metadata_shape() -> None:
    result = _result()
    payload = json.loads(serialize_invocation_result(result))
    assert payload["schema_version"] == 1
    assert set(payload["metadata"]["usage"]) == {
        "input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "cached_input_tokens",
    }
    assert not {"cache", "input_measurement", "quota", "accounting", "estimated_cost_kind"}.intersection(
        payload["metadata"]
    )
    decoded = InvocationResult.model_validate_json(serialize_invocation_result(result))
    assert decoded.metadata.cache is None
    assert decoded.metadata.usage is not None and decoded.metadata.usage.cached_write_input_tokens is None
    assert decoded.metadata.accounting is None


def test_explicit_version_two_roundtrips_new_metadata_and_nullable_usage() -> None:
    result = _result()
    encoded = serialize_invocation_result(result, schema_version=2)
    payload = json.loads(encoded)
    assert payload["schema_version"] == 2
    assert payload["metadata"]["usage"]["cached_write_input_tokens"] == 20
    assert payload["metadata"]["estimated_cost_kind"] == "exact_categories"
    assert payload["metadata"]["cache"]["schema_version"] == 1
    assert payload["metadata"]["input_measurement"]["billable"] is False
    assert payload["metadata"]["quota"]["request_remaining"] == 99
    decoded = InvocationResult.model_validate_json(encoded)
    assert decoded.metadata.cache == result.metadata.cache
    assert decoded.metadata.accounting == result.metadata.accounting
    assert decoded.metadata.usage == result.metadata.usage
    assert serialize_invocation_result(decoded, schema_version=2) == encoded


def test_legacy_records_keep_their_recorded_price_and_do_not_gain_new_accounting() -> None:
    payload = json.loads(serialize_invocation_result(_result()))
    payload["metadata"]["pricing_version"] = "historical-price-revision"
    payload["metadata"]["estimated_cost_usd"] = "0.123456789"
    replayed = InvocationResult.model_validate_json(json.dumps(payload))
    upgraded = json.loads(serialize_invocation_result(replayed, schema_version=2))
    assert upgraded["metadata"]["pricing_version"] == "historical-price-revision"
    assert upgraded["metadata"]["estimated_cost_usd"] == "0.123456789"
    assert upgraded["metadata"]["accounting"] is None
    assert upgraded["metadata"]["estimated_cost_kind"] is None
    assert upgraded["metadata"]["usage"]["cached_write_input_tokens"] is None


@pytest.mark.parametrize("schema_version", [1, 2])
@pytest.mark.parametrize(
    "output_revision", ["derive_reference/3", "judge_evidence/2", "judge_context/2", "judge_answer/2"]
)
def test_historical_producer_identity_remains_readable(schema_version: int, output_revision: str) -> None:
    payload = json.loads(serialize_invocation_result(_result(), schema_version=schema_version))
    payload["metadata"]["runtime_revision"] = "0.4.4"
    payload["metadata"]["output_schema_revision"] = output_revision
    restored = InvocationResult.model_validate_json(json.dumps(payload))
    assert restored.metadata.runtime_revision == "0.4.4"
    assert restored.metadata.output_schema_revision == output_revision
    assert json.loads(serialize_invocation_result(restored, schema_version=schema_version)) == payload


@pytest.mark.parametrize("version", [True, 1.0, "2", 0, 3])
def test_result_version_requires_an_exact_supported_integer(version: object) -> None:
    payload = json.loads(serialize_invocation_result(_result()))
    payload["schema_version"] = version
    with pytest.raises(ValidationError):
        InvocationResult.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize("version", [True, 1.0, 3])
def test_serializer_cannot_coerce_a_version(version: object) -> None:
    with pytest.raises(ValueError, match="Unsupported result schema version"):
        # Exercise malformed wire versions beyond the static Literal boundary.
        serialize_invocation_result(_result(), schema_version=version)  # type: ignore[arg-type]


@pytest.mark.parametrize("flag", [0, 1, True, "false"])
def test_measurement_flags_require_exact_false_booleans(flag: object) -> None:
    fields = {"wire_bytes": 100, "instructions_bytes": 10, "schema_bytes": 20, "input_bytes": 30}
    for name in ("billable", "estimates_additive"):
        with pytest.raises(ValidationError):
            InputMeasurement.model_validate({**fields, name: flag})
    with pytest.raises(ValidationError):
        AccountingObservation.model_validate(
            {
                "tariff_fingerprint": "a" * 64,
                "pricing_version": "offline",
                "regional_allowance": Decimal("1.10"),
                "savings_basis": "not_measurable",
                "cost_is_invoice": flag,
            }
        )


@pytest.mark.parametrize("value", [True, -1, 2**53, "100"])
def test_quota_counts_are_bounded_integers(value: object) -> None:
    with pytest.raises(ValidationError):
        QuotaObservation.model_validate({"request_remaining": value})


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, 86401])
def test_quota_reset_durations_are_finite_and_bounded(value: object) -> None:
    with pytest.raises(ValidationError):
        QuotaObservation.model_validate({"reset_tokens_seconds": value})


def test_safe_metadata_rejects_raw_text_fields_and_identifiers() -> None:
    with pytest.raises(ValidationError):
        CacheObservation.model_validate(
            {
                "policy_fingerprint": "private-source-identity",
                "layout_revision": "no-breakpoint/v1",
                "eligibility": "disabled",
            }
        )
    with pytest.raises(ValidationError):
        QuotaObservation.model_validate({"raw_headers": "private-header-value"})


@pytest.mark.parametrize(
    ("basis", "baseline", "savings", "reason"),
    [
        ("exact_categories", Decimal("1"), Decimal("0.1"), None),
        ("exact_categories", Decimal("1"), Decimal("-0.1"), None),
        ("exact_categories", Decimal("0"), Decimal("0"), None),
        ("not_measurable", None, None, "missing_usage"),
        ("not_measurable", Decimal("1"), None, "missing_usage"),
        ("not_measurable", None, None, "invalid_usage"),
    ],
)
def test_accounting_accepts_complete_signed_savings_and_honest_partial_evidence(
    basis: str, baseline: Decimal | None, savings: Decimal | None, reason: str | None
) -> None:
    observation = AccountingObservation.model_validate(
        {
            "tariff_fingerprint": "a" * 64,
            "pricing_version": "offline",
            "regional_allowance": Decimal("1.10"),
            "savings_basis": basis,
            "estimated_without_cache_usd": baseline,
            "estimated_net_savings_usd": savings,
            "unknown_reason": reason,
        }
    )
    assert observation.estimated_without_cache_usd == baseline
    assert observation.estimated_net_savings_usd == savings


@pytest.mark.parametrize(
    ("basis", "baseline", "savings", "reason"),
    [
        ("exact_categories", None, Decimal("0"), None),
        ("exact_categories", Decimal("1"), None, None),
        ("exact_categories", Decimal("1"), Decimal("0"), "missing_usage"),
        ("not_measurable", None, Decimal("0"), "missing_usage"),
        ("not_measurable", Decimal("1"), None, None),
    ],
)
def test_accounting_rejects_contradictory_savings_claims(
    basis: str, baseline: Decimal | None, savings: Decimal | None, reason: str | None
) -> None:
    with pytest.raises(ValidationError):
        AccountingObservation.model_validate(
            {
                "tariff_fingerprint": "a" * 64,
                "pricing_version": "offline",
                "regional_allowance": Decimal("1.10"),
                "savings_basis": basis,
                "estimated_without_cache_usd": baseline,
                "estimated_net_savings_usd": savings,
                "unknown_reason": reason,
            }
        )
