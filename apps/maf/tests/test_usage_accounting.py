from dataclasses import replace
from decimal import Decimal

import pytest
from pydantic import ValidationError

from agent_runtime import configuration
from agent_runtime.configuration import (
    CachePolicy,
    estimate_usage_cost,
    load_profiles,
    standard_tariff_rates,
    tariff_fingerprint,
    usage_accounting_observation,
    verified_tariff,
)
from agent_runtime.contracts import Usage


def test_sol_prices_are_bound_to_each_model_even_when_the_rates_match() -> None:
    profiles = load_profiles({})
    primary, alternate = profiles["semantic-review"], profiles["semantic-review-6.2"]
    assert standard_tariff_rates(model=primary.model) == standard_tariff_rates(model=alternate.model)
    assert tariff_fingerprint(primary) != tariff_fingerprint(alternate)
    assert primary.estimated_max_cost_usd == alternate.estimated_max_cost_usd == Decimal("0.397056")
    unknown = replace(primary, model="unverified-model")
    assert verified_tariff(unknown) is None
    assert estimate_usage_cost(unknown, unknown.model, Usage(input_tokens=100, output_tokens=10)) == (None, None)
    with pytest.raises(ValueError, match="Unverified model tariff"):
        _ = unknown.estimated_max_cost_usd


def test_equal_model_caps_cannot_reuse_another_models_tariff(monkeypatch: pytest.MonkeyPatch) -> None:
    profiles = load_profiles({})
    primary, alternate = profiles["semantic-review"], profiles["semantic-review-6.2"]
    tariff = verified_tariff(alternate)
    assert tariff is not None
    monkeypatch.setitem(configuration._MODEL_TARIFFS, alternate.model, replace(tariff, output=Decimal("20")))
    assert primary.max_output_tokens == alternate.max_output_tokens
    assert alternate.estimated_max_cost_usd > primary.estimated_max_cost_usd
    usage = Usage(input_tokens=100, output_tokens=10, cached_input_tokens=0, cached_write_input_tokens=0)
    assert (
        estimate_usage_cost(alternate, alternate.model, usage)[0]
        > estimate_usage_cost(primary, primary.model, usage)[0]
    )


@pytest.mark.parametrize(
    ("reads", "writes", "expected_cost", "expected_savings"),
    [
        (0, 0, Decimal("0.00033000"), Decimal("0.00000000")),
        (0, 100, Decimal("0.00038500"), Decimal("-0.00005500")),
        (100, 0, Decimal("0.00012100"), Decimal("0.00020900")),
        (30, 20, Decimal("0.00027830"), Decimal("0.00005170")),
    ],
)
def test_exact_pricing_includes_output_once_and_preserves_cache_write_overhead(
    reads: int, writes: int, expected_cost: Decimal, expected_savings: Decimal
) -> None:
    profile = load_profiles({})["semantic-review"]
    usage = Usage(
        input_tokens=100,
        output_tokens=10,
        reasoning_tokens=8,
        cached_input_tokens=reads,
        cached_write_input_tokens=writes,
    )
    assert estimate_usage_cost(profile, profile.model, usage) == (expected_cost, "exact_categories")
    observed = usage_accounting_observation(profile, profile.model, usage)
    assert observed is not None
    assert observed.estimated_without_cache_usd == Decimal("0.00033000")
    assert observed.estimated_net_savings_usd == expected_savings
    assert observed.savings_basis == "exact_categories"
    assert observed.regional_allowance == Decimal("1.10") and observed.cost_is_invoice is False


def test_incomplete_categories_keep_an_upper_estimate_and_unknown_savings() -> None:
    profile = load_profiles({})["semantic-review"]
    usage = Usage(input_tokens=100, output_tokens=10, cached_input_tokens=30)
    cost, kind = estimate_usage_cost(profile, profile.model, usage)
    assert kind == "conservative_upper_bound" and cost is not None
    observed = usage_accounting_observation(profile, profile.model, usage)
    assert observed is not None and observed.estimated_net_savings_usd is None
    assert observed.savings_basis == "not_measurable" and observed.unknown_reason == "missing_usage"


@pytest.mark.parametrize(("model", "reason"), [(None, "missing_usage"), ("other-model", "model_mismatch")])
def test_missing_model_observation_is_not_mislabeled_as_provider_model_mismatch(model: str | None, reason: str) -> None:
    profile = load_profiles({})["semantic-review"]
    observation = usage_accounting_observation(profile, model, Usage(input_tokens=100, output_tokens=10))
    assert observation is not None and observation.unknown_reason == reason
    assert observation.estimated_without_cache_usd is None and observation.estimated_net_savings_usd is None


def test_impossible_cache_usage_is_unknown_without_rejecting_semantic_output() -> None:
    profile = load_profiles({})["semantic-review"]
    usage = Usage(input_tokens=100, output_tokens=10, cached_input_tokens=80, cached_write_input_tokens=30)
    assert usage.invalid_cache_accounting and usage.ordinary_input_tokens is None
    assert estimate_usage_cost(profile, profile.model, usage) == (None, None)
    observed = usage_accounting_observation(profile, profile.model, usage)
    assert observed is not None and observed.unknown_reason == "invalid_usage"
    assert observed.estimated_without_cache_usd is None and observed.estimated_net_savings_usd is None


def test_impossible_reasoning_subset_is_omitted_without_double_charging_output() -> None:
    profile = load_profiles({})["semantic-review"]
    usage = Usage(
        input_tokens=100, output_tokens=10, reasoning_tokens=11, cached_input_tokens=0, cached_write_input_tokens=0
    )
    assert usage.reasoning_tokens is None and usage.invalid_reasoning_accounting
    assert estimate_usage_cost(profile, profile.model, usage) == (Decimal("0.00033000"), "exact_categories")


@pytest.mark.parametrize("field", ["input_tokens", "output_tokens", "cached_input_tokens", "cached_write_input_tokens"])
@pytest.mark.parametrize("value", [True, -1, 2**53, "1"])
def test_usage_individual_counts_are_strict_bounded_integers(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Usage.model_validate({field: value})


@pytest.mark.parametrize("scope", ["", "../private", "private scope", "sk-private", "x" * 129])
def test_cache_scope_requires_a_bounded_opaque_caller_identity(scope: str) -> None:
    with pytest.raises(ValueError, match="Invalid cache reuse policy"):
        CachePolicy(layout="scoped-reference", scope=scope, data_reuse_allowed=True)
