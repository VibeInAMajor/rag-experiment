"""Select an explicitly measured cache prefix consisting only of a public static rubric."""

import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Final, Literal

from agent_runtime.configuration import SOL_PROFILE_IDS, ModelProfile

type CacheLayoutRevision = Literal["no-breakpoint/v1", "static-developer/v1"]

_STATIC_DEVELOPER: Final = "static-developer/v1"
_MIN_CACHE_TOKENS = 1_024
# Offline o200k_base estimates for exact repository-owned rubric revisions. A changed rubric needs a new measurement.
_MEASURED_PREFIX_TOKENS = {
    "94abb30ee89457799c3ce9c293854fc3ffec3024dad1a6c4c5a6297a5acfbdcb": 317,
    "5e6c0cabd06b139e594a5707966b4e6f02001c27723faae57c945be9ee877bf7": 451,
    "a18b53e9560d0dff5a742946eea3eebd45b03fa360accb7c69eca44844601c8c": 286,
    "59e70d564407acc092475c4f9da5e5e0ec6f4a811c7b62e801fe3cb9398dac7b": 345,
}


@dataclass(frozen=True, slots=True)
class StaticPromptCache:
    estimated_prefix_tokens: int | None
    key: str | None = None

    @property
    def revision(self) -> CacheLayoutRevision:
        return _STATIC_DEVELOPER if self.key is not None else "no-breakpoint/v1"


def select_static_prompt_cache(
    *, profile: ModelProfile, instructions: str, response_format: dict[str, object]
) -> StaticPromptCache:
    """Use only an approved, measured static rubric and bind its route to the exact model and schema."""
    prompt_digest = sha256(instructions.encode()).hexdigest()
    estimate = _MEASURED_PREFIX_TOKENS.get(prompt_digest)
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
