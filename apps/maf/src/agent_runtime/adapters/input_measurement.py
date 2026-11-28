"""Redacted SDK-wire composition and optional, strictly offline token estimates."""

import base64
import json
import os
import tempfile
from functools import lru_cache
from hashlib import sha1, sha256
from pathlib import Path

import tiktoken

from agent_runtime.contracts import InputMeasurement, decode_json

_ENCODING_URL = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
_ENCODING_HASH = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
_MAX_ENCODING_BYTES = 4 * 1024 * 1024
# The pinned tiktoken 0.14.0 o200k_base pattern; constructing Encoding directly avoids
# get_encoding()'s implicit asset download when its cache disappears or is invalid.
_PATTERN = "|".join(
    (
        r"[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]*[\p{Ll}\p{Lm}\p{Lo}\p{M}]+(?i:'s|'t|'re|'ve|'m|'ll|'d)?",
        r"[^\r\n\p{L}\p{N}]?[\p{Lu}\p{Lt}\p{Lm}\p{Lo}\p{M}]+[\p{Ll}\p{Lm}\p{Lo}\p{M}]*(?i:'s|'t|'re|'ve|'m|'ll|'d)?",
        r"\p{N}{1,3}",
        r" ?[^\s\p{L}\p{N}]+[\r\n/]*",
        r"\s*[\r\n]+",
        r"\s+(?!\S)",
        r"\s+",
    )
)


def _encoding_path() -> Path | None:
    directory = os.environ.get("TIKTOKEN_CACHE_DIR", os.environ.get("DATA_GYM_CACHE_DIR"))
    if directory == "":
        return None
    root = Path(directory) if directory is not None else Path(tempfile.gettempdir()) / "data-gym-cache"
    return root / sha1(_ENCODING_URL.encode(), usedforsecurity=False).hexdigest()


@lru_cache(maxsize=4)
def _local_encoding(path: Path | None) -> tiktoken.Encoding | None:
    if path is None:
        return None
    try:
        with path.open("rb") as source:
            raw = source.read(_MAX_ENCODING_BYTES + 1)
        if len(raw) > _MAX_ENCODING_BYTES or sha256(raw).hexdigest() != _ENCODING_HASH:
            return None
        ranks = {
            base64.b64decode(token, validate=True): int(rank)
            for line in raw.splitlines()
            for token, rank in (line.split(),)
        }
        return tiktoken.Encoding(
            name="o200k_base",
            pat_str=_PATTERN,
            mergeable_ranks=ranks,
            special_tokens={"<|endoftext|>": 199999, "<|endofprompt|>": 200018},
        )
    except (OSError, ValueError):
        return None


def estimate_visible_tokens(text: str) -> int | None:
    """Estimate visible text with verified cached o200k bytes, without network or billing claims."""
    encoding = _local_encoding(_encoding_path())
    return len(encoding.encode_ordinary(text)) if encoding is not None else None


def _render(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def measure_input(
    *,
    payload: dict[str, object],
    wire: bytes,
    instructions: str,
    input_json: str,
) -> InputMeasurement:
    """Measure the admitted physical wire; nested components overlap and are not additive."""
    text = payload.get("text")
    schema = _render(text.get("format")) if isinstance(text, dict) else ""
    data = decode_json(input_json)
    inputs = data if isinstance(data, dict) else {}
    components = {
        "instructions": instructions,
        "schema": schema,
        "input": input_json,
    }
    references = {key: inputs[key] for key in ("reference", "sources", "scope") if key in inputs}
    if references:
        components["reference"] = _render(references)
    for name in ("candidate", "context", "answer"):
        if name in inputs:
            components[name] = _render(inputs[name])
    byte_counts = {f"{name}_bytes": len(value.encode("utf-8")) for name, value in components.items()}
    estimates = {f"{name}_tokens": estimate_visible_tokens(value) for name, value in components.items()}
    controls = {key: value for key, value in payload.items() if key not in {"instructions", "input", "text"}}
    # Request-control estimates exclude message text and schema. JSON framing and escaping
    # are represented by the independently measured byte residual, not a billing identity.
    estimates["control_tokens"] = estimate_visible_tokens(_render(controls))
    total = estimate_visible_tokens(wire.decode("utf-8"))
    return InputMeasurement.model_validate(
        {
            "schema_version": 1,
            "wire_bytes": len(wire),
            **byte_counts,
            "control_bytes": max(
                0, len(wire) - sum(byte_counts[f"{key}_bytes"] for key in ("instructions", "schema", "input"))
            ),
            **estimates,
            "estimated_input_tokens": total if total is not None else len(wire),
            "token_estimate_method": "o200k_base/offline/v1" if total is not None else "utf8-upper-bound/v1",
            "estimates_additive": False,
            "billable": False,
        }
    )
