"""Trusted model mappings, run policy and versioned cost estimates."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final, Literal, get_args

from agent_runtime.contracts import CostEstimateKind, Usage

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
_INPUT_RATE = Decimal("2.00")
_INPUT_CACHE_WRITE_RATE = Decimal("2.50")
_CACHED_INPUT_RATE = Decimal("0.10")
_OUTPUT_RATE = Decimal("10")
_REGIONAL_ALLOWANCE = Decimal("1.10")
_SOL_MAX_INPUT_TOKENS = 16_384
_SOL_MAX_OUTPUT_TOKENS = 32_000
_EFFORT_ENV = "MAF_OPENAI_REASONING_EFFORT"
_MODEL_MAPPING = {SEMANTIC_REVIEW_PROFILE: "gpt-6.1-sol", "semantic-review-6.2": "gpt-6.2-sol"}
SOL_PROFILE_IDS = frozenset(_MODEL_MAPPING) | frozenset(
    f"{profile_id}-{effort}" for profile_id in _MODEL_MAPPING for effort in get_args(ReasoningEffort)
)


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
    timeout_seconds: float = 45
    max_response_bytes: int = 131_072

    @property
    def estimated_max_cost_usd(self) -> Decimal:
        return _cost(ordinary=0, cached_reads=0, cache_writes=self.max_input_tokens, output=self.max_output_tokens)


@dataclass(frozen=True, slots=True, kw_only=True)
class RunPolicy:
    allow_external: bool = False
    data_classification: DataClassification | None = None
    max_cost_usd: Decimal = Decimal("0.40")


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
    if model != profile.model or usage is None or usage.input_tokens is None or usage.output_tokens is None:
        return None, None
    reads, writes = usage.cached_input_tokens, usage.cached_write_input_tokens
    if usage.invalid_cache_accounting or (reads or 0) + (writes or 0) > usage.input_tokens:
        return None, None
    ordinary = usage.ordinary_input_tokens
    if ordinary is not None and reads is not None and writes is not None:
        return _cost(
            ordinary=ordinary, cached_reads=reads, cache_writes=writes, output=usage.output_tokens
        ), "exact_categories"
    charged_reads = reads or 0
    return (
        _cost(
            ordinary=0,
            cached_reads=charged_reads,
            cache_writes=usage.input_tokens - charged_reads,
            output=usage.output_tokens,
        ),
        "conservative_upper_bound",
    )


def standard_tariff_rates() -> dict[str, str]:
    """Return the four public short-context Sol rates as exact decimal strings."""
    return {
        "ordinary_input": str(_INPUT_RATE),
        "cached_read": str(_CACHED_INPUT_RATE),
        "cached_write": str(_INPUT_CACHE_WRITE_RATE),
        "output": str(_OUTPUT_RATE),
    }


def _cost(*, ordinary: int, cached_reads: int, cache_writes: int, output: int) -> Decimal:
    charge = ordinary * _INPUT_RATE + cached_reads * _CACHED_INPUT_RATE + cache_writes * _INPUT_CACHE_WRITE_RATE
    return (charge + output * _OUTPUT_RATE) * _REGIONAL_ALLOWANCE / _PER_MILLION
