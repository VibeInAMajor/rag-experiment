"""Microsoft Agent Framework adapter for direct OpenAI Responses requests."""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx2
from agent_framework import Agent, Content, Message
from agent_framework.exceptions import ChatClientContentFilterException
from agent_framework.observability import disable_instrumentation
from agent_framework.openai import OpenAIChatClient, OpenAIChatOptions
from openai import APITimeoutError, AsyncOpenAI
from pydantic import BaseModel

from agent_runtime.adapters.input_measurement import measure_input
from agent_runtime.adapters.prompt_cache import StaticPromptCache, select_prompt_cache
from agent_runtime.configuration import CACHE_MODE, CACHE_TTL, ModelProfile
from agent_runtime.contracts import ErrorCode, QuotaObservation, Usage, decode_json
from agent_runtime.runtime import FailureStage, ProviderObservation, RuntimeFailure

_BASE_URL = "https://api.openai.com/v1"
_RESPONSES_URL = f"{_BASE_URL}/responses"
_REQUEST_ID = re.compile(r"req_[a-zA-Z0-9_-]{1,120}")
_MODEL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}")
_CACHE_BREAKPOINT = {"mode": "explicit"}


class MafOpenAIRuntime:
    """Run a fresh MAF agent against the fixed Responses endpoint."""

    def __init__(self, *, transport_factory: Callable[[], httpx2.AsyncBaseTransport] | None = None) -> None:
        self._transport_factory = transport_factory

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
        """Return the MAF agent's output text for independent application validation."""
        response_format: dict[str, object] = {
            "type": "json_schema",
            "name": output_schema.__name__,
            "schema": output_schema.model_json_schema(),
            "strict": True,
        }
        options: OpenAIChatOptions[None] = {
            "response_format": response_format,
            "store": False,
            "background": False,
            "truncation": "disabled",
            "reasoning": {"effort": profile.reasoning_effort},
            "max_tokens": profile.max_output_tokens,
            "service_tier": "default",
            "prompt_cache_options": {"mode": CACHE_MODE, "ttl": CACHE_TTL},
        }
        cache = select_prompt_cache(
            profile=profile,
            instructions=instructions,
            response_format=response_format,
            input_json=input_json,
            policy=observation.cache_policy,
        )
        if cache.key is not None:
            options["prompt_cache_key"] = cache.key
        try:
            disable_instrumentation()
            transport = (
                self._transport_factory() if self._transport_factory else httpx2.AsyncHTTPTransport(trust_env=False)
            )
            guard = _ResponsesTransport(
                transport=transport,
                profile=profile,
                response_format=response_format,
                instructions=instructions,
                input_json=input_json,
                observation=observation,
                api_key=api_key,
                cache=cache,
            )
            async with (
                httpx2.AsyncClient(transport=guard, follow_redirects=False, trust_env=False) as http,
                AsyncOpenAI(
                    api_key=api_key,
                    base_url=_BASE_URL,
                    admin_api_key="",
                    organization="",
                    project="",
                    webhook_secret="",
                    default_headers={"Authorization": f"Bearer {api_key}"},
                    max_retries=0,
                    timeout=profile.timeout_seconds,
                    http_client=http,
                ) as sdk,
            ):
                client: OpenAIChatClient[OpenAIChatOptions[None]] = OpenAIChatClient(
                    model=profile.model,
                    async_client=sdk,
                    function_invocation_configuration={"enabled": False},
                )
                if cache.key is None:
                    agent = Agent(client=client, instructions=instructions)
                    response = await agent.run(input_json, options=options)
                else:
                    rubric = Content.from_text(
                        instructions, additional_properties={"core": {"prompt_cache_breakpoint": _CACHE_BREAKPOINT}}
                    )
                    if cache.user_prefix is not None and cache.user_suffix is not None:
                        user = Message(
                            role="user",
                            contents=[
                                Content.from_text(
                                    cache.user_prefix,
                                    additional_properties={"core": {"prompt_cache_breakpoint": _CACHE_BREAKPOINT}},
                                ),
                                Content.from_text(cache.user_suffix),
                            ],
                        )
                    else:
                        user = Message(role="user", contents=input_json)
                    messages = [Message(role="developer", contents=[rubric]), user]
                    agent = Agent(client=client)
                    response = await agent.run(messages, options=options)
                output = response.text
                if api_key in output:
                    raise RuntimeFailure(ErrorCode.INVALID_OUTPUT)
                return output
        except Exception as exc:
            raise RuntimeFailure(_error_code(exc)) from None


class _ResponsesTransport(httpx2.AsyncBaseTransport):
    def __init__(
        self,
        *,
        transport: httpx2.AsyncBaseTransport,
        profile: ModelProfile,
        response_format: dict[str, object],
        instructions: str,
        input_json: str,
        observation: ProviderObservation,
        api_key: str,
        cache: StaticPromptCache,
    ) -> None:
        self._transport = transport
        self._profile = profile
        self._response_format = response_format
        self._instructions = instructions
        self._input_json = input_json
        self._observation = observation
        self._api_key = api_key
        self._cache = cache

    async def aclose(self) -> None:
        await self._transport.aclose()

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        stage: FailureStage = "request_guard"
        try:
            request = self._guarded_request(request)
            self._observation.requests += 1
            stage = "transport"
            self._observation.record_stage("provider")
            response = await self._transport.handle_async_request(request)
            stage = "provider_response"
            self._observation.record_stage("provider_response")
            return await self._read_response(response)
        except Exception as exc:
            # MAF can log the SDK exception at debug level. Sanitize before it crosses into the SDK.
            self._observation.failure_stage = stage
            raise RuntimeFailure(_error_code(exc)) from None

    async def _read_response(self, response: httpx2.Response) -> httpx2.Response:
        try:
            correlation_id = _safe_metadata(response.headers.get("x-request-id"), _REQUEST_ID, self._api_key)
            self._observation.correlation_id = correlation_id
            self._observation.quota = _reported_quota(response.headers)
            if response.status_code == 429:
                if self._observation.on_provider_error is not None:
                    try:
                        body = await _read_bounded(response, limit=self._profile.max_response_bytes)
                    except Exception as exc:
                        self._observation.record_provider_error(
                            response.status_code, None, _body_unavailable(response, exc)
                        )
                    else:
                        self._observation.record_provider_error(response.status_code, body)
                raise RuntimeFailure(ErrorCode.RATE_LIMITED)
            try:
                body = await _read_bounded(response, limit=self._profile.max_response_bytes)
            except Exception as exc:
                self._observation.record_provider_error(response.status_code, None, _body_unavailable(response, exc))
                raise
            if not response.is_success:
                self._observation.record_provider_error(response.status_code, body)
                _reject_http_error(response.status_code, body)
            self._check_response(body, http_status=response.status_code)
            headers = {"content-type": "application/json"}
            if correlation_id is not None:
                headers["x-request-id"] = correlation_id
            return httpx2.Response(response.status_code, headers=headers, content=body)
        finally:
            await response.aclose()

    def _guarded_request(self, request: httpx2.Request) -> httpx2.Request:
        if self._observation.requests or request.method != "POST" or request.url != _RESPONSES_URL:
            raise RuntimeFailure(ErrorCode.PRIVACY_POLICY)
        if self._api_key in self._input_json or self._api_key in self._instructions:
            raise RuntimeFailure(ErrorCode.PRIVACY_POLICY)
        current_cache = select_prompt_cache(
            profile=self._profile,
            instructions=self._instructions,
            response_format=self._response_format,
            input_json=self._input_json,
            policy=self._observation.cache_policy,
        )
        if current_cache != self._cache:
            raise RuntimeFailure(ErrorCode.PRIVACY_POLICY)
        payload = _decode_object(request.content, error=ErrorCode.PRIVACY_POLICY)
        # MAF requests encrypted reasoning for stateless replay, which this one-shot agent never uses.
        include = payload.pop("include", None)
        required: dict[str, object] = {
            "background": False,
            "input": [
                {"type": "message", "role": "user", "content": [{"type": "input_text", "text": self._input_json}]}
            ],
            "max_output_tokens": self._profile.max_output_tokens,
            "model": self._profile.model,
            "prompt_cache_options": {"mode": CACHE_MODE, "ttl": CACHE_TTL},
            "reasoning": {"effort": self._profile.reasoning_effort},
            "service_tier": "default",
            "store": False,
            "stream": False,
            "text": {"format": self._response_format},
            "truncation": "disabled",
        }
        if self._cache.key is None:
            required["instructions"] = self._instructions
        else:
            required["prompt_cache_key"] = self._cache.key
            user_content: list[dict[str, object]] = [{"type": "input_text", "text": self._input_json}]
            if self._cache.user_prefix is not None and self._cache.user_suffix is not None:
                user_content = [
                    {
                        "type": "input_text",
                        "text": self._cache.user_prefix,
                        "prompt_cache_breakpoint": _CACHE_BREAKPOINT,
                    },
                    {"type": "input_text", "text": self._cache.user_suffix},
                ]
            required["input"] = [
                {
                    "type": "message",
                    "role": "developer",
                    "content": [
                        {"type": "input_text", "text": self._instructions, "prompt_cache_breakpoint": _CACHE_BREAKPOINT}
                    ],
                },
                {"type": "message", "role": "user", "content": user_content},
            ]
        if (
            payload != required
            or any(payload.get(key) is not False for key in ("background", "store", "stream"))
            or include not in (None, ["reasoning.encrypted_content"])
        ):
            raise RuntimeFailure(ErrorCode.PRIVACY_POLICY)
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        self._observation.wire_request_bytes = len(encoded)
        self._observation.estimated_cache_prefix_tokens = self._cache.estimated_prefix_tokens
        self._observation.cache_layout_revision = self._cache.revision
        self._observation.cache = self._cache.observation
        self._observation.input_measurement = measure_input(
            payload=payload,
            wire=encoded,
            instructions=self._instructions,
            input_json=self._input_json,
        )
        if len(encoded) > self._profile.max_input_tokens:
            raise RuntimeFailure(ErrorCode.INVALID_INPUT)
        # The SDK also reads OPENAI_CUSTOM_HEADERS. Construct the wire headers explicitly.
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        return httpx2.Request(
            request.method, request.url, content=encoded, headers=headers, extensions=request.extensions
        )

    def _check_response(self, body: bytes, *, http_status: int) -> None:
        payload = _decode_object(body, error=ErrorCode.INVALID_OUTPUT)
        self._observation.model = _safe_metadata(payload.get("model"), _MODEL_ID, self._api_key)
        self._observation.usage = _reported_usage(payload.get("usage"))
        if payload.get("store", False) is not False:
            raise RuntimeFailure(ErrorCode.PRIVACY_POLICY)
        status = payload.get("status")
        if status == "failed" or payload.get("error") is not None:
            self._observation.record_provider_error(http_status, body)
            raise RuntimeFailure(ErrorCode.PROVIDER_FAILURE)
        if status == "cancelled":
            raise RuntimeFailure(ErrorCode.CANCELLED)
        incomplete_reason = _mapping(payload.get("incomplete_details")).get("reason")
        if incomplete_reason == "content_filter":
            raise RuntimeFailure(ErrorCode.REFUSAL)
        if status != "completed" or payload.get("incomplete_details") is not None:
            raise RuntimeFailure(ErrorCode.INCOMPLETE_OUTPUT)
        _validate_output_items(payload.get("output"))


async def _read_bounded(response: httpx2.Response, *, limit: int) -> bytes:
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise RuntimeFailure(ErrorCode.PROVIDER_FAILURE)
    data = bytearray()
    async for chunk in response.aiter_bytes():
        if len(chunk) > limit - len(data):
            raise RuntimeFailure(ErrorCode.RESPONSE_TOO_LARGE)
        data.extend(chunk)
    return bytes(data)


def _body_unavailable(response: httpx2.Response, error: Exception) -> str:
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        return "unsupported_content_encoding"
    if isinstance(error, RuntimeFailure) and error.code == ErrorCode.RESPONSE_TOO_LARGE:
        return "response_too_large"
    return "response_read_failed"


def _reject_http_error(status: int, body: bytes) -> None:
    if status == 400:
        error = _mapping(_decode_object(body, error=ErrorCode.PROVIDER_FAILURE).get("error"))
        if error.get("code") == "content_filter":
            raise RuntimeFailure(ErrorCode.REFUSAL)
    raise RuntimeFailure(ErrorCode.PROVIDER_FAILURE)


def _validate_output_items(value: object) -> None:
    if not isinstance(value, list):
        raise RuntimeFailure(ErrorCode.INVALID_OUTPUT)
    text_parts = 0
    for item in map(_mapping, value):
        if item.get("type") == "reasoning":
            continue
        if item.get("type") != "message" or item.get("role") != "assistant":
            raise RuntimeFailure(ErrorCode.INVALID_OUTPUT)
        if item.get("status") != "completed":
            raise RuntimeFailure(ErrorCode.INCOMPLETE_OUTPUT)
        content = item.get("content")
        if not isinstance(content, list):
            raise RuntimeFailure(ErrorCode.INVALID_OUTPUT)
        for part in map(_mapping, content):
            if part.get("type") == "refusal":
                raise RuntimeFailure(ErrorCode.REFUSAL)
            if part.get("type") != "output_text" or not isinstance(part.get("text"), str):
                raise RuntimeFailure(ErrorCode.INVALID_OUTPUT)
            text_parts += 1
    if text_parts != 1:
        raise RuntimeFailure(ErrorCode.INVALID_OUTPUT)


def _decode_object(data: bytes, *, error: ErrorCode) -> dict[str, object]:
    try:
        value = decode_json(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise RuntimeFailure(error) from None
    if not isinstance(value, dict):
        raise RuntimeFailure(error)
    return value


def _safe_metadata(value: object, pattern: re.Pattern[str], secret: str) -> str | None:
    if isinstance(value, str) and pattern.fullmatch(value) and secret not in value:
        return value
    return None


def _header_count(value: str | None) -> int | None:
    if value is None or len(value) > 16 or re.fullmatch(r"[0-9]+", value) is None:
        return None
    count = int(value)
    return count if count <= 2**53 - 1 else None


def _reset_seconds(value: str | None) -> float | None:
    if value is None or not 1 <= len(value) <= 64:
        return None
    parts = re.findall(r"([0-9]+(?:\.[0-9]+)?)(ms|s|m|h)", value)
    if not parts or "".join(number + unit for number, unit in parts) != value:
        return None
    units = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}
    if len({unit for _number, unit in parts}) != len(parts):
        return None
    seconds = sum(float(number) * units[unit] for number, unit in parts)
    return seconds if 0 <= seconds <= 86400 else None


def _retry_after(value: str | None) -> float | None:
    if value is None or not 1 <= len(value) <= 80:
        return None
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
        seconds = float(value)
    else:
        try:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                return None
            seconds = max(0.0, (date - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None
    return seconds if 0 <= seconds <= 86400 else None


def _reported_quota(headers: httpx2.Headers) -> QuotaObservation | None:
    values: dict[str, int | float | None] = {
        "request_limit": _header_count(headers.get("x-ratelimit-limit-requests")),
        "request_remaining": _header_count(headers.get("x-ratelimit-remaining-requests")),
        "token_limit": _header_count(headers.get("x-ratelimit-limit-tokens")),
        "token_remaining": _header_count(headers.get("x-ratelimit-remaining-tokens")),
        "reset_requests_seconds": _reset_seconds(headers.get("x-ratelimit-reset-requests")),
        "reset_tokens_seconds": _reset_seconds(headers.get("x-ratelimit-reset-tokens")),
        "retry_after_seconds": _retry_after(headers.get("retry-after")),
    }
    for name in ("request", "token"):
        limit, remaining = values[f"{name}_limit"], values[f"{name}_remaining"]
        if limit is not None and remaining is not None and remaining > limit:
            values[f"{name}_remaining"] = None
    if all(value is None for value in values.values()):
        return None
    return QuotaObservation.model_validate({key: value for key, value in values.items() if value is not None})


def _mapping(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _reported_usage(value: object) -> Usage | None:
    if not isinstance(value, dict):
        return None
    input_tokens = _token_count(value.get("input_tokens"))
    output_tokens = _token_count(value.get("output_tokens"))
    details = _mapping(value.get("input_tokens_details"))
    read = _token_count(details.get("cached_tokens"))
    write = _token_count(details.get("cache_write_tokens"))
    invalid_cache_accounting = (
        (details.get("cached_tokens") is not None and read is None)
        or (details.get("cache_write_tokens") is not None and write is None)
        or (input_tokens is not None and (read or 0) + (write or 0) > input_tokens)
    )
    ttl_details = _mapping(details.get("cache_write_tokens_details"))
    # The exact request guard permits only 30-minute writes. An unexpected TTL has no bound tariff here.
    if ttl_details and (
        set(ttl_details) - {"ttl_12h_tokens", "ttl_30m_tokens"}
        or _token_count(ttl_details.get("ttl_12h_tokens")) != 0
        or _token_count(ttl_details.get("ttl_30m_tokens")) != write
    ):
        invalid_cache_accounting = True
    if details.get("cache_write_tokens_details") is not None and not isinstance(
        details["cache_write_tokens_details"], dict
    ):
        invalid_cache_accounting = True
    raw_reasoning = _mapping(value.get("output_tokens_details")).get("reasoning_tokens")
    reasoning = _token_count(raw_reasoning)
    invalid_reasoning = raw_reasoning is not None and (
        reasoning is None or output_tokens is None or reasoning > output_tokens
    )
    return Usage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        reasoning_tokens=reasoning
        if reasoning is not None and output_tokens is not None and reasoning <= output_tokens
        else None,
        cached_input_tokens=read if input_tokens is not None and not invalid_cache_accounting else None,
        cached_write_input_tokens=write if input_tokens is not None and not invalid_cache_accounting else None,
        invalid_cache_accounting=invalid_cache_accounting,
        invalid_reasoning_accounting=invalid_reasoning,
    )


def _token_count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value <= 2**53 - 1 else None


def _error_code(error: BaseException) -> ErrorCode:
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, RuntimeFailure):
            return cause.code
        if isinstance(cause, (APITimeoutError, httpx2.TimeoutException)):
            return ErrorCode.TIMEOUT
        if isinstance(cause, ChatClientContentFilterException):
            return ErrorCode.REFUSAL
        cause = cause.__cause__
    return ErrorCode.PROVIDER_FAILURE
