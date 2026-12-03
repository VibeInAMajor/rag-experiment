import asyncio
import json
import os
import subprocess
import sys
from dataclasses import replace
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from agent_runtime.configuration import (
    SEMANTIC_REVIEW_PROFILE,
    estimate_usage_cost,
    load_profiles,
    usage_accounting_observation,
)
from agent_runtime.contracts import (
    CacheObservation,
    ErrorCode,
    InvocationError,
    InvocationMetadata,
    InvocationResult,
    Usage,
)
from agent_runtime.runtime import AgentApplication, AgentRuntime
from calibration.controls import CASES, DEVELOPMENT_CASES
from calibration.run import _cache_efficiency, _preflight, _run_live

_APP = Path(__file__).resolve().parents[1]


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment.pop("OPENAI_API_KEY", None)
    environment["WORKBENCH_AGENT_OPERATIONS_DIR"] = ""
    return subprocess.run(
        [sys.executable, "-m", "calibration", *args],
        cwd=_APP,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )


def test_frozen_full_controls_fit_explicit_legacy_profile_without_raising_calibration_budget() -> None:
    profiles = load_profiles({})
    profile = replace(profiles[SEMANTIC_REVIEW_PROFILE], max_input_tokens=32_768)
    profiles[profile.profile_id] = profile
    app = AgentApplication(lambda: pytest.fail("Offline preflight constructed a provider"), profiles)
    manifest = asyncio.run(_preflight(CASES, profile=profile, app=app, development=False))
    assert manifest["distinct_cases"] >= 24
    assert manifest["repeat_count"] >= 3
    assert manifest["case_count"] == manifest["request_limit"]
    assert set(manifest["modes"]) == {"derive_reference", "judge_evidence", "judge_context", "judge_answer"}
    assert manifest["configured_model"] == "gpt-6.1-sol"
    assert manifest["concurrency"] == 1
    assert manifest["retries"] == 0
    assert manifest["case_count"] == 32
    assert manifest["control_manifest_sha256"] == "caa72c9408c4ab4a2066671524be825824addebbc5491b94fead1597c4b606cf"
    assert manifest["limits"]["cli_request_bytes"] == 262_144
    assert manifest["limits"]["judge_context_fragments"] == 12
    assert manifest["limits"]["estimated_input_tokens"] == 32_768
    assert manifest["limits"]["output_tokens"] == 32_000
    assert manifest["limits"]["provider_timeout_seconds"] == 90
    assert manifest["estimated_max_cost_usd"] == "14.147584"
    assert manifest["per_request_reserve_usd"] == "0.442112"
    assert manifest["budget_ceiling_usd"] == "15.00"
    assert len(manifest["calibration_sha256"]) == 64
    assert manifest["cache_policy"]["minimum_visible_prefix_tokens"] == 1024
    assert manifest["cache_policy"]["requested_layout"] == "auto"
    assert manifest["cache_policy"]["data_reuse_allowed"] is False
    assert len(manifest["cache_policy_sha256"]) == len(manifest["tariff_fingerprint"]) == 64
    assert manifest["result_schema_version"] == 2
    assert manifest["accounting_policy_revision"] == "usage-accounting/v2"


def test_sol_profiles_share_runtime_limits_with_distinct_model_ids() -> None:
    profiles = load_profiles({})
    primary = profiles[SEMANTIC_REVIEW_PROFILE]
    alternate = profiles["semantic-review-6.2"]
    assert (primary.model, alternate.model) == ("gpt-6.1-sol", "gpt-6.2-sol")
    assert replace(alternate, profile_id=primary.profile_id, model=primary.model) == primary
    assert primary.max_input_tokens == 196_608
    assert primary.max_output_tokens == 32_000
    assert str(primary.estimated_max_cost_usd) == str(alternate.estimated_max_cost_usd) == "0.892672"


def test_expanded_runtime_does_not_increase_full_calibration_budget() -> None:
    process = _run("--check")
    assert process.returncode == 1
    assert json.loads(process.stdout) == {
        "status": "INVALID_CONTROLS",
        "detail": "Calibrating all cases would exceed the estimated run budget",
    }


def test_development_manifest_exports_current_identity_without_external_access() -> None:
    process = _run("--check", "--development")
    assert process.returncode == 0, process.stderr
    manifest = json.loads(process.stdout)
    assert manifest["status"] == "FROZEN_OFFLINE" and manifest["phase"] == "development"
    assert manifest["case_count"] == 10 and manifest["per_request_reserve_usd"] == "0.892672"
    assert manifest["estimated_max_cost_usd"] == "8.926720"
    assert manifest["budget_ceiling_usd"] == "15.00"
    assert manifest["limits"] == {
        "cli_request_bytes": 262_144,
        "judge_context_fragments": 12,
        "estimated_input_tokens": 196_608,
        "output_tokens": 32_000,
        "provider_response_bytes": 1_048_576,
        "provider_timeout_seconds": 90,
    }


def test_calibration_requires_explicit_mode() -> None:
    process = _run()
    assert process.returncode == 2
    assert process.stdout == ""


def test_missing_key_checkpoints_blocker_without_calling_provider(tmp_path: Path) -> None:
    report = tmp_path / "live-report.jsonl"
    process = _run("--allow-external", "--development", "--report", str(report))

    assert process.returncode == 1, process.stderr
    manifest, case, summary = [json.loads(line) for line in report.read_text(encoding="utf-8").splitlines()]
    assert manifest["event"] == "manifest"
    assert case["event"] == "case"
    assert case["result"]["error"]["code"] == "MISSING_CREDENTIALS"
    assert summary["status"] == "DEVELOPMENT_ONLY"
    assert summary["stop_reason"] == "MISSING_CREDENTIALS"
    assert summary["all_controls_matched"] is False
    assert summary["provider_requests"] == 0
    assert summary["unexecuted"] == manifest["case_count"] - 1
    assert summary["estimated_cost_usd_with_complete_usage"] is None


def test_existing_report_is_preserved(tmp_path: Path) -> None:
    report = tmp_path / "live-report.jsonl"
    report.write_text("saved results", encoding="utf-8")
    process = _run("--allow-external", "--development", "--report", str(report))

    assert process.returncode == 1, process.stderr
    assert json.loads(process.stdout) == {"status": "REPORT_EXISTS"}
    assert report.read_text(encoding="utf-8") == "saved results"


@pytest.mark.parametrize(
    ("unexpected_field", "stage", "reason"),
    [(False, "evidence_validation", "quote_not_found"), (True, "output_schema", "schema_extra_forbidden")],
)
def test_rejected_verdict_checkpoint_records_rule_without_response_text(
    monkeypatch: pytest.MonkeyPatch, unexpected_field: bool, stage: str, reason: str
) -> None:
    case = next(case for case in DEVELOPMENT_CASES if case.case_id == "dev-reference-sensor-model")
    rejected_text = "injected rejected content"
    port = AsyncMock(spec=AgentRuntime)
    reply = {
        "mode": "derive_reference",
        "rationale": rejected_text,
        "answerability": "answerable",
        "reference_answer": "P-37",
        "constraints": [],
        "facts": [
            {
                "id": "model",
                "statement": "Model P-37",
                "required": True,
                "quotes": [{"source_id": "equipment-card", "start": None, "end": None, "text": rejected_text}],
            }
        ],
        "coverage_gaps": [],
    }
    if unexpected_field:
        reply[rejected_text] = "extra value"
    port.invoke.return_value = json.dumps(reply)
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")
    application = AgentApplication(lambda: port, load_profiles({}))
    stream = StringIO()

    asyncio.run(_run_live([case], application=application, report=stream, development=True))

    row = json.loads(stream.getvalue().splitlines()[0])
    assert row["failure_stage"] == stage
    assert row["failure_reason"] == reason
    assert row["failure_field"] is None
    assert row["result"]["error"]["code"] == "INVALID_OUTPUT"
    assert row["result"]["output"] is None
    assert rejected_text not in stream.getvalue()


@pytest.mark.parametrize("revision", ["judge_evidence/3", "judge_evidence/4", "judge_evidence/5"])
def test_cache_summary_retains_historical_mode_identity_without_repricing(revision: str) -> None:
    result = _accounted_result(reads=0, writes=0, prompt_revision=revision)

    summary = _cache_efficiency([result])

    assert summary["by_mode"]["judge_evidence"]["physical_calls"] == 1
    assert Decimal(str(summary["estimated_cost_usd"])) == result.metadata.estimated_cost_usd


def _accounted_result(
    *,
    reads: int | None,
    writes: int | None,
    eligibility: str = "eligible",
    requests: int = 1,
    failed: bool = False,
    unknown_usage: bool = False,
    prompt_revision: str = "judge_evidence/4",
) -> InvocationResult:
    profile = load_profiles({})[SEMANTIC_REVIEW_PROFILE]
    usage = (
        None
        if unknown_usage
        else Usage(input_tokens=100, output_tokens=10, cached_input_tokens=reads, cached_write_input_tokens=writes)
    )
    cost, kind = estimate_usage_cost(profile, profile.model, usage)
    return InvocationResult(
        request_id="offline-accounting",
        agent_id="semantic-judge",
        profile_id=profile.profile_id,
        outcome="error" if failed else "ok",
        output=None if failed else {"mode": "judge_evidence"},
        error=InvocationError(code=ErrorCode.INVALID_OUTPUT) if failed else None,
        metadata=InvocationMetadata(
            runtime_revision="offline",
            elapsed_ms=10,
            requests=requests,
            model=profile.model,
            configured_model=profile.model,
            prompt_revision=prompt_revision,
            usage=usage,
            estimated_cost_usd=cost,
            estimated_cost_kind=kind,
            cache=CacheObservation.model_validate(
                {
                    "policy_fingerprint": "a" * 64,
                    "layout_revision": "scoped-reference/v1" if eligibility == "eligible" else "no-breakpoint/v1",
                    "eligibility": eligibility,
                }
            ),
            accounting=usage_accounting_observation(profile, profile.model, usage),
        ),
    )


def test_cache_summary_counts_paid_failures_unknowns_and_only_eligible_hits() -> None:
    results = [
        _accounted_result(reads=0, writes=100),
        _accounted_result(reads=100, writes=0, failed=True),
        _accounted_result(reads=None, writes=None, unknown_usage=True),
        _accounted_result(reads=0, writes=0, eligibility="disabled", prompt_revision="judge_context/1"),
        _accounted_result(reads=100, writes=0, requests=0),
    ]
    summary = _cache_efficiency(results)
    assert summary["physical_calls"] == 4
    assert summary["eligible_calls"] == 3 and summary["eligible_read_observed_calls"] == 2
    assert summary["eligible_hit_calls"] == 1 and summary["eligible_hit_share"] == 0.5
    assert summary["eligible_cold_write_observed_calls"] == 1
    assert summary["eligible_warm_read_observed_calls"] == 1
    assert summary["eligible_read_zero_calls"] == 1
    assert summary["cost_observed_calls"] == summary["savings_observed_calls"] == 3
    assert summary["cost_unknown_calls"] == summary["savings_unknown_calls"] == 1
    assert Decimal(str(summary["estimated_net_savings_usd"])) == Decimal("0.00015400")
    assert summary["invocation_elapsed_ms"] == 40
    modes = summary["by_mode"]
    assert isinstance(modes, dict)
    assert modes["judge_evidence"]["physical_calls"] == 3
    assert modes["judge_context"]["physical_calls"] == 1


def test_cache_summary_does_not_call_unobserved_or_ineligible_requests_cold() -> None:
    result = _accounted_result(reads=0, writes=None, eligibility="disabled", prompt_revision="private-mode-marker")
    summary = _cache_efficiency([result])
    assert summary["eligible_hit_share"] is None
    assert summary["eligible_cold_write_observed_calls"] == summary["eligible_warm_read_observed_calls"] == 0
    assert summary["estimated_net_savings_usd"] is None and summary["savings_unknown_calls"] == 1
    assert "private-mode-marker" not in json.dumps(summary)


def test_cache_efficiency_without_calls_has_no_invented_zero_cost_or_hit_rate() -> None:
    summary = _cache_efficiency([])
    assert summary["physical_calls"] == 0
    assert summary["effectiveness_status"] == "NOT_OBSERVED"
    assert summary["cache_hit_share"] is None and summary["eligible_hit_share"] is None
    assert summary["estimated_cost_usd"] is None and summary["estimated_net_savings_usd"] is None
