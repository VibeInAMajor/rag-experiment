"""Run a frozen, bounded calibration through the standalone MAF application."""

import argparse
import asyncio
import json
import os
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import TextIO

from agent_runtime.adapters.prompt_cache import cache_policy_descriptor
from agent_runtime.agents.semantic_judge.agent import AGENT_ID, JUDGE_MODES
from agent_runtime.agents.semantic_judge.contracts import MAX_CONTEXT_FRAGMENTS
from agent_runtime.agents.semantic_judge.instructions import INSTRUCTIONS
from agent_runtime.composition import create_runtime
from agent_runtime.configuration import (
    PRICING_VERSION,
    SEMANTIC_REVIEW_PROFILE,
    ModelProfile,
    RunPolicy,
    load_profiles,
    standard_tariff_rates,
    tariff_fingerprint,
    verified_tariff,
)
from agent_runtime.contracts import (
    MAX_REQUEST_BYTES,
    ErrorCode,
    InvocationMetadata,
    InvocationRequest,
    InvocationResult,
    serialize_invocation_result,
)
from agent_runtime.operations import accounting_metadata, begin_call, call_status, finish_call, run_identity
from agent_runtime.operations_journal import OperationsJournal, operations_directory
from agent_runtime.runtime import AgentApplication, ProviderObservation
from calibration.controls import CASES, DEVELOPMENT_CASES, CalibrationCase
from calibration.scoring import GRADE_PERCENT, OTHER_MODE_PERCENT, SUPPORT_PERCENT, score_case, summarize

_MAX_CASES = 36
_MIN_QUALIFICATION_CASES = 24
_MAX_RESERVED_COST = Decimal("15.00")
_DEADLINE_SECONDS = 420
_STOP_ERRORS = frozenset(
    {ErrorCode.MISSING_CREDENTIALS, ErrorCode.CONFIGURATION_ERROR, ErrorCode.RATE_LIMITED, ErrorCode.CANCELLED}
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibrate the standalone Semantic Judge")
    run = parser.add_mutually_exclusive_group(required=True)
    run.add_argument("--check", action="store_true", help="Validate and fingerprint controls offline")
    run.add_argument("--allow-external", action="store_true", help="Execute the frozen controls against OpenAI")
    parser.add_argument("--development", action="store_true", help="Use the separate development controls")
    parser.add_argument("--report", type=Path, help="Write a new checkpointed JSONL report for a live run")
    args = parser.parse_args(argv)
    if args.allow_external and args.report is None:
        parser.error("--allow-external requires --report")
    if args.check and args.report is not None:
        parser.error("--report is only used for live runs")

    cases = DEVELOPMENT_CASES if args.development else CASES
    # The calibration freezes the same default profile independently of the caller's other runs.
    profiles = load_profiles({})
    profile = profiles[SEMANTIC_REVIEW_PROFILE]
    app = AgentApplication(create_runtime, profiles)
    try:
        manifest = asyncio.run(_preflight(cases, profile=profile, app=app, development=args.development))
    except ValueError as exc:
        _write({"status": "INVALID_CONTROLS", "detail": str(exc)})
        return 1
    if args.check:
        _write({"status": "FROZEN_OFFLINE", **manifest})
        return 0
    try:
        with args.report.open("x", encoding="utf-8", newline="\n") as report:
            _write({"event": "manifest", **manifest}, stream=report)
            journal = OperationsJournal.start(
                operations_directory(os.environ),
                run_identity(
                    profile,
                    origin="calibration",
                    mode="batch",
                    planned_cases=len(cases),
                    budget=_MAX_RESERVED_COST,
                    planned_by_mode=Counter(str(case.input["mode"]) for case in cases),
                ),
            )
            try:
                summary = asyncio.run(
                    _run_live(
                        cases,
                        application=app,
                        report=report,
                        development=args.development,
                        journal=journal,
                        reserve=profile.estimated_max_cost_usd,
                    )
                )
            except KeyboardInterrupt:
                if journal:
                    journal.emit("run_finished", status="cancelled", reason="CANCELLED")
                raise
            except OSError:
                if journal:
                    journal.emit("run_finished", status="interrupted", reason="INTERRUPTED")
                raise
    except FileExistsError:
        _write({"status": "REPORT_EXISTS"})
        return 1
    except OSError:
        _write({"status": "REPORT_IO_ERROR"})
        return 1
    _write(summary)
    accepted = summary["status"] == "PASS" or (
        summary["status"] == "DEVELOPMENT_ONLY" and summary["all_controls_matched"] is True
    )
    return 0 if accepted and summary["stop_reason"] is None else 1


async def _preflight(
    cases: Sequence[CalibrationCase], *, profile: ModelProfile, app: AgentApplication, development: bool
) -> dict[str, object]:
    ids = {case.case_id for case in cases}
    distinct = {case.case_id for case in cases if case.repeat_of is None}
    repeats = [case for case in cases if case.repeat_of is not None]
    if not cases or len(cases) > _MAX_CASES or len(ids) != len(cases):
        raise ValueError("Controls exceed case limits or contain duplicate IDs")
    if any(case.repeat_of not in distinct for case in repeats):
        raise ValueError("A repeat must refer to a distinct control")
    if not development and (
        len(distinct) < _MIN_QUALIFICATION_CASES
        or {str(case.input.get("language")) for case in repeats} != {"en", "ru", "uk"}
    ):
        raise ValueError("Qualification requires 24 distinct controls and repeats in EN, RU and UK")
    reserved = profile.estimated_max_cost_usd * len(cases)
    if reserved > _MAX_RESERVED_COST:
        raise ValueError("Calibrating all cases would exceed the estimated run budget")
    for case in cases:
        request = _request(case)
        if len(request.model_dump_json().encode("utf-8")) > MAX_REQUEST_BYTES:
            raise ValueError(f"{case.case_id}: request exceeds the CLI envelope cap")
        offline = await app.invoke(request, policy=RunPolicy(), environ={})
        if offline.error is None or offline.error.code != ErrorCode.EGRESS_DISABLED:
            detail = offline.error.code.value if offline.error else "unexpected admission"
            raise ValueError(f"{case.case_id}: {detail}")

    manifest: dict[str, object] = {
        "phase": "development" if development else "qualification",
        "control_manifest_sha256": _fingerprint([asdict(case) for case in cases]),
        "case_count": len(cases),
        "distinct_cases": len(distinct),
        "repeat_count": len(repeats),
        "mode_counts": dict(Counter(str(case.input["mode"]) for case in cases)),
        "profile_id": profile.profile_id,
        "provider": profile.provider,
        "configured_model": profile.model,
        "reasoning_effort": profile.reasoning_effort,
        "runtime_revision": version("rag-maf-agent-runtime"),
        "pricing_version": PRICING_VERSION,
        "tariff_fingerprint": tariff_fingerprint(profile),
        "tariff_rates": standard_tariff_rates(model=profile.model, provider=profile.provider),
        "regional_allowance": str(tariff.regional_allowance) if (tariff := verified_tariff(profile)) else None,
        "result_schema_version": 2,
        "accounting_policy_revision": "usage-accounting/v2",
        "cache_policy": {
            **cache_policy_descriptor(),
            "requested_layout": "auto",
            "scope_supplied": False,
            "data_reuse_allowed": False,
        },
        "cache_policy_sha256": _fingerprint(cache_policy_descriptor()),
        "request_limit": len(cases),
        "concurrency": 1,
        "retries": 0,
        "deadline_seconds": _DEADLINE_SECONDS,
        "estimated_max_cost_usd": str(reserved),
        "per_request_reserve_usd": str(profile.estimated_max_cost_usd),
        "budget_ceiling_usd": str(_MAX_RESERVED_COST),
        "limits": {
            "cli_request_bytes": MAX_REQUEST_BYTES,
            "judge_context_fragments": MAX_CONTEXT_FRAGMENTS,
            "estimated_input_tokens": profile.max_input_tokens,
            "output_tokens": profile.max_output_tokens,
            "provider_response_bytes": profile.max_response_bytes,
            "provider_timeout_seconds": profile.timeout_seconds,
        },
        "gates": {
            "grade_percent": GRADE_PERCENT,
            "binary_support_percent": SUPPORT_PERCENT,
            "other_mode_percent": OTHER_MODE_PERCENT,
            "critical_percent": 100,
            "unknown_percent": 100,
            "repeat_percent": 100,
            "allow_operational_errors": False,
            "allow_false_complete_scope": False,
        },
        "modes": {
            mode: {
                "prompt_revision": definition.prompt_revision,
                "prompt_sha256": INSTRUCTIONS[mode].sha256,
                "output_schema_revision": definition.output_schema_revision,
                "input_schema_sha256": _fingerprint(definition.input_schema.model_json_schema()),
                "output_schema_sha256": _fingerprint(definition.output_schema.model_json_schema()),
            }
            for mode, definition in JUDGE_MODES.items()
        },
    }
    return {**manifest, "calibration_sha256": _fingerprint(manifest)}


async def _run_live(
    cases: Sequence[CalibrationCase],
    *,
    application: AgentApplication,
    report: TextIO,
    development: bool,
    journal: OperationsJournal | None = None,
    reserve: Decimal | None = None,
) -> dict[str, object]:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _DEADLINE_SECONDS
    results: list[InvocationResult] = []
    stop_reason = None
    terminal_status = "completed"
    terminal_reason: ErrorCode | str | None = None
    for case in cases:
        if loop.time() >= deadline:
            stop_reason = "RUN_DEADLINE"
            terminal_status, terminal_reason = "interrupted", ErrorCode.TIMEOUT
            break
        observation = ProviderObservation()
        mode = str(case.input["mode"])
        call = (
            begin_call(
                journal,
                mode=mode,
                request_id=case.case_id,
                language=case.input.get("language"),
                reserve=reserve,
                observation=observation,
            )
            if journal and reserve is not None
            else None
        )
        try:
            async with asyncio.timeout_at(deadline):
                result = await application.invoke(
                    _request(case),
                    policy=RunPolicy(allow_external=True, data_classification=case.classification),
                    environ=os.environ,
                    observation=observation,
                )
        except TimeoutError:
            stop_reason = "RUN_DEADLINE"
            terminal_status, terminal_reason = "interrupted", ErrorCode.TIMEOUT
            break
        if journal and call:
            finish_call(journal, call, result, observation=observation, expected_no_answer=_expected_no_answer(case))
        results.append(result)
        score = score_case(case, result)
        record = json.loads(serialize_invocation_result(result, schema_version=2))
        record["metadata"]["correlation_id"] = "[redacted]" if result.metadata.correlation_id else None
        _write(
            {
                "event": "case",
                "case_id": case.case_id,
                "classification": case.classification,
                "critical": case.critical,
                "repeat_of": case.repeat_of,
                "provenance": case.provenance,
                "mode": case.input["mode"],
                "language": case.input["language"],
                "failure_stage": observation.failure_stage,
                "failure_reason": observation.failure_reason,
                "failure_field": observation.failure_field,
                "usage_accounting": accounting_metadata(result, observation=observation) or None,
                "expected": case.expected,
                "checks": {
                    "passed": score.passed,
                    "fields": score.fields,
                    "facts": score.facts,
                    "quotes": score.quotes,
                    "required_facts": score.required_facts,
                    "answer_support": score.answer_support,
                },
                "result": record,
            },
            stream=report,
        )
        if result.error is not None and result.error.code in _STOP_ERRORS:
            stop_reason = result.error.code.value
            terminal_status, terminal_reason = call_status(result.error.code), result.error.code
            break
        if result.metadata.requests and result.metadata.model not in {None, result.metadata.configured_model}:
            stop_reason = "UNEXPECTED_PROVIDER_MODEL"
            terminal_status, terminal_reason = "failed", "MODEL_MISMATCH"
            break

    if journal:
        journal.emit("stage_changed", stage="finalizing", mode="scoring")
    scores = [score_case(case, results[index] if index < len(results) else None) for index, case in enumerate(cases)]
    summary = summarize(scores, development=development)
    if stop_reason is not None and summary["status"] == "PASS":
        summary["status"] = "NO_GO"
    costs = [result.metadata.estimated_cost_usd for result in results if result.metadata.requests]
    reported_costs = [cost for cost in costs if cost is not None]
    summary_record: dict[str, object] = {
        "event": "summary",
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "stop_reason": stop_reason,
        "provider_requests": sum(result.metadata.requests for result in results),
        "provider_retries": sum(result.metadata.retries for result in results),
        "provider_models": sorted({result.metadata.model for result in results if result.metadata.model is not None}),
        "estimated_cost_usd_with_complete_usage": (
            str(sum(reported_costs, start=Decimal(0))) if costs and len(reported_costs) == len(costs) else None
        ),
        "cache_efficiency": _cache_efficiency(results),
        **summary,
    }
    _write(summary_record, stream=report)
    if journal:
        if summary["status"] == "NO_GO" and terminal_status == "completed":
            terminal_status = "failed"
        journal.emit("run_finished", stage="finalizing", status=terminal_status, reason=terminal_reason)
    return summary_record


def _cache_efficiency(results: Sequence[InvocationResult]) -> dict[str, object]:
    """Describe reported coverage over all physical calls, including paid failures and unknown usage."""
    physical = [result.metadata for result in results if result.metadata.requests == 1]
    grouped: dict[str, list[InvocationMetadata]] = {}
    for metadata in physical:
        name, separator, revision = (metadata.prompt_revision or "").partition("/")
        mode = name if separator and name in JUDGE_MODES and revision.isascii() and revision.isdecimal() else "unknown"
        grouped.setdefault(mode, []).append(metadata)
    return {
        **_summarize_cache_calls(physical),
        "by_mode": {mode: _summarize_cache_calls(records) for mode, records in sorted(grouped.items())},
    }


def _summarize_cache_calls(physical: Sequence[InvocationMetadata]) -> dict[str, object]:
    usage_keys = (
        "input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "cached_input_tokens",
        "cached_write_input_tokens",
        "ordinary_input_tokens",
    )
    totals: dict[str, object] = {}
    for key in usage_keys:
        values = [
            value
            for metadata in physical
            if (usage := metadata.usage) is not None
            and not (
                usage.invalid_cache_accounting
                and key in {"cached_input_tokens", "cached_write_input_tokens", "ordinary_input_tokens"}
            )
            and (value := getattr(usage, key)) is not None
        ]
        totals[key] = {
            "observed_calls": len(values),
            "total_calls": len(physical),
            "tokens": sum(values) if values else None,
        }
    reads = [
        metadata.usage
        for metadata in physical
        if metadata.usage is not None
        and not metadata.usage.invalid_cache_accounting
        and metadata.usage.cached_input_tokens is not None
    ]
    eligible = [
        metadata for metadata in physical if metadata.cache is not None and metadata.cache.eligibility == "eligible"
    ]
    eligible_reads = [
        metadata.usage
        for metadata in eligible
        if metadata.usage is not None
        and not metadata.usage.invalid_cache_accounting
        and metadata.usage.cached_input_tokens is not None
    ]
    paired = [usage for usage in reads if usage.input_tokens is not None]
    paired_input = sum(usage.input_tokens or 0 for usage in paired)
    savings = [
        metadata.accounting.estimated_net_savings_usd
        for metadata in physical
        if metadata.accounting is not None and metadata.accounting.estimated_net_savings_usd is not None
    ]
    costs = [metadata.estimated_cost_usd for metadata in physical if metadata.estimated_cost_usd is not None]
    return {
        "schema_version": "cache-efficiency/v1",
        "physical_calls": len(physical),
        "usage": totals,
        "cache_read_observed_calls": len(reads),
        "cache_hit_calls": sum(bool(usage.cached_input_tokens) for usage in reads),
        "cache_hit_share": sum(bool(usage.cached_input_tokens) for usage in reads) / len(reads) if reads else None,
        "cache_hit_share_scope": "all_observed_physical_calls",
        "eligible_calls": len(eligible),
        "eligible_read_observed_calls": len(eligible_reads),
        "eligible_hit_calls": sum(bool(usage.cached_input_tokens) for usage in eligible_reads),
        "eligible_hit_share": sum(bool(usage.cached_input_tokens) for usage in eligible_reads) / len(eligible_reads)
        if eligible_reads
        else None,
        "eligible_read_positive_calls": sum(bool(usage.cached_input_tokens) for usage in eligible_reads),
        "eligible_read_zero_calls": sum(usage.cached_input_tokens == 0 for usage in eligible_reads),
        "eligible_cold_write_observed_calls": sum(
            usage.cached_input_tokens == 0
            and usage.cached_write_input_tokens is not None
            and usage.cached_write_input_tokens > 0
            for usage in eligible_reads
        ),
        "eligible_warm_read_observed_calls": sum(bool(usage.cached_input_tokens) for usage in eligible_reads),
        "cache_read_share": sum(usage.cached_input_tokens or 0 for usage in paired) / paired_input
        if paired_input
        else None,
        "cache_read_share_observed_calls": len(paired),
        "estimated_cost_usd": str(sum(costs, start=Decimal(0))) if costs else None,
        "cost_observed_calls": len(costs),
        "cost_unknown_calls": len(physical) - len(costs),
        "exact_category_calls": sum(metadata.estimated_cost_kind == "exact_categories" for metadata in physical),
        "upper_estimate_calls": sum(
            metadata.estimated_cost_kind == "conservative_upper_bound" for metadata in physical
        ),
        "estimated_net_savings_usd": str(sum(savings, start=Decimal(0))) if savings else None,
        "savings_observed_calls": len(savings),
        "savings_unknown_calls": len(physical) - len(savings),
        "cost_is_invoice": False,
        "invocation_elapsed_ms": sum(metadata.elapsed_ms for metadata in physical),
        "effectiveness_status": "OBSERVED_PROVIDER_USAGE" if reads else "NOT_OBSERVED",
    }


def _expected_no_answer(case: CalibrationCase) -> bool | None:
    fields = case.expected.get("fields")
    if isinstance(fields, dict) and (
        fields.get("abstention") == ["appropriate"]
        or fields.get("answerability") in (["not_found_in_complete_eligible_scope"], ["not_found_in_supplied_excerpt"])
    ):
        return True
    return None


def _request(case: CalibrationCase) -> InvocationRequest:
    return InvocationRequest(
        schema_version=1,
        request_id=case.case_id,
        agent_id=AGENT_ID,
        profile_id=SEMANTIC_REVIEW_PROFILE,
        input=case.input,
    )


def _fingerprint(data: object) -> str:
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _write(record: dict[str, object], *, stream: TextIO | None = None) -> None:
    serialized = json.dumps(record, ensure_ascii=True, separators=(",", ":"))
    if stream is None:
        print(serialized)
    else:
        stream.write(serialized + "\n")
        stream.flush()
