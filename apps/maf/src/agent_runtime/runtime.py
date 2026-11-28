"""Provider-neutral invocation port, agent registration and admission policy."""

import asyncio
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib.metadata import version
from time import perf_counter
from typing import Literal, Protocol

from pydantic import BaseModel, JsonValue, ValidationError

from agent_runtime.agents.registration import AgentDefinition, VerdictRejected
from agent_runtime.agents.semantic_judge.agent import AGENT_ID, JUDGE_MODES
from agent_runtime.agents.semantic_judge.violations import VerdictRule
from agent_runtime.agents.structured_smoke import SMOKE_INSTRUCTIONS, SMOKE_REQUEST, SmokeInput, SmokeOutput
from agent_runtime.configuration import (
    INPUT_FRAMING_TOKENS,
    MAX_RUN_COST_USD,
    PRICING_VERSION,
    CachePolicy,
    ModelProfile,
    RunPolicy,
    estimate_usage_cost,
    usage_accounting_observation,
    verified_tariff,
)
from agent_runtime.contracts import (
    CacheObservation,
    ErrorCode,
    InputMeasurement,
    InvocationError,
    InvocationMetadata,
    InvocationRequest,
    InvocationResult,
    QuotaObservation,
    Usage,
    decode_json,
)

_RUNTIME_REVISION = version("rag-maf-agent-runtime")
_SCHEMA_ERRORS = frozenset(
    {
        "bool_type",
        "extra_forbidden",
        "greater_than_equal",
        "int_type",
        "less_than_equal",
        "list_type",
        "literal_error",
        "missing",
        "model_type",
        "string_pattern_mismatch",
        "string_too_long",
        "string_too_short",
        "string_type",
        "too_long",
        "too_short",
    }
)
_DIAGNOSTIC_REASONS = frozenset(
    {
        *(f"schema_{kind}" for kind in _SCHEMA_ERRORS),
        *(rule.value for rule in VerdictRule),
        "schema_validation_failed",
        "invalid_output_json",
    }
)
_DIAGNOSTIC_FIELDS = frozenset(field for agent in JUDGE_MODES.values() for field in agent.output_schema.model_fields)

type FailureStage = Literal["request_guard", "transport", "provider_response", "output_schema", "evidence_validation"]
type ObservedStage = Literal["admission", "provider", "provider_response", "output_validation", "evidence_validation"]


@dataclass(slots=True)
class ProviderObservation:
    """Safe provider details collected even when invocation fails or is cancelled."""

    model: str | None = None
    usage: Usage | None = None
    correlation_id: str | None = None
    requests: int = 0
    failure_stage: FailureStage | None = None
    failure_reason: str | None = None
    failure_field: str | None = None
    wire_request_bytes: int | None = None
    estimated_cache_prefix_tokens: int | None = None
    cache_layout_revision: str | None = None
    on_stage: Callable[[ObservedStage], None] | None = None
    cache_policy: CachePolicy = field(default_factory=CachePolicy)
    cache: CacheObservation | None = None
    input_measurement: InputMeasurement | None = None
    quota: QuotaObservation | None = None

    def record_stage(self, stage: ObservedStage) -> None:
        """Report a stage only at its observed execution boundary."""
        if self.on_stage is not None:
            self.on_stage(stage)

    def diagnostic_metadata(self, *, succeeded: bool) -> dict[str, str]:
        """Return only fixed stage, rule and schema-field codes for an operator caller."""
        stage = self.failure_stage
        reason = self.failure_reason
        field = self.failure_field
        validation = "passed" if succeeded else "failed" if stage in ("output_schema", "evidence_validation") else None
        values = {
            "stage": stage,
            "reason": reason if reason in _DIAGNOSTIC_REASONS else None,
            "field": field if field in _DIAGNOSTIC_FIELDS else None,
            "validation": validation,
        }
        return {key: value for key, value in values.items() if value is not None}


class RuntimeFailure(Exception):
    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code.value)
        self.code = code


class AgentRuntime(Protocol):
    async def invoke(
        self,
        *,
        profile: ModelProfile,
        instructions: str,
        input_json: str,
        output_schema: type[BaseModel],
        api_key: str,
        observation: ProviderObservation,
    ) -> str:
        """Run one stateless agent invocation and return its structured JSON text."""
        ...


_AGENTS: dict[str, AgentDefinition | Mapping[str, AgentDefinition]] = {
    SMOKE_REQUEST.agent_id: AgentDefinition(
        input_schema=SmokeInput,
        output_schema=SmokeOutput,
        instructions=SMOKE_INSTRUCTIONS,
        prompt_revision="1",
        output_schema_revision="1",
    ),
    AGENT_ID: JUDGE_MODES,
}


class AgentApplication:
    """Resolve and admit one request before creating a provider runtime."""

    def __init__(self, runtime_factory: Callable[[], AgentRuntime], profiles: Mapping[str, ModelProfile]) -> None:
        self._runtime_factory = runtime_factory
        self._profiles = dict(profiles)

    async def invoke(
        self,
        request: InvocationRequest,
        *,
        policy: RunPolicy,
        environ: Mapping[str, str],
        observation: ProviderObservation | None = None,
    ) -> InvocationResult:
        start = perf_counter()
        agent = None
        profile = self._profiles.get(request.profile_id)
        observation = ProviderObservation() if observation is None else observation
        output: dict[str, JsonValue] | None = None
        error = None
        try:
            observation.record_stage("admission")
            agent = _select_agent(request)
            if profile is None:
                raise RuntimeFailure(ErrorCode.UNKNOWN_PROFILE)
            validated_input, input_json = _admit_input(request, agent=agent, profile=profile, policy=policy)
            api_key = _resolve_key(environ, profile=profile, input_json=input_json)
            observation.cache_policy = CachePolicy(
                layout=policy.cache_layout,
                scope=policy.cache_scope,
                data_reuse_allowed=policy.cache_data_reuse_allowed,
            )
            async with asyncio.timeout(profile.timeout_seconds):
                raw_output = await self._runtime_factory().invoke(
                    profile=profile,
                    instructions=agent.instructions,
                    input_json=input_json,
                    output_schema=agent.output_schema,
                    api_key=api_key,
                    observation=observation,
                )
            output = _validate_output(
                raw_output, agent=agent, validated_input=validated_input, profile=profile, observation=observation
            )
        except RuntimeFailure as exc:
            error = exc.code
        except TimeoutError:
            error = ErrorCode.TIMEOUT
        except asyncio.CancelledError:
            error = ErrorCode.CANCELLED
        except Exception:
            error = ErrorCode.PROVIDER_FAILURE

        cost, cost_kind = (
            estimate_usage_cost(profile, observation.model, observation.usage) if profile else (None, None)
        )
        metadata = InvocationMetadata(
            runtime_revision=_RUNTIME_REVISION,
            elapsed_ms=round((perf_counter() - start) * 1_000),
            provider=profile.provider if profile else None,
            configured_model=profile.model if profile else None,
            model=observation.model,
            prompt_revision=agent.prompt_revision if agent else None,
            output_schema_revision=agent.output_schema_revision if agent else None,
            correlation_id=observation.correlation_id,
            usage=observation.usage,
            requests=observation.requests,
            pricing_version=PRICING_VERSION if profile else None,
            estimated_max_cost_usd=profile.estimated_max_cost_usd
            if profile and verified_tariff(profile) is not None
            else None,
            estimated_cost_usd=cost,
            estimated_cost_kind=cost_kind,
            cache=observation.cache,
            input_measurement=observation.input_measurement,
            quota=observation.quota,
            accounting=usage_accounting_observation(profile, observation.model, observation.usage) if profile else None,
        )
        return InvocationResult(
            request_id=request.request_id,
            agent_id=request.agent_id,
            profile_id=request.profile_id,
            outcome="error" if error else "ok",
            output=output,
            error=InvocationError(code=error) if error else None,
            metadata=metadata,
        )


def local_error(code: ErrorCode, request: InvocationRequest | None = None) -> InvocationResult:
    """Return a sanitized failure before execution could start."""
    return InvocationResult(
        request_id=request.request_id if request else None,
        agent_id=request.agent_id if request else None,
        profile_id=request.profile_id if request else None,
        outcome="error",
        output=None,
        error=InvocationError(code=code),
        metadata=InvocationMetadata(runtime_revision=_RUNTIME_REVISION, elapsed_ms=0),
    )


def _select_agent(request: InvocationRequest) -> AgentDefinition:
    registration = _AGENTS.get(request.agent_id)
    if registration is None:
        raise RuntimeFailure(ErrorCode.UNKNOWN_AGENT)
    if isinstance(registration, AgentDefinition):
        return registration
    mode = request.input.get("mode")
    if not isinstance(mode, str) or mode not in registration:
        raise RuntimeFailure(ErrorCode.INVALID_INPUT)
    return registration[mode]


def _admit_input(
    request: InvocationRequest, *, agent: AgentDefinition, profile: ModelProfile, policy: RunPolicy
) -> tuple[BaseModel, str]:
    if verified_tariff(profile) is None:
        raise RuntimeFailure(ErrorCode.CONFIGURATION_ERROR)
    try:
        CachePolicy(
            layout=policy.cache_layout, scope=policy.cache_scope, data_reuse_allowed=policy.cache_data_reuse_allowed
        )
    except ValueError:
        raise RuntimeFailure(ErrorCode.CONFIGURATION_ERROR) from None
    if not agent.required_capabilities <= profile.capabilities or (
        agent.allowed_profiles is not None and profile.profile_id not in agent.allowed_profiles
    ):
        raise RuntimeFailure(ErrorCode.UNSUPPORTED_CAPABILITY)
    try:
        validated_input = agent.input_schema.model_validate(request.input)
        input_json = validated_input.model_dump_json()
        input_bytes = len(input_json.encode("utf-8"))
    except ValueError:
        raise RuntimeFailure(ErrorCode.INVALID_INPUT) from None
    schema_bytes = len(json.dumps(agent.output_schema.model_json_schema(), separators=(",", ":")).encode("utf-8"))
    estimated_input = input_bytes + len(agent.instructions.encode("utf-8")) + schema_bytes + INPUT_FRAMING_TOKENS
    if estimated_input > profile.max_input_tokens:
        raise RuntimeFailure(ErrorCode.INVALID_INPUT)
    if not policy.allow_external or policy.data_classification not in {"synthetic", "public"}:
        raise RuntimeFailure(ErrorCode.EGRESS_DISABLED)
    if not policy.max_cost_usd.is_finite() or not 0 < policy.max_cost_usd <= MAX_RUN_COST_USD:
        raise RuntimeFailure(ErrorCode.CONFIGURATION_ERROR)
    if profile.estimated_max_cost_usd > policy.max_cost_usd:
        raise RuntimeFailure(ErrorCode.BUDGET_EXCEEDED)
    return validated_input, input_json


def _resolve_key(environ: Mapping[str, str], *, profile: ModelProfile, input_json: str) -> str:
    api_key = environ.get(profile.credential_env_var, "").strip()
    if not api_key or not api_key.isascii() or any(character.isspace() for character in api_key):
        raise RuntimeFailure(ErrorCode.MISSING_CREDENTIALS)
    if api_key in input_json:
        raise RuntimeFailure(ErrorCode.PRIVACY_POLICY)
    return api_key


def _validate_output(
    output: str,
    *,
    agent: AgentDefinition,
    validated_input: BaseModel,
    profile: ModelProfile,
    observation: ProviderObservation,
) -> dict[str, JsonValue]:
    usage = observation.usage
    if usage and (
        (usage.input_tokens is not None and usage.input_tokens > profile.max_input_tokens)
        or (usage.output_tokens is not None and usage.output_tokens > profile.max_output_tokens)
    ):
        raise RuntimeFailure(ErrorCode.BUDGET_EXCEEDED)
    try:
        observation.record_stage("output_validation")
        if len(output.encode("utf-8")) > profile.max_response_bytes:
            raise RuntimeFailure(ErrorCode.RESPONSE_TOO_LARGE)
        validated_output = agent.output_schema.model_validate(decode_json(output))
    except ValidationError as exc:
        observation.failure_stage = "output_schema"
        observation.failure_reason, observation.failure_field = _schema_failure(exc, agent.output_schema)
        raise RuntimeFailure(ErrorCode.INVALID_OUTPUT) from None
    except (ValueError, RecursionError):
        observation.failure_stage = "output_schema"
        observation.failure_reason = "invalid_output_json"
        raise RuntimeFailure(ErrorCode.INVALID_OUTPUT) from None
    if agent.validate_output is not None:
        try:
            observation.record_stage("evidence_validation")
            validated_output = agent.validate_output(validated_input, validated_output)
        except (ValueError, RecursionError) as exc:
            observation.failure_stage = "evidence_validation"
            if isinstance(exc, VerdictRejected):
                observation.failure_reason = exc.rule.value
            raise RuntimeFailure(ErrorCode.INVALID_OUTPUT) from None
    return validated_output.model_dump(mode="json")


def _schema_failure(error: ValidationError, schema: type[BaseModel]) -> tuple[str, str | None]:
    detail = error.errors(include_input=False, include_url=False)[0]
    location = detail["loc"]
    root = location[0] if location and isinstance(location[0], str) else None
    field = root if root in schema.model_fields else None
    cause = detail.get("ctx", {}).get("error")
    if isinstance(cause, VerdictRejected):
        return cause.rule.value, field
    kind = detail["type"]
    return f"schema_{kind}" if kind in _SCHEMA_ERRORS else "schema_validation_failed", field
