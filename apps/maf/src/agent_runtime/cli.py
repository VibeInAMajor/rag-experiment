"""Single-invocation UTF-8 JSON transport for the installed application."""

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

from agent_runtime.agents.semantic_judge.agent import AGENT_ID, JUDGE_MODES
from agent_runtime.agents.structured_smoke import SMOKE_EXPECTED_OUTPUT, SMOKE_REQUEST
from agent_runtime.composition import create_runtime
from agent_runtime.configuration import RunPolicy, load_profiles
from agent_runtime.contracts import (
    MAX_REQUEST_BYTES,
    ErrorCode,
    InvocationError,
    InvocationRequest,
    decode_json,
    serialize_invocation_result,
)
from agent_runtime.operations import (
    accounting_metadata,
    begin_call,
    call_status,
    finish_call,
    operations_catalog,
    resolve_operations_selection,
    run_identity,
)
from agent_runtime.operations_journal import OperationsJournal, operations_directory, publish_operations_catalog
from agent_runtime.rejected_outputs import RejectedOutputStore
from agent_runtime.runtime import AgentApplication, ProviderObservation, RuntimeFailure, local_error

_DIAGNOSTICS_ENV = "MAF_OPERATIONS_DIAGNOSTICS"


def main(argv: Sequence[str] | None = None) -> int:
    """Read one request, write one result, and return the corresponding exit code."""
    parser = argparse.ArgumentParser(description="Run one standalone agent invocation")
    parser.add_argument("--allow-external", action="store_true", help="Permit one direct OpenAI request")
    parser.add_argument("--data-classification", choices=("synthetic", "public"))
    parser.add_argument("--max-cost-usd", type=_decimal, default=RunPolicy().max_cost_usd)
    parser.add_argument("--smoke", action="store_true", help="Run the built-in synthetic marker fixture")
    parser.add_argument("--operations-catalog", action="store_true", help="Print the local operator metadata catalog")
    parser.add_argument("--operations-catalog-to", type=Path, help="Publish the catalog to a local journal")
    parser.add_argument("--use-operations-selection", action="store_true", help="Bind a profile-less Judge request")
    parser.add_argument("--record-operations", action="store_true", help="Record this standalone Judge invocation")
    parser.add_argument("--result-schema-version", type=int, choices=(1, 2), default=1)
    parser.add_argument("--cache-layout", choices=("auto", "static", "disabled", "scoped-reference"), default="auto")
    parser.add_argument("--cache-scope", help="Opaque isolation scope for explicitly reusable public or synthetic data")
    parser.add_argument(
        "--rejected-output-dir", type=Path, help="Opt in to private bounded rejected-response retention"
    )
    parser.add_argument(
        "--replay-rejected-output", type=Path, help="Revalidate a retained response offline with stdin request"
    )
    parser.add_argument(
        "--allow-cache-data-reuse",
        action="store_true",
        help="Permit scoped public/synthetic prefix retention for 30 minutes",
    )
    args = parser.parse_args(argv)
    if args.operations_catalog or args.operations_catalog_to is not None:
        if (
            args.allow_external
            or args.smoke
            or args.use_operations_selection
            or args.record_operations
            or args.rejected_output_dir is not None
            or args.replay_rejected_output is not None
        ):
            parser.error("--operations-catalog must be used on its own")
        try:
            catalog = operations_catalog(load_profiles(os.environ))
            payload = json.dumps(catalog, separators=(",", ":")).encode("utf-8") + b"\n"
            if args.operations_catalog_to is not None:
                publish_operations_catalog(args.operations_catalog_to, payload)
        except (OSError, ValueError):
            parser.error("Cannot resolve the agent operations catalog")
        if args.operations_catalog:
            sys.stdout.buffer.write(payload)
        return 0
    if args.replay_rejected_output is not None:
        if (
            args.allow_external
            or args.smoke
            or args.use_operations_selection
            or args.record_operations
            or args.rejected_output_dir is not None
        ):
            parser.error("Offline replay cannot be combined with invocation or capture options")
        try:
            application = AgentApplication(create_runtime, load_profiles(os.environ))
            replay = application.replay_rejected_output(_read_request(), artifact=args.replay_rejected_output)
        except (OSError, ValueError, RecursionError, RuntimeFailure):
            replay = {
                "schema_version": 1,
                "kind": "rejected-output-replay",
                "validation": "unavailable",
                "error_code": "REPLAY_BINDING_OR_ARTIFACT_INVALID",
                "physical_requests": 0,
                "admitted_as_judgment": False,
            }
        except Exception:
            replay = {
                "schema_version": 1,
                "kind": "rejected-output-replay",
                "validation": "unavailable",
                "error_code": "REPLAY_VALIDATION_UNAVAILABLE",
                "physical_requests": 0,
                "admitted_as_judgment": False,
            }
        sys.stdout.buffer.write(json.dumps(replay, separators=(",", ":")).encode() + b"\n")
        return 1 if replay["validation"] == "unavailable" else 0
    if args.smoke and (args.use_operations_selection or args.record_operations):
        parser.error("The marker smoke is independent of Semantic Judge operations")
    request = None
    journal = None
    call = None
    observation = ProviderObservation()
    selection = None
    profile_id = None
    rejected_outputs = None
    try:
        try:
            profiles = None
            if args.use_operations_selection:
                profiles = load_profiles(os.environ)
                profile_id, selection = resolve_operations_selection(operations_directory(os.environ), profiles)
        except (ValueError, OSError, RecursionError):
            result = local_error(ErrorCode.CONFIGURATION_ERROR)
        else:
            try:
                request = SMOKE_REQUEST if args.smoke else _read_request(profile_id=profile_id)
            except (ValueError, RecursionError, OSError):
                result = local_error(ErrorCode.INVALID_INPUT)
            else:
                if profiles is None:
                    profiles = load_profiles(os.environ)
                if args.rejected_output_dir is not None:
                    rejected_outputs = RejectedOutputStore(args.rejected_output_dir)
                policy = RunPolicy(
                    allow_external=args.allow_external,
                    data_classification="synthetic" if args.smoke else args.data_classification,
                    max_cost_usd=args.max_cost_usd,
                    cache_layout=args.cache_layout,
                    cache_scope=args.cache_scope,
                    cache_data_reuse_allowed=args.allow_cache_data_reuse,
                )
                profile = profiles.get(request.profile_id)
                mode = request.input.get("mode")
                if (
                    (args.record_operations or args.use_operations_selection)
                    and request.agent_id == AGENT_ID
                    and profile is not None
                    and isinstance(mode, str)
                    and mode in JUDGE_MODES
                    and policy.max_cost_usd.is_finite()
                    and policy.max_cost_usd >= 0
                ):
                    journal = OperationsJournal.start(
                        operations_directory(os.environ),
                        run_identity(
                            profile,
                            origin="evaluation",
                            mode=mode,
                            planned_cases=1,
                            budget=policy.max_cost_usd,
                            planned_by_mode={mode: 1},
                            selection_revision=selection,
                        ),
                    )
                    if journal:
                        call = begin_call(
                            journal,
                            mode=mode,
                            request_id=request.request_id,
                            language=request.input.get("language"),
                            reserve=profile.estimated_max_cost_usd,
                            observation=observation,
                        )
                application = AgentApplication(create_runtime, profiles)
                result = asyncio.run(
                    application.invoke(
                        request,
                        policy=policy,
                        environ=os.environ,
                        observation=observation,
                        rejected_outputs=rejected_outputs,
                    )
                )
    except (ValueError, OSError):
        result = local_error(ErrorCode.CONFIGURATION_ERROR, request)
    except KeyboardInterrupt:
        result = local_error(ErrorCode.CANCELLED, request)

    if journal and call:
        finish_call(journal, call, result, observation=observation)
        code = result.error.code if result.error else None
        journal.emit("run_finished", stage="finalizing", status=call_status(code), reason=code)
    if request is not None and request.agent_id == AGENT_ID and os.environ.get(_DIAGNOSTICS_ENV) == "1":
        diagnostic = observation.diagnostic_metadata(succeeded=result.error is None)
        if diagnostic:
            sys.stderr.write("maf-operations-diagnostic " + json.dumps(diagnostic, separators=(",", ":")) + "\n")
        accounting = accounting_metadata(result, observation=observation)
        if accounting:
            sys.stderr.write("maf-operations-accounting " + json.dumps(accounting, separators=(",", ":")) + "\n")
    if args.smoke and result.outcome == "ok" and result.output != SMOKE_EXPECTED_OUTPUT:
        result = result.model_copy(
            update={"outcome": "error", "output": None, "error": InvocationError(code=ErrorCode.INVALID_OUTPUT)}
        )
    if rejected_outputs is not None and rejected_outputs.receipt is not None:
        sys.stderr.write("maf-rejected-output " + json.dumps(rejected_outputs.receipt, separators=(",", ":")) + "\n")

    sys.stdout.buffer.write(
        serialize_invocation_result(result, schema_version=args.result_schema_version).encode("utf-8") + b"\n"
    )
    if result.error is None:
        return 0
    return 130 if result.error.code == ErrorCode.CANCELLED else 1


def _read_request(*, profile_id: str | None = None) -> InvocationRequest:
    payload = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    if len(payload) > MAX_REQUEST_BYTES:
        raise ValueError("Request exceeds byte limit")
    data = decode_json(payload.decode("utf-8"))
    if profile_id is not None:
        if not isinstance(data, dict) or "profile_id" in data or data.get("agent_id") != AGENT_ID:
            raise ValueError("Profile selection requires an unpinned Judge request")
        data["profile_id"] = profile_id
    return InvocationRequest.model_validate(data)


def _decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("expected a decimal amount") from None
