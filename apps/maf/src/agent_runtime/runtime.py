"""Provider-neutral invocation port, agent registration and admission policy."""

import asyncio
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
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
from agent_runtime.rejected_outputs import RejectedOutputStore, read_rejected_output, request_binding

_RUNTIME_REVISION = version("rag-maf-agent-runtime")
_JSON_ESCAPE = re.compile(r'\\(?:u([0-9a-fA-F]{4})|["\\/bfnrt])')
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
    on_provider_error: Callable[[int, bytes | None, str | None], None] | None = None

    def record_provider_error(self, status: int, body: bytes | None, unavailable: str | None = None) -> None:
        """Notify only the explicit private diagnostic owner; never alter provider failure."""
        if self.on_provider_error is not None:
            try:
                self.on_provider_error(status, body, unavailable)
            except Exception:
                pass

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
        rejected_outputs: RejectedOutputStore | None = None,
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
            observation.on_provider_error = _provider_error_capture(
                rejected_outputs,
                request=request,
                agent=agent,
                profile=profile,
                policy=policy,
                credential=api_key,
            )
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
            try:
                output = _validate_output(
                    raw_output, agent=agent, validated_input=validated_input, profile=profile, observation=observation
                )
            except RuntimeFailure as exc:
                if (
                    exc.code == ErrorCode.INVALID_OUTPUT
                    and rejected_outputs is not None
                    and policy.data_classification in {"public", "synthetic"}
                ):
                    try:
                        if _contains_credential(raw_output, credential=api_key):
                            rejected_outputs.receipt = {"status": "privacy_blocked"}
                        else:
                            rejected_outputs.capture(
                                binding=request_binding(request, agent=agent, profile=profile),
                                raw_output=raw_output,
                                classification=policy.data_classification,
                                runtime_revision=_RUNTIME_REVISION,
                                validator_revision=_validation_revision(),
                                diagnostic=observation.diagnostic_metadata(succeeded=False),
                                max_response_bytes=profile.max_response_bytes,
                            )
                    except Exception:
                        # Optional diagnostic retention must preserve the original validation error and charge.
                        rejected_outputs.receipt = {"status": "unavailable"}
                raise
        except RuntimeFailure as exc:
            error = exc.code
        except TimeoutError:
            error = ErrorCode.TIMEOUT
        except asyncio.CancelledError:
            error = ErrorCode.CANCELLED
        except Exception:
            error = ErrorCode.PROVIDER_FAILURE
        finally:
            observation.on_provider_error = None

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

    def replay_rejected_output(self, request: InvocationRequest, *, artifact: Path) -> dict[str, JsonValue]:
        """Revalidate an explicitly retained response offline without admitting a fresh judgment."""
        agent = _select_agent(request)
        profile = self._profiles.get(request.profile_id)
        if profile is None:
            raise ValueError("Unknown replay profile")
        validated_input = agent.input_schema.model_validate(request.input)
        raw_output, provenance = read_rejected_output(
            artifact,
            binding=request_binding(request, agent=agent, profile=profile),
            max_response_bytes=profile.max_response_bytes,
        )
        observation = ProviderObservation()
        error_code = None
        validation = "accepted"
        try:
            _validate_output(
                raw_output, agent=agent, validated_input=validated_input, profile=profile, observation=observation
            )
        except RuntimeFailure as exc:
            error_code = exc.code.value
            validation = "rejected"
        except Exception:
            error_code = "REPLAY_VALIDATION_UNAVAILABLE"
            validation = "unavailable"
        return {
            "schema_version": 1,
            "kind": "rejected-output-replay",
            **provenance,
            "runtime_revision": _RUNTIME_REVISION,
            "validator_sha256": _validation_revision(),
            "validation": validation,
            "error_code": error_code,
            "diagnostic": {
                key: value for key, value in observation.diagnostic_metadata(succeeded=error_code is None).items()
            },
            "physical_requests": 0,
            "admitted_as_judgment": False,
        }


def _validation_revision() -> str:
    directory = Path(__file__).parent
    paths = [directory / "runtime.py", directory / "contracts.py", *sorted((directory / "agents").rglob("*.py"))]
    digest = sha256()
    for path in paths:
        digest.update(path.relative_to(directory).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _contains_credential(output: str, *, credential: str) -> bool:
    # Rejections include malformed JSON; privacy filtering cannot depend on successful parsing.
    escapes = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
    for _ in range(8):
        if credential in output:
            return True
        decoded = _JSON_ESCAPE.sub(
            lambda match: chr(int(match[1], 16)) if match[1] is not None else escapes[match[0][1]], output
        )
        if decoded == output:
            return False
        output = decoded
    # Further nested escaping cannot be certified without unbounded decoding work.
    return credential in output or _JSON_ESCAPE.search(output) is not None


def _provider_error_capture(
    store: RejectedOutputStore | None,
    *,
    request: InvocationRequest,
    agent: AgentDefinition,
    profile: ModelProfile,
    policy: RunPolicy,
    credential: str,
) -> Callable[[int, bytes | None, str | None], None] | None:
    classification = policy.data_classification
    if store is None or classification is None or classification not in {"public", "synthetic"}:
        return None

    def capture(status: int, body: bytes | None, unavailable: str | None) -> None:
        try:
            text = None
            if body is not None:
                try:
                    text = body.decode("utf-8")
                except UnicodeError:
                    unavailable = "non_utf8_body"
                if text is not None and _contains_credential(text, credential=credential):
                    store.receipt = {"status": "privacy_blocked"}
                    return
            store.capture_provider_error(
                binding=request_binding(request, agent=agent, profile=profile),
                classification=classification,
                runtime_revision=_RUNTIME_REVISION,
                validator_revision=_validation_revision(),
                http_status=status,
                raw_body=text,
                body_unavailable=unavailable,
                max_response_bytes=profile.max_response_bytes,
            )
        except Exception:
            store.receipt = {"status": "unavailable"}

    return capture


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
