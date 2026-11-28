"""Safe operations metadata preserves canonical accounting and legacy selection history."""

import json
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from agent_runtime.configuration import estimate_usage_cost, load_profiles, usage_accounting_observation
from agent_runtime.contracts import (
    CacheObservation,
    ErrorCode,
    InputMeasurement,
    InvocationError,
    InvocationMetadata,
    InvocationResult,
    QuotaObservation,
    Usage,
)
from agent_runtime.operations import accounting_metadata, begin_call, finish_call, operations_catalog, run_identity
from agent_runtime.operations_journal import OperationsJournal
from agent_runtime.runtime import ProviderObservation


def test_catalog_versions_configured_admission_without_copying_historical_pass() -> None:
    agent = operations_catalog(load_profiles({}))["agents"][0]
    assert agent["selection_policy_revision"] == "configured-capabilities/v1"
    assert len(agent["profiles"]) == 10
    assert all(profile["execution_eligible"] for profile in agent["profiles"])
    historical = [profile for profile in agent["profiles"] if profile["qualification"]["state"] == "qualified"]
    assert [profile["profile_id"] for profile in historical] == ["semantic-review"]
    assert all(profile["tariff"]["model"] == profile["model"] for profile in agent["profiles"])


def test_paid_failure_keeps_redacted_measurement_quota_and_exact_decimal_accounting(tmp_path: Path) -> None:
    profile = load_profiles({})["semantic-review"]
    usage = Usage(input_tokens=1, output_tokens=0, cached_input_tokens=0, cached_write_input_tokens=1)
    cost, cost_kind = estimate_usage_cost(profile, profile.model, usage)
    accounting = usage_accounting_observation(profile, profile.model, usage)
    private = "private-source-and-cache-scope-sentinel"
    observation = ProviderObservation(
        model=profile.model,
        requests=1,
        usage=usage,
        cache=CacheObservation(
            policy_fingerprint="a" * 64,
            requested_layout="scoped-reference",
            layout_revision="scoped-reference/v1",
            eligibility="eligible",
            scope_hash=sha256(private.encode()).hexdigest(),
            key_hash="b" * 64,
            prefix_tokens=1200,
            suffix_tokens=15,
            estimate_method="o200k_base/offline/v1",
        ),
        input_measurement=InputMeasurement(
            wire_bytes=1600,
            instructions_bytes=400,
            schema_bytes=200,
            input_bytes=600,
            reference_bytes=450,
            estimated_input_tokens=400,
            token_estimate_method="utf8-upper-bound/v1",
        ),
        quota=QuotaObservation(request_limit=100, request_remaining=9, token_limit=10000, retry_after_seconds=2.5),
    )
    result = InvocationResult(
        request_id="case-private",
        agent_id="semantic-judge",
        profile_id=profile.profile_id,
        outcome="error",
        output=None,
        error=InvocationError(code=ErrorCode.INVALID_OUTPUT),
        metadata=InvocationMetadata(
            runtime_revision="0.4.0",
            elapsed_ms=250,
            provider=profile.provider,
            configured_model=profile.model,
            model=profile.model,
            requests=1,
            usage=usage,
            estimated_cost_usd=cost,
            estimated_cost_kind=cost_kind,
            accounting=accounting,
        ),
    )
    journal = OperationsJournal.start(
        str(tmp_path),
        run_identity(profile, origin="evaluation", mode="judge_evidence", planned_cases=1, budget=Decimal("1")),
    )
    assert journal is not None
    identity = begin_call(
        journal,
        mode="judge_evidence",
        request_id="case-private",
        language="uk",
        reserve=profile.estimated_max_cost_usd,
        observation=observation,
    )
    finish_call(journal, identity, result, observation=observation)
    journal.emit("run_finished", status="failed")
    record = next((tmp_path / "runs").glob("*.jsonl")).read_text(encoding="utf-8")
    events = [json.loads(line) for line in record.splitlines()]
    terminal = next(event for event in events if event["kind"] == "call_completed")
    assert terminal["status"] == "failed" and terminal["reason"] == "INVALID_OUTPUT"
    call = terminal["call"]
    assert call["requests"] == 1 and call["usage"]["cached_write_tokens"] == 1
    assert call["cache"] == observation.cache.model_dump(mode="json")
    assert call["input_measurement"] == observation.input_measurement.model_dump(mode="json")
    assert call["quota"] == observation.quota.model_dump(mode="json")
    assert call["accounting"]["estimated_net_savings_usd"] == "-0.00000055"
    assert call["accounting"]["cost_is_invoice"] is False
    assert call["accounting"]["savings_basis"] == "exact_categories"
    assert private not in record
    assert {"raw_headers", "prompt", "input", "output", "reasoning", "cache_scope"}.isdisjoint(call)
    supplementary = accounting_metadata(result, observation=observation)
    assert supplementary["quota"] == call["quota"]
    assert supplementary["accounting"] == call["accounting"]


def test_unobserved_extension_fields_do_not_create_accounting_evidence() -> None:
    result = InvocationResult(
        request_id="no-egress",
        agent_id="semantic-judge",
        profile_id="semantic-review",
        outcome="error",
        output=None,
        error=InvocationError(code=ErrorCode.EGRESS_DISABLED),
        metadata=InvocationMetadata(runtime_revision="0.3.3", elapsed_ms=1),
    )
    assert accounting_metadata(result, observation=ProviderObservation()) == {}
