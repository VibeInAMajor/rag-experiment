"""Trusted model mappings, run policy and versioned cost estimates."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from hashlib import sha256
from typing import Final, Literal, get_args

from agent_runtime.contracts import AccountingObservation, CacheLayout, CostEstimateKind, Usage

type DataClassification = Literal["synthetic", "public"]
ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max"]

PRICING_VERSION = "openai-standard-2026-11-27"
CACHE_MODE: Final = "explicit"
CACHE_TTL: Final = "30m"
CACHE_TTL_SECONDS = 30 * 60
SEMANTIC_REVIEW_PROFILE = "semantic-review"
MAX_RUN_COST_USD = Decimal("1.00")
INPUT_FRAMING_TOKENS = 1_024
_PER_MILLION = Decimal(1_000_000)
_SOL_MAX_INPUT_TOKENS = 196_608
_SOL_MAX_OUTPUT_TOKENS = 32_000
_EFFORT_ENV = "MAF_OPENAI_REASONING_EFFORT"
_MODEL_MAPPING = {SEMANTIC_REVIEW_PROFILE: "gpt-6.1-sol", "semantic-review-6.2": "gpt-6.2-sol"}
SOL_PROFILE_IDS = frozenset(_MODEL_MAPPING) | frozenset(
    f"{profile_id}-{effort}" for profile_id in _MODEL_MAPPING for effort in get_args(ReasoningEffort)
)


@dataclass(frozen=True, slots=True, kw_only=True)
class CachePolicy:
    """Trusted caller policy; source data and invocation identifiers cannot grant reuse authority."""

    layout: CacheLayout = "auto"
    scope: str | None = None
    data_reuse_allowed: bool = False

    def __post_init__(self) -> None:
        if (
            self.layout not in {"auto", "static", "disabled", "scoped-reference"}
            or type(self.data_reuse_allowed) is not bool
            or (
                self.scope is not None
                and (
                    not isinstance(self.scope, str)
                    or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", self.scope) is None
                    or self.scope.lower().startswith(("sk-", "bearer", "token_", "password", "secret"))
                )
            )
        ):
            raise ValueError("Invalid cache reuse policy")


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelTariff:
    """A pinned Standard short-context tariff with a separate conservative regional allowance."""

    ordinary_input: Decimal
    cached_read: Decimal
    cached_write: Decimal
    output: Decimal
    regional_allowance: Decimal
    version: str


_MODEL_TARIFFS = {
    "gpt-6.1-sol": ModelTariff(
        ordinary_input=Decimal("2.00"),
        cached_read=Decimal("0.10"),
        cached_write=Decimal("2.50"),
        output=Decimal("10"),
        regional_allowance=Decimal("1.10"),
        version=PRICING_VERSION,
    ),
    "gpt-6.2-sol": ModelTariff(
        ordinary_input=Decimal("2.00"),
        cached_read=Decimal("0.10"),
        cached_write=Decimal("2.50"),
        output=Decimal("10"),
        regional_allowance=Decimal("1.10"),
        version=PRICING_VERSION,
    ),
}


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelProfile:
    profile_id: str
    model: str
    reasoning_effort: ReasoningEffort = "medium"
    provider: str = "openai"
    credential_env_var: str = "OPENAI_API_KEY"
    capabilities: frozenset[str] = frozenset({"structured_output", "reasoning"})
    max_input_tokens: int = 8_192
    max_output_tokens: int = 2_048
    timeout_seconds: float = 90
    max_response_bytes: int = 1_048_576

    @property
    def estimated_max_cost_usd(self) -> Decimal:
        tariff = verified_tariff(self)
        if tariff is None:
            raise ValueError("Unverified model tariff")
        return _cost(
            ordinary=0, cached_reads=0, cache_writes=self.max_input_tokens, output=self.max_output_tokens, tariff=tariff
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class RunPolicy:
    allow_external: bool = False
    data_classification: DataClassification | None = None
    max_cost_usd: Decimal = Decimal("0.90")
    cache_layout: CacheLayout = "auto"
    cache_scope: str | None = None
    cache_data_reuse_allowed: bool = False


def load_profiles(environ: Mapping[str, str]) -> dict[str, ModelProfile]:
    """Resolve local model settings for a single CLI invocation."""
    effort = environ.get(_EFFORT_ENV, "medium")
    efforts: dict[str, ReasoningEffort] = {level: level for level in get_args(ReasoningEffort)}
    if effort not in efforts:
        raise ValueError("Unsupported reasoning effort")
    profiles = {
        profile_id: ModelProfile(
            profile_id=profile_id,
            model=model,
            reasoning_effort=efforts[effort],
            max_input_tokens=_SOL_MAX_INPUT_TOKENS,
            max_output_tokens=_SOL_MAX_OUTPUT_TOKENS,
        )
        for profile_id, model in _MODEL_MAPPING.items()
    }
    for profile in tuple(profiles.values()):
        for level in efforts.values():
            if level != profile.reasoning_effort:
                profile_id = f"{profile.profile_id}-{level}"
                profiles[profile_id] = replace(profile, profile_id=profile_id, reasoning_effort=level)
    return profiles


def execution_profile_ids(profiles: Mapping[str, ModelProfile]) -> frozenset[str]:
    """Return canonical configured profiles eligible for operator selection."""
    primary = profiles.get(SEMANTIC_REVIEW_PROFILE)
    if primary is None or primary.reasoning_effort not in get_args(ReasoningEffort):
        return frozenset()
    trusted = load_profiles({_EFFORT_ENV: primary.reasoning_effort})
    return frozenset(profile_id for profile_id, profile in profiles.items() if trusted.get(profile_id) == profile)


def estimate_usage_cost(
    profile: ModelProfile, model: str | None, usage: Usage | None
) -> tuple[Decimal | None, CostEstimateKind | None]:
    """Price complete reported categories or reserve the higher rate for uncategorized input."""
    tariff = verified_tariff(profile)
    if (
        tariff is None
        or model != profile.model
        or usage is None
        or usage.input_tokens is None
        or usage.output_tokens is None
    ):
        return None, None
    reads, writes = usage.cached_input_tokens, usage.cached_write_input_tokens
    if usage.invalid_cache_accounting or (reads or 0) + (writes or 0) > usage.input_tokens:
        return None, None
    ordinary = usage.ordinary_input_tokens
    if ordinary is not None and reads is not None and writes is not None:
        return _cost(
            ordinary=ordinary, cached_reads=reads, cache_writes=writes, output=usage.output_tokens, tariff=tariff
        ), "exact_categories"
    charged_reads = reads or 0
    return (
        _cost(
            ordinary=0,
            cached_reads=charged_reads,
            cache_writes=usage.input_tokens - charged_reads,
            output=usage.output_tokens,
            tariff=tariff,
        ),
        "conservative_upper_bound",
    )


def verified_tariff(profile: ModelProfile) -> ModelTariff | None:
    """Resolve rates by provider and model rather than inferring pricing from shared token caps."""
    return _MODEL_TARIFFS.get(profile.model) if profile.provider == "openai" else None


def standard_tariff_rates(*, model: str = "gpt-6.1-sol", provider: str = "openai") -> dict[str, str]:
    """Return the four public short-context Sol rates as exact decimal strings."""
    tariff = _MODEL_TARIFFS.get(model) if provider == "openai" else None
    if tariff is None:
        raise ValueError("Unverified model tariff")
    return {key: str(getattr(tariff, key)) for key in ("ordinary_input", "cached_read", "cached_write", "output")}


def tariff_fingerprint(profile: ModelProfile) -> str:
    """Bind the exact model, price revision and allowance without repricing historical records."""
    tariff = verified_tariff(profile)
    if tariff is None:
        raise ValueError("Unverified model tariff")
    payload = {
        "provider": profile.provider,
        "model": profile.model,
        "pricing_version": tariff.version,
        "rates": standard_tariff_rates(model=profile.model, provider=profile.provider),
        "regional_allowance": str(tariff.regional_allowance),
        "unit": "per_million_tokens",
        "service_tier": "standard",
    }
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def usage_accounting_observation(
    profile: ModelProfile, model: str | None, usage: Usage | None
) -> AccountingObservation | None:
    """Compare complete observed categories to ordinary-input pricing; cold cache writes may have negative savings."""
    tariff = verified_tariff(profile)
    if tariff is None:
        return None
    unknown: Literal["missing_usage", "invalid_usage", "model_mismatch"] | None = None
    baseline = savings = None
    cost, kind = estimate_usage_cost(profile, model, usage)
    if model is not None and model != profile.model:
        unknown = "model_mismatch"
    elif model is None or usage is None or usage.input_tokens is None or usage.output_tokens is None:
        unknown = "missing_usage"
    elif usage.invalid_cache_accounting:
        unknown = "invalid_usage"
    else:
        baseline = _cost(
            ordinary=usage.input_tokens, cached_reads=0, cache_writes=0, output=usage.output_tokens, tariff=tariff
        )
        if cost is not None and kind == "exact_categories":
            savings = baseline - cost
        else:
            unknown = "missing_usage"
    return AccountingObservation(
        tariff_fingerprint=tariff_fingerprint(profile),
        pricing_version=tariff.version,
        regional_allowance=tariff.regional_allowance,
        estimated_without_cache_usd=baseline,
        estimated_net_savings_usd=savings,
        savings_basis="exact_categories" if savings is not None else "not_measurable",
        unknown_reason=unknown,
    )


def _cost(*, ordinary: int, cached_reads: int, cache_writes: int, output: int, tariff: ModelTariff) -> Decimal:
    charge = ordinary * tariff.ordinary_input + cached_reads * tariff.cached_read + cache_writes * tariff.cached_write
    return (charge + output * tariff.output) * tariff.regional_allowance / _PER_MILLION
