"""Provider-neutral version 1 requests and compatible version 1/2 result envelopes."""

import json
import math
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, field_validator, model_validator

MAX_REQUEST_BYTES = 262_144

type InvocationId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")]
type TokenCount = Annotated[int, Field(ge=0, le=2**53 - 1)]
type CostEstimateKind = Literal["exact_categories", "conservative_upper_bound"]
type CacheLayout = Literal["auto", "static", "disabled", "scoped-reference"]
type Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


class InvocationRequest(_Contract):
    schema_version: Literal[1]
    request_id: InvocationId
    agent_id: InvocationId
    profile_id: InvocationId
    input: dict[str, JsonValue]

    @field_validator("schema_version", mode="before")
    @classmethod
    def _integer_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("schema_version must be an integer")
        return value

    @field_validator("request_id", "agent_id", "profile_id")
    @classmethod
    def _safe_id(cls, value: str) -> str:
        if value.lower().startswith(("sk-", "bearer")):
            raise ValueError("Use an opaque identifier")
        return value


class ErrorCode(StrEnum):
    INVALID_INPUT = "INVALID_INPUT"
    UNKNOWN_AGENT = "UNKNOWN_AGENT"
    UNKNOWN_PROFILE = "UNKNOWN_PROFILE"
    UNSUPPORTED_CAPABILITY = "UNSUPPORTED_CAPABILITY"
    EGRESS_DISABLED = "EGRESS_DISABLED"
    MISSING_CREDENTIALS = "MISSING_CREDENTIALS"
    TIMEOUT = "TIMEOUT"
    RATE_LIMITED = "RATE_LIMITED"
    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    REFUSAL = "REFUSAL"
    INCOMPLETE_OUTPUT = "INCOMPLETE_OUTPUT"
    INVALID_OUTPUT = "INVALID_OUTPUT"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    CANCELLED = "CANCELLED"
    RESPONSE_TOO_LARGE = "RESPONSE_TOO_LARGE"
    PRIVACY_POLICY = "PRIVACY_POLICY"
    CONFIGURATION_ERROR = "CONFIGURATION_ERROR"


class Usage(_Contract):
    input_tokens: TokenCount | None = None
    output_tokens: TokenCount | None = None
    reasoning_tokens: TokenCount | None = None
    cached_input_tokens: TokenCount | None = None
    # The strict version 1 envelope keeps its existing usage keys.
    cached_write_input_tokens: TokenCount | None = Field(default=None, exclude=True)
    invalid_cache_accounting: bool = Field(default=False, exclude=True)
    invalid_reasoning_accounting: bool = Field(default=False, exclude=True)

    @model_validator(mode="after")
    def _usage_subsets(self) -> Self:
        if (
            self.input_tokens is not None
            and (self.cached_input_tokens or 0) + (self.cached_write_input_tokens or 0) > self.input_tokens
        ):
            object.__setattr__(self, "invalid_cache_accounting", True)
        if (
            self.reasoning_tokens is not None
            and self.output_tokens is not None
            and self.reasoning_tokens > self.output_tokens
        ):
            object.__setattr__(self, "invalid_reasoning_accounting", True)
            object.__setattr__(self, "reasoning_tokens", None)
        return self

    @property
    def ordinary_input_tokens(self) -> int | None:
        total, reads, writes = self.input_tokens, self.cached_input_tokens, self.cached_write_input_tokens
        if self.invalid_cache_accounting or total is None or reads is None or writes is None or reads + writes > total:
            return None
        return total - reads - writes


class _TelemetryContract(_Contract):
    schema_version: Literal[1] = 1

    @field_validator("schema_version", mode="before")
    @classmethod
    def _integer_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Metadata version must be an integer")
        return value

    @field_validator("estimates_additive", "billable", "cost_is_invoice", mode="before", check_fields=False)
    @classmethod
    def _false_evidence_flag(cls, value: object) -> object:
        if value is not False:
            raise ValueError("Measurement flags must be false booleans")
        return value


class InputMeasurement(_TelemetryContract):
    """Redacted serialized request measurements, independent of provider billing usage."""

    wire_bytes: TokenCount
    instructions_bytes: TokenCount
    schema_bytes: TokenCount
    input_bytes: TokenCount
    estimated_input_tokens: TokenCount | None = None
    reference_bytes: TokenCount | None = None
    candidate_bytes: TokenCount | None = None
    context_bytes: TokenCount | None = None
    answer_bytes: TokenCount | None = None
    control_bytes: TokenCount | None = None
    instructions_tokens: TokenCount | None = None
    schema_tokens: TokenCount | None = None
    input_tokens: TokenCount | None = None
    reference_tokens: TokenCount | None = None
    candidate_tokens: TokenCount | None = None
    context_tokens: TokenCount | None = None
    answer_tokens: TokenCount | None = None
    control_tokens: TokenCount | None = None
    token_estimate_method: Literal["utf8-upper-bound/v1", "o200k_base/offline/v1"] | None = None
    estimates_additive: Literal[False] = False
    billable: Literal[False] = False


class QuotaObservation(_TelemetryContract):
    """Known provider-header quota observations; missing values grant no capacity."""

    source: Literal["provider_headers/v1"] = "provider_headers/v1"
    request_limit: TokenCount | None = None
    request_remaining: TokenCount | None = None
    token_limit: TokenCount | None = None
    token_remaining: TokenCount | None = None
    reset_requests_seconds: float | None = Field(default=None, ge=0, le=86400, allow_inf_nan=False)
    reset_tokens_seconds: float | None = Field(default=None, ge=0, le=86400, allow_inf_nan=False)
    retry_after_seconds: float | None = Field(default=None, ge=0, le=86400, allow_inf_nan=False)


class CacheObservation(_TelemetryContract):
    """Observed cache layout and eligibility, without raw routing identities or cached data."""

    policy_revision: Literal["explicit-30m/v2", "explicit-30m/v3"] = "explicit-30m/v3"
    policy_fingerprint: Digest
    requested_layout: CacheLayout = "auto"
    layout_revision: Literal["no-breakpoint/v1", "static-developer/v1", "scoped-reference/v1"]
    eligibility: Literal[
        "disabled",
        "static_prefix_too_short",
        "prefix_too_short",
        "tokenizer_unavailable",
        "scope_required",
        "unsupported_profile",
        "eligible",
    ]
    scope_hash: Digest | None = None
    key_hash: Digest | None = None
    prefix_tokens: TokenCount | None = None
    suffix_tokens: TokenCount | None = None
    estimate_method: Literal["o200k_base/offline/v1"] | None = None


class AccountingObservation(_TelemetryContract):
    """Versioned pricing evidence; regional estimates are never reconciled invoices."""

    tariff_fingerprint: Digest
    policy_revision: Literal["usage-accounting/v2"] = "usage-accounting/v2"
    pricing_version: str = Field(min_length=1, max_length=128)
    currency: Literal["USD"] = "USD"
    regional_allowance: Decimal = Field(ge=1, le=10, allow_inf_nan=False)
    cost_is_invoice: Literal[False] = False
    estimated_without_cache_usd: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    estimated_net_savings_usd: Decimal | None = Field(default=None, allow_inf_nan=False)
    savings_basis: Literal["exact_categories", "not_measurable"]
    unknown_reason: Literal["missing_usage", "invalid_usage", "model_mismatch"] | None = None

    @model_validator(mode="after")
    def _consistent_savings_evidence(self) -> Self:
        if self.savings_basis == "exact_categories":
            if (
                self.estimated_without_cache_usd is None
                or self.estimated_net_savings_usd is None
                or self.unknown_reason is not None
            ):
                raise ValueError("Exact savings require complete accounting evidence")
        elif self.estimated_net_savings_usd is not None or self.unknown_reason is None:
            raise ValueError("Unmeasured savings require an unknown reason and no savings amount")
        return self


class InvocationMetadata(_Contract):
    runtime_revision: str
    elapsed_ms: int
    provider: str | None = None
    configured_model: str | None = None
    model: str | None = None
    prompt_revision: str | None = None
    output_schema_revision: str | None = None
    correlation_id: str | None = None
    usage: Usage | None = None
    requests: int = 0
    retries: Literal[0] = 0
    pricing_version: str | None = None
    estimated_max_cost_usd: Decimal | None = None
    estimated_cost_usd: Decimal | None = None
    estimated_cost_kind: CostEstimateKind | None = Field(default=None, exclude=True)
    cache: CacheObservation | None = Field(default=None, exclude=True)
    input_measurement: InputMeasurement | None = Field(default=None, exclude=True)
    quota: QuotaObservation | None = Field(default=None, exclude=True)
    accounting: AccountingObservation | None = Field(default=None, exclude=True)


class InvocationError(_Contract):
    code: ErrorCode


class InvocationResult(_Contract):
    schema_version: Literal[1, 2] = 1
    request_id: InvocationId | None
    agent_id: InvocationId | None
    profile_id: InvocationId | None
    outcome: Literal["ok", "error"]
    output: dict[str, JsonValue] | None
    error: InvocationError | None
    metadata: InvocationMetadata

    @field_validator("schema_version", mode="before")
    @classmethod
    def _integer_version(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("schema_version must be an integer")
        return value

    @model_validator(mode="after")
    def _consistent_outcome(self) -> Self:
        if (self.output is not None) != (self.outcome == "ok") or (self.error is not None) != (self.outcome == "error"):
            raise ValueError("Outcome does not match output and error fields")
        return self


def serialize_invocation_result(result: InvocationResult, *, schema_version: Literal[1, 2] = 1) -> str:
    """Keep the legacy envelope unchanged unless the caller explicitly selects version two."""
    if type(schema_version) is not int or schema_version not in (1, 2):
        raise ValueError("Unsupported result schema version")
    if schema_version == 1:
        return result.model_copy(update={"schema_version": 1}).model_dump_json()
    payload = result.model_dump(mode="json")
    payload["schema_version"] = 2
    metadata = payload["metadata"]
    metadata["estimated_cost_kind"] = result.metadata.estimated_cost_kind
    for field in ("cache", "input_measurement", "quota", "accounting"):
        observation = getattr(result.metadata, field)
        metadata[field] = observation.model_dump(mode="json") if observation is not None else None
    usage = result.metadata.usage
    if usage is not None:
        metadata["usage"].update(
            cached_write_input_tokens=usage.cached_write_input_tokens,
            invalid_cache_accounting=usage.invalid_cache_accounting,
            invalid_reasoning_accounting=usage.invalid_reasoning_accounting,
        )
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def decode_json(data: str) -> object:
    """Decode JSON while rejecting ambiguous keys and non-JSON constants."""

    def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def invalid_constant(_: str) -> None:
        raise ValueError("Invalid JSON constant")

    def finite_float(value: str) -> float:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Invalid JSON number")
        return number

    result: object = json.loads(
        data, object_pairs_hook=unique_object, parse_constant=invalid_constant, parse_float=finite_float
    )
    return result
