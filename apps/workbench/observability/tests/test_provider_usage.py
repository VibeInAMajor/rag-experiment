"""Physical generation reuses canonical financial normalization and retains no private call identifiers."""

import json
from dataclasses import asdict

import pytest
from pydantic import ValidationError

from apps.workbench.contracts.schemas import AgentAccountingObservation, AgentCall, AgentUsage
from apps.workbench.observability.provider_usage import ProviderUsageObservation


def _call() -> AgentCall:
    return AgentCall(
        call_id="private-call",
        case_id="private-case",
        actual_model="private-model",
        requests=1,
        provider_request_id="private-response",
        estimated_cost_usd="0.01",
        estimated_cost_kind="exact_categories",
        usage=AgentUsage(
            input_tokens=10,
            ordinary_input_tokens=6,
            cached_read_tokens=4,
            cached_write_tokens=0,
            output_tokens=3,
            reasoning_tokens=2,
            total_tokens=13,
        ),
    )


def test_usage_projection_preserves_actual_categories_and_cost_but_no_raw_call_identity() -> None:
    """The retained dataclass is JSON-safe before export, including every original provider category."""
    observation = ProviderUsageObservation(call=_call(), requested_model="private-model")
    fields = dict(observation.attributes)
    assert fields["usage_input_tokens"] == 10 and fields["usage_cached_read_tokens"] == 4
    assert fields["usage_output_tokens"] == 3 and fields["usage_reasoning_tokens"] == 2
    assert fields["estimated_cost_usd"] == "0.01"
    assert "private" not in json.dumps(asdict(observation))


def test_model_mismatch_and_unavailable_usage_do_not_become_known_generation_charges() -> None:
    """The same canonical normalization used by Spend drops contradicted or unknown charges."""
    mismatch = ProviderUsageObservation(call=_call(), requested_model="another-model")
    assert dict(mismatch.attributes)["estimated_cost_usd"] is None
    unknown = _call().model_copy(update={"usage": None, "estimated_cost_usd": None})
    fields = dict(ProviderUsageObservation(call=unknown, requested_model="private-model").attributes)
    assert fields["estimated_cost_usd"] is None
    assert "usage_input_tokens" not in fields


def test_inconsistent_supplementary_savings_are_rejected_without_a_second_price_calculation() -> None:
    """A separately supplied contradictory saving cannot override the original known charge."""
    accounting = AgentAccountingObservation(
        tariff_fingerprint="a" * 64,
        pricing_version="private-tariff",
        regional_allowance="1",
        estimated_without_cache_usd="0.02",
        estimated_net_savings_usd="0.02",
        savings_basis="exact_categories",
    )
    call = _call().model_copy(update={"accounting": accounting})
    fields = dict(ProviderUsageObservation(call=call, requested_model="private-model").attributes)
    assert fields["estimated_cost_usd"] == "0.01"
    assert fields["accounting_rejection"] == "inconsistent_savings"
    assert "accounting_estimated_net_savings_usd" not in fields
    assert "private" not in json.dumps(fields)


def test_replay_is_not_a_new_physical_provider_generation() -> None:
    """Zero-call checkpoints cannot acquire a physical usage observation."""
    with pytest.raises(ValueError, match="PHYSICAL_PROVIDER_CALL_REQUIRED"):
        ProviderUsageObservation(call=_call().model_copy(update={"requests": 0}), requested_model="private-model")


def test_unvalidated_model_copy_cannot_smuggle_raw_text_into_recorded_money() -> None:
    """Revalidate copied DTO fields before retaining ordinary operational metadata."""
    with pytest.raises(ValidationError):
        ProviderUsageObservation(
            call=_call().model_copy(update={"estimated_cost_usd": "private-source-text"}),
            requested_model="private-model",
        )
