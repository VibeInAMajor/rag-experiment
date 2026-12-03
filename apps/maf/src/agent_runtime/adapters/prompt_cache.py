"""Select static or explicitly authorized reference prefixes without changing semantic inputs."""

import json
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Final, Literal

from agent_runtime.adapters.input_measurement import estimate_visible_tokens
from agent_runtime.configuration import SOL_PROFILE_IDS, CachePolicy, ModelProfile
from agent_runtime.contracts import CacheObservation, decode_json

type CacheLayoutRevision = Literal["no-breakpoint/v1", "static-developer/v1", "scoped-reference/v1"]

_STATIC_DEVELOPER: Final = "static-developer/v1"
_POLICY_REVISION: Final = "explicit-30m/v3"
_MIN_CACHE_TOKENS = 1_024
_DEFAULT_POLICY = CachePolicy()
# Offline o200k_base estimates for exact repository-owned rubric revisions. A changed rubric needs a new measurement.
_MEASURED_PREFIX_TOKENS = {
    "94abb30ee89457799c3ce9c293854fc3ffec3024dad1a6c4c5a6297a5acfbdcb": 317,
    "5e6c0cabd06b139e594a5707966b4e6f02001c27723faae57c945be9ee877bf7": 451,
    "a18b53e9560d0dff5a742946eea3eebd45b03fa360accb7c69eca44844601c8c": 286,
    "a0c5a58bc74d51b2ddfafab67d3335af301a317e7e734933c482df0c6c342412": 504,
    "59e70d564407acc092475c4f9da5e5e0ec6f4a811c7b62e801fe3cb9398dac7b": 345,
}


@dataclass(frozen=True, slots=True)
class StaticPromptCache:
    estimated_prefix_tokens: int | None
    key: str | None = None
    user_prefix: str | None = field(default=None, repr=False)
    user_suffix: str | None = field(default=None, repr=False)
    observation: CacheObservation | None = None

    @property
    def revision(self) -> CacheLayoutRevision:
        if self.key is not None and self.user_prefix is not None:
            return "scoped-reference/v1"
        return _STATIC_DEVELOPER if self.key is not None else "no-breakpoint/v1"


def cache_policy_descriptor() -> dict[str, str | int]:
    """Freeze adapter-owned cache controls independently of runtime or caller identities."""
    return {
        "policy_revision": _POLICY_REVISION,
        "mode": "explicit",
        "ttl_seconds": 1800,
        "minimum_visible_prefix_tokens": _MIN_CACHE_TOKENS,
        "estimate_method": "o200k_base/offline/v1",
        "prefix_estimate_basis": "schema-and-visible-messages/v1",
        "scope_policy": "public-static-or-explicit-authorized-reference/v1",
    }


def _digest(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _estimate_prefix(*, instructions: str, response_format: dict[str, object], user_prefix: str = "") -> int | None:
    # The provider renders the fixed Structured Outputs schema in the prefix.
    # Its exact framing is provider-owned, so this remains a non-billing estimate.
    schema = json.dumps(response_format, ensure_ascii=False, separators=(",", ":"))
    return estimate_visible_tokens("\n".join((schema, instructions, user_prefix)))


def _reusable_input_prefix(input_json: str) -> tuple[str, str] | None:
    data = decode_json(input_json)
    if not isinstance(data, dict) or data.get("mode") not in {"judge_evidence", "judge_context", "judge_answer"}:
        return None
    if "reference" not in data or "question" not in data:
        return None
    decoder = json.JSONDecoder()
    index = input_json.index("{") + 1
    # Locate the first dynamic top-level member in the original validated JSON. Splitting
    # by offsets preserves all source bytes, member order, escaping and Unicode verbatim.
    while index < len(input_json):
        index += len(input_json[index:]) - len(input_json[index:].lstrip())
        if input_json[index] in ",}":
            if input_json[index] == "}":
                return None
            index += 1
            continue
        member_start = index
        key, index = decoder.raw_decode(input_json, index)
        index += len(input_json[index:]) - len(input_json[index:].lstrip())
        if input_json[index] != ":":
            return None
        index += 1
        index += len(input_json[index:]) - len(input_json[index:].lstrip())
        if key in {"candidate", "context", "answer"}:
            return input_json[:member_start], input_json[member_start:]
        _value, index = decoder.raw_decode(input_json, index)
    return None


def select_prompt_cache(
    *,
    profile: ModelProfile,
    instructions: str,
    response_format: dict[str, object],
    input_json: str,
    policy: CachePolicy = _DEFAULT_POLICY,
) -> StaticPromptCache:
    """Select only an admitted scope and an estimated eligible visible prefix; never pad input."""
    static = select_static_prompt_cache(profile=profile, instructions=instructions, response_format=response_format)
    selected = static
    scope_hash = _digest(policy.scope) if policy.layout == "scoped-reference" and policy.scope is not None else None
    if policy.layout == "disabled":
        selected = StaticPromptCache(estimated_prefix_tokens=static.estimated_prefix_tokens)
        eligibility = "disabled"
    elif (
        profile.provider != "openai"
        or profile.profile_id not in SOL_PROFILE_IDS
        or profile.model not in {"gpt-6.1-sol", "gpt-6.2-sol"}
    ):
        selected = StaticPromptCache(estimated_prefix_tokens=static.estimated_prefix_tokens)
        eligibility = "unsupported_profile"
    elif policy.layout == "scoped-reference":
        selected = StaticPromptCache(estimated_prefix_tokens=static.estimated_prefix_tokens)
        if not policy.scope or not policy.data_reuse_allowed:
            eligibility = "scope_required"
        else:
            prefix = _reusable_input_prefix(input_json)
            tokens = (
                _estimate_prefix(instructions=instructions, response_format=response_format, user_prefix=prefix[0])
                if prefix is not None
                else None
            )
            if prefix is None:
                eligibility = "prefix_too_short"
            elif tokens is None:
                eligibility = "tokenizer_unavailable"
            elif tokens < _MIN_CACHE_TOKENS:
                selected = StaticPromptCache(estimated_prefix_tokens=tokens)
                eligibility = "prefix_too_short"
            else:
                key = _digest(
                    (
                        "scoped-reference/v1",
                        _POLICY_REVISION,
                        scope_hash,
                        profile.provider,
                        profile.profile_id,
                        profile.model,
                        profile.reasoning_effort,
                        instructions,
                        response_format,
                        prefix[0],
                    )
                )
                selected = StaticPromptCache(
                    estimated_prefix_tokens=tokens,
                    key="rag-" + key[:48],
                    user_prefix=prefix[0],
                    user_suffix=prefix[1],
                )
                eligibility = "eligible"
    else:
        if static.key is not None:
            eligibility = "eligible"
        elif (
            static.estimated_prefix_tokens is None
            and sha256(instructions.encode()).hexdigest() in _MEASURED_PREFIX_TOKENS
        ):
            eligibility = "tokenizer_unavailable"
        else:
            eligibility = "static_prefix_too_short"
    fingerprint = _digest(
        (
            cache_policy_descriptor(),
            policy.layout,
            policy.data_reuse_allowed,
            scope_hash,
            selected.revision,
            profile.provider,
            profile.profile_id,
            profile.model,
            profile.reasoning_effort,
            instructions,
            response_format,
        )
    )
    observation = CacheObservation.model_validate(
        {
            "policy_revision": _POLICY_REVISION,
            "policy_fingerprint": fingerprint,
            "requested_layout": policy.layout,
            "layout_revision": selected.revision,
            "eligibility": eligibility,
            "scope_hash": scope_hash,
            "key_hash": _digest(selected.key) if selected.key is not None else None,
            "prefix_tokens": selected.estimated_prefix_tokens,
            "suffix_tokens": estimate_visible_tokens(
                selected.user_suffix if selected.user_suffix is not None else input_json
            ),
            "estimate_method": "o200k_base/offline/v1" if selected.estimated_prefix_tokens is not None else None,
        }
    )
    return StaticPromptCache(
        estimated_prefix_tokens=selected.estimated_prefix_tokens,
        key=selected.key,
        user_prefix=selected.user_prefix,
        user_suffix=selected.user_suffix,
        observation=observation,
    )


def select_static_prompt_cache(
    *, profile: ModelProfile, instructions: str, response_format: dict[str, object]
) -> StaticPromptCache:
    """Use only an approved, measured static rubric and bind its route to the exact model and schema."""
    prompt_digest = sha256(instructions.encode()).hexdigest()
    estimate = (
        _estimate_prefix(instructions=instructions, response_format=response_format)
        if prompt_digest in _MEASURED_PREFIX_TOKENS
        else None
    )
    if (
        estimate is None
        or estimate < _MIN_CACHE_TOKENS
        or profile.provider != "openai"
        or profile.profile_id not in SOL_PROFILE_IDS
        or profile.model not in {"gpt-6.1-sol", "gpt-6.2-sol"}
    ):
        return StaticPromptCache(estimated_prefix_tokens=estimate)
    identity = (
        _STATIC_DEVELOPER,
        _POLICY_REVISION,
        "public-static-rubric",
        profile.provider,
        profile.profile_id,
        profile.model,
        profile.reasoning_effort,
        prompt_digest,
        response_format,
    )
    digest = sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return StaticPromptCache(estimated_prefix_tokens=estimate, key="rag-" + digest[:48])
