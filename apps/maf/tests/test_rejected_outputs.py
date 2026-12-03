import asyncio
import json
import os
from dataclasses import replace
from hashlib import sha256
from io import BytesIO, TextIOWrapper
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest

from agent_runtime import cli, rejected_outputs, runtime
from agent_runtime.adapters.maf_openai import MafOpenAIRuntime
from agent_runtime.configuration import RunPolicy, load_profiles
from agent_runtime.contracts import ErrorCode, InvocationRequest, InvocationResult, Usage
from agent_runtime.rejected_outputs import RejectedOutputStore, read_rejected_output, request_binding
from agent_runtime.runtime import AgentApplication, AgentRuntime, ProviderObservation

_PROVIDER_MESSAGE = "private-provider-error-message-sentinel"

_KEY = "offline-key-sentinel"
_RAW = '{"marker":"UPPERCASE","quote":"private-raw-output-sentinel"}'
_POLICY = RunPolicy(allow_external=True, data_classification="synthetic")
_REQUEST = InvocationRequest(
    schema_version=1,
    request_id="rejected-test",
    agent_id="structured-smoke",
    profile_id="semantic-review",
    input={"text": "original-request-evidence-sentinel"},
)


def _private_directory(tmp_path: Path) -> Path:
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    return directory


def _invoke(directory: Path, *, raw: str = _RAW) -> tuple[AgentApplication, RejectedOutputStore, InvocationResult]:
    port = AsyncMock(spec=AgentRuntime)

    async def respond(*, observation: ProviderObservation, **kwargs: object) -> str:
        observation.requests = 1
        observation.model = "gpt-6.1-sol"
        observation.usage = Usage(input_tokens=50, output_tokens=20)
        return raw

    port.invoke.side_effect = respond
    application = AgentApplication(Mock(return_value=port), load_profiles({}))
    store = RejectedOutputStore(directory)
    result = asyncio.run(
        application.invoke(_REQUEST, policy=_POLICY, environ={"OPENAI_API_KEY": _KEY}, rejected_outputs=store)
    )
    assert result.error is not None and result.error.code == ErrorCode.INVALID_OUTPUT
    assert result.output is None and result.metadata.requests == 1
    assert result.metadata.estimated_cost_usd is not None
    assert _RAW not in result.model_dump_json()
    return application, store, result


def _provider_invoke(
    directory: Path,
    *,
    status: int = 400,
    body: bytes | None = None,
    capture: bool = True,
    encoding: str | None = None,
) -> tuple[AgentApplication, RejectedOutputStore | None, InvocationResult, ProviderObservation]:
    error_body = (
        body
        if body is not None
        else json.dumps(
            {"error": {"message": _PROVIDER_MESSAGE, "code": "invalid_json_schema", "param": "text.format.schema"}}
        ).encode()
    )

    def handler(_request: httpx2.Request) -> httpx2.Response:
        headers = {"x-request-id": "req_private_http_capture"}
        if encoding is not None:
            headers["content-encoding"] = encoding
        return httpx2.Response(status, headers=headers, stream=httpx2.ByteStream(error_body))

    adapter = MafOpenAIRuntime(transport_factory=lambda: httpx2.MockTransport(handler))
    application = AgentApplication(lambda: adapter, load_profiles({}))
    store = RejectedOutputStore(directory) if capture else None
    observed = ProviderObservation()
    result = asyncio.run(
        application.invoke(
            _REQUEST, policy=_POLICY, environ={"OPENAI_API_KEY": _KEY}, observation=observed, rejected_outputs=store
        )
    )
    return application, store, result, observed


@pytest.mark.parametrize(
    "status,body",
    [
        (400, None),
        (400, b"malformed private-provider-error-message-sentinel"),
        (503, b'{"error":{"code":"server_error"}}'),
    ],
)
def test_actual_sdk_http_error_is_only_in_bound_private_diagnostic(
    tmp_path: Path,
    status: int,
    body: bytes | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    directory = _private_directory(tmp_path)
    application, store, result, observed = _provider_invoke(directory, status=status, body=body)
    assert result.error is not None and result.error.code is ErrorCode.PROVIDER_FAILURE
    assert result.metadata.requests == 1 and result.metadata.retries == 0
    assert result.metadata.usage is None and result.metadata.estimated_cost_usd is None
    assert result.metadata.estimated_max_cost_usd == load_profiles({})[_REQUEST.profile_id].estimated_max_cost_usd
    assert observed.on_provider_error is None
    assert store is not None and store.receipt is not None and store.receipt["status"] == "captured"
    (artifact,) = directory.iterdir()
    record = json.loads(artifact.read_bytes())
    assert record["kind"] == "provider-http-error" and record["http_status"] == status
    assert record["binding_sha256"] == request_binding(
        _REQUEST, agent=runtime._select_agent(_REQUEST), profile=load_profiles({})[_REQUEST.profile_id]
    )
    assert record["raw_body"] is not None and record["body_unavailable"] is None
    assert sha256(record["raw_body"].encode()).hexdigest() == record["body_sha256"]
    if body is None:
        assert json.loads(record["raw_body"])["error"]["code"] == "invalid_json_schema"
        assert json.loads(record["raw_body"])["error"]["param"] == "text.format.schema"
    assert _PROVIDER_MESSAGE not in result.model_dump_json() + caplog.text + json.dumps(
        observed.diagnostic_metadata(succeeded=False)
    )
    assert "original-request-evidence-sentinel" not in artifact.read_text()
    assert _KEY not in artifact.read_text()
    with pytest.raises(ValueError, match="not replayable"):
        read_rejected_output(artifact, binding=record["binding_sha256"], max_response_bytes=1_048_576)
    with pytest.raises(ValueError, match="not replayable"):
        application.replay_rejected_output(_REQUEST, artifact=artifact)


@pytest.mark.parametrize("status", [200, 400, 429])
def test_encoding_failure_preserves_actual_status_without_claiming_a_body(tmp_path: Path, status: int) -> None:
    directory = _private_directory(tmp_path)
    _, store, result, _ = _provider_invoke(directory, status=status, encoding="gzip")
    assert result.error is not None
    assert result.error.code is (ErrorCode.RATE_LIMITED if status == 429 else ErrorCode.PROVIDER_FAILURE)
    assert result.metadata.requests == 1 and result.metadata.retries == 0
    assert store is not None and store.receipt is not None and store.receipt["status"] == "captured"
    (artifact,) = directory.iterdir()
    record = json.loads(artifact.read_bytes())
    assert record["http_status"] == status and record["raw_body"] is None and record["body_sha256"] is None
    assert record["body_unavailable"] == "unsupported_content_encoding"


def test_non_utf8_provider_body_is_explicitly_unavailable(tmp_path: Path) -> None:
    directory = _private_directory(tmp_path)
    _, store, result, _ = _provider_invoke(directory, body=b"\xff\xfe\x00")
    assert result.error is not None and result.error.code is ErrorCode.PROVIDER_FAILURE
    assert store is not None and store.receipt is not None and store.receipt["status"] == "captured"
    record = json.loads(next(directory.iterdir()).read_bytes())
    assert record["http_status"] == 400 and record["body_unavailable"] == "non_utf8_body"
    assert record["raw_body"] is None and record["body_sha256"] is None


def test_oversize_provider_error_keeps_http_status_without_retaining_partial_body(tmp_path: Path) -> None:
    directory = _private_directory(tmp_path)
    limit = load_profiles({})[_REQUEST.profile_id].max_response_bytes
    _, store, result, _ = _provider_invoke(directory, body=b"x" * (limit + 1))
    assert result.error is not None and result.error.code is ErrorCode.RESPONSE_TOO_LARGE
    assert result.metadata.requests == 1 and result.metadata.retries == 0
    assert store is not None and store.receipt is not None and store.receipt["status"] == "captured"
    record = json.loads(next(directory.iterdir()).read_bytes())
    assert record["http_status"] == 400 and record["body_unavailable"] == "response_too_large"
    assert record["raw_body"] is None and record["body_sha256"] is None


def test_provider_error_stream_failure_is_explicit_and_does_not_leak_exception(tmp_path: Path) -> None:
    class BrokenStream(httpx2.AsyncByteStream):
        async def __aiter__(self):
            yield b"partial body"
            raise httpx2.ReadError(_KEY + _PROVIDER_MESSAGE)

    directory = _private_directory(tmp_path)
    adapter = MafOpenAIRuntime(
        transport_factory=lambda: httpx2.MockTransport(lambda _: httpx2.Response(400, stream=BrokenStream()))
    )
    store = RejectedOutputStore(directory)
    app = AgentApplication(lambda: adapter, load_profiles({}))
    result = asyncio.run(app.invoke(_REQUEST, policy=_POLICY, environ={"OPENAI_API_KEY": _KEY}, rejected_outputs=store))
    assert result.error is not None and result.error.code is ErrorCode.PROVIDER_FAILURE
    assert result.metadata.requests == 1 and store.receipt is not None and store.receipt["status"] == "captured"
    (artifact,) = directory.iterdir()
    record = json.loads(artifact.read_bytes())
    assert record["http_status"] == 400 and record["body_unavailable"] == "response_read_failed"
    assert record["raw_body"] is None and record["body_sha256"] is None
    assert _KEY not in artifact.read_text() + result.model_dump_json()


def test_http200_provider_failed_payload_preserves_usage_and_error(tmp_path: Path) -> None:
    directory = _private_directory(tmp_path)
    body = json.dumps(
        {
            "status": "failed",
            "error": {"code": "server_error", "message": _PROVIDER_MESSAGE},
            "model": "gpt-6.1-sol",
            "usage": {"input_tokens": 50, "output_tokens": 20},
            "store": False,
        }
    ).encode()
    _, store, result, _ = _provider_invoke(directory, status=200, body=body)
    assert result.error is not None and result.error.code is ErrorCode.PROVIDER_FAILURE
    assert result.metadata.usage is not None and result.metadata.usage.input_tokens == 50
    assert result.metadata.estimated_cost_usd is not None
    assert store is not None and store.receipt is not None and store.receipt["status"] == "captured"
    record = json.loads(next(directory.iterdir()).read_bytes())
    assert record["http_status"] == 200 and record["raw_body"] == body.decode()


@pytest.mark.parametrize("encoding", ["plain", "unicode", "nested", "deep_nested", "truncated"])
def test_http_error_credential_filter_handles_nested_escaped_and_malformed_data(tmp_path: Path, encoding: str) -> None:
    directory = _private_directory(tmp_path)
    secret = _KEY if encoding == "plain" else _KEY.replace("o", r"\u006f")
    body = json.dumps({"error": {"message": secret}})
    if encoding in {"nested", "deep_nested"}:
        for _ in range(3 if encoding == "nested" else 12):
            body = json.dumps(body)
    if encoding == "truncated":
        body = body[:-2]
    _, store, result, _ = _provider_invoke(directory, body=body.encode())
    assert result.error is not None and result.error.code is ErrorCode.PROVIDER_FAILURE
    assert result.metadata.requests == 1 and result.metadata.retries == 0
    assert store is not None and store.receipt == {"status": "privacy_blocked"}
    assert list(directory.iterdir()) == []


def test_provider_capture_off_and_storage_failure_preserve_original_outcome(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = _private_directory(tmp_path)
    _, store, disabled, _ = _provider_invoke(directory, capture=False)
    assert store is None and list(directory.iterdir()) == []
    monkeypatch.setattr(
        RejectedOutputStore, "capture_provider_error", Mock(side_effect=RuntimeError(_PROVIDER_MESSAGE))
    )
    _, store, failed, _ = _provider_invoke(directory)
    assert store is not None and store.receipt == {"status": "unavailable"}
    assert failed.error == disabled.error and failed.metadata.requests == disabled.metadata.requests == 1
    assert (
        failed.metadata.retries == 0
        and failed.metadata.estimated_max_cost_usd == disabled.metadata.estimated_max_cost_usd
    )
    assert list(directory.iterdir()) == []


def test_provider_http_artifact_cli_receipt_is_hash_only_and_replay_is_never_admitted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfdbinary: pytest.CaptureFixture[bytes],
) -> None:
    directory = _private_directory(tmp_path)
    adapter = MafOpenAIRuntime(
        transport_factory=lambda: httpx2.MockTransport(
            lambda _: httpx2.Response(
                400, json={"error": {"code": "invalid_json_schema", "message": _PROVIDER_MESSAGE}}
            )
        )
    )
    monkeypatch.setattr(cli, "create_runtime", lambda: adapter)
    monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(_REQUEST.model_dump_json().encode())))
    monkeypatch.setenv("OPENAI_API_KEY", _KEY)
    monkeypatch.delenv("MAF_OPERATIONS_DIAGNOSTICS", raising=False)
    assert (
        cli.main(["--allow-external", "--data-classification", "synthetic", "--rejected-output-dir", str(directory)])
        == 1
    )
    captured = capfdbinary.readouterr()
    assert captured.err.startswith(b"maf-rejected-output ")
    receipt = json.loads(captured.err.split(b" ", 1)[1])
    assert set(receipt) == {"status", "artifact_sha256", "binding_sha256"} and receipt["status"] == "captured"
    assert (
        _PROVIDER_MESSAGE.encode() not in captured.out + captured.err
        and _KEY.encode() not in captured.out + captured.err
    )
    assert str(directory).encode() not in captured.out + captured.err
    (artifact,) = directory.iterdir()
    monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(_REQUEST.model_dump_json().encode())))
    monkeypatch.delenv("OPENAI_API_KEY")
    monkeypatch.setattr(cli, "create_runtime", Mock(side_effect=AssertionError("Replay must not invoke provider")))
    assert cli.main(["--replay-rejected-output", str(artifact)]) == 1
    replayed = capfdbinary.readouterr()
    replay = json.loads(replayed.out)
    assert replay["admitted_as_judgment"] is False and replay["physical_requests"] == 0
    assert replay["validation"] == "unavailable" and replayed.err == b""
    assert _PROVIDER_MESSAGE.encode() not in replayed.out and _KEY.encode() not in replayed.out


def test_rejected_output_round_trip_revalidates_offline_and_never_admits_a_judgment(tmp_path: Path) -> None:
    directory = _private_directory(tmp_path)
    _, store, _ = _invoke(directory)
    (artifact,) = directory.iterdir()
    record = json.loads(artifact.read_bytes())
    assert record["raw_output"] == _RAW
    assert "original-request-evidence-sentinel" not in artifact.read_text()
    assert store.receipt is not None and store.receipt["status"] == "captured"
    factory = Mock(side_effect=AssertionError("Offline replay must not create a provider"))
    replay = AgentApplication(factory, load_profiles({})).replay_rejected_output(_REQUEST, artifact=artifact)
    assert replay["validation"] == "rejected"
    assert replay["error_code"] == "INVALID_OUTPUT"
    assert replay["physical_requests"] == 0 and replay["admitted_as_judgment"] is False
    assert replay["original_validator_sha256"] == replay["validator_sha256"]
    assert "private-raw-output-sentinel" not in json.dumps(replay)
    factory.assert_not_called()


@pytest.mark.parametrize("change", ["request_id", "input", "profile", "tamper", "rename"])
def test_replay_rejects_changed_request_configuration_or_artifact(tmp_path: Path, change: str) -> None:
    directory = _private_directory(tmp_path)
    _invoke(directory)
    (artifact,) = directory.iterdir()
    profiles = load_profiles({})
    request = _REQUEST
    if change == "request_id":
        request = request.model_copy(update={"request_id": "different"})
    elif change == "input":
        request = request.model_copy(update={"input": {"text": "different"}})
    elif change == "profile":
        profiles[request.profile_id] = replace(profiles[request.profile_id], reasoning_effort="high")
    elif change == "tamper":
        artifact.write_bytes(artifact.read_bytes().replace(b"UPPERCASE", b"DIFFERENT"))
    else:
        target = directory / "renamed.json"
        artifact.rename(target)
        artifact = target
    with pytest.raises(ValueError):
        AgentApplication(Mock(), profiles).replay_rejected_output(request, artifact=artifact)


def test_capture_storage_failure_preserves_original_error_and_accounting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = _private_directory(tmp_path)
    monkeypatch.setattr(rejected_outputs.os, "replace", Mock(side_effect=OSError("private filesystem detail")))
    _, store, _ = _invoke(directory)
    assert store.receipt == {"status": "unavailable"}
    assert list(directory.iterdir()) == []


def test_capture_fails_closed_when_another_writer_or_stale_lock_owns_the_directory(tmp_path: Path) -> None:
    directory = _private_directory(tmp_path)
    lock = directory / ".capture.lock"
    lock.touch()
    _, store, _ = _invoke(directory)
    assert store.receipt == {"status": "unavailable"}
    assert list(directory.iterdir()) == [lock]


@pytest.mark.parametrize("encoding", ["plain", "escaped", "duplicate_keys", "truncated"])
def test_capture_never_retains_the_provider_credential(tmp_path: Path, encoding: str) -> None:
    directory = _private_directory(tmp_path)
    raw = json.dumps({"marker": _KEY})
    if encoding != "plain":
        raw = raw.replace("o", r"\u006f")
        assert _KEY not in raw
    if encoding == "duplicate_keys":
        raw = raw[:-1] + ',"marker":"UPPERCASE"}'
    elif encoding == "truncated":
        raw = raw[:-1]
    _, store, _ = _invoke(directory, raw=raw)
    assert store.receipt == {"status": "privacy_blocked"}
    assert list(directory.iterdir()) == []


def test_capture_is_bounded_and_requires_an_existing_absolute_directory(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        RejectedOutputStore(Path("relative"))
    with pytest.raises(OSError):
        RejectedOutputStore(tmp_path / "missing")
    directory = _private_directory(tmp_path)
    for index in range(100):
        (directory / f"occupied-{index}").touch()
    _, store, _ = _invoke(directory)
    assert store.receipt == {"status": "unavailable"}
    assert len(list(directory.iterdir())) == 100


@pytest.mark.skipif(os.name == "nt", reason="Windows ACLs are inherited from the explicitly selected directory")
def test_capture_rejects_a_public_directory_and_symlink(tmp_path: Path) -> None:
    directory = _private_directory(tmp_path)
    directory.chmod(0o755)
    with pytest.raises(ValueError):
        RejectedOutputStore(directory)
    directory.chmod(0o700)
    link = tmp_path / "link"
    link.symlink_to(directory, target_is_directory=True)
    with pytest.raises(OSError):
        RejectedOutputStore(link)


@pytest.mark.parametrize("capture", [False, True])
def test_cli_rejected_payload_is_only_in_explicit_private_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfdbinary: pytest.CaptureFixture[bytes], capture: bool
) -> None:
    directory = _private_directory(tmp_path)
    port = AsyncMock(spec=AgentRuntime)
    port.invoke.return_value = _RAW
    monkeypatch.setattr(cli, "create_runtime", Mock(return_value=port))
    monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(_REQUEST.model_dump_json().encode())))
    monkeypatch.setenv("OPENAI_API_KEY", _KEY)
    monkeypatch.delenv("MAF_OPENAI_REASONING_EFFORT", raising=False)
    args = ["--allow-external", "--data-classification", "synthetic"]
    if capture:
        args.extend(["--rejected-output-dir", str(directory)])
    assert cli.main(args) == 1
    reported = capfdbinary.readouterr()
    assert len(reported.out.splitlines()) == 1
    assert json.loads(reported.out)["error"]["code"] == "INVALID_OUTPUT"
    assert b"private-raw-output-sentinel" not in reported.out + reported.err
    assert str(directory).encode() not in reported.out + reported.err
    if capture:
        assert reported.err.startswith(b"maf-rejected-output ")
        (artifact,) = directory.iterdir()
        monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(_REQUEST.model_dump_json().encode())))
        port.invoke.reset_mock()
        monkeypatch.delenv("OPENAI_API_KEY")
        assert cli.main(["--replay-rejected-output", str(artifact)]) == 0
        replayed = capfdbinary.readouterr()
        assert replayed.err == b"" and len(replayed.out.splitlines()) == 1
        replay = json.loads(replayed.out)
        assert replay["validation"] == "rejected" and replay["admitted_as_judgment"] is False
        assert b"private-raw-output-sentinel" not in replayed.out
        port.invoke.assert_not_called()
    else:
        assert reported.err == b"" and list(directory.iterdir()) == []


def test_replay_that_passes_after_a_validator_fix_still_is_not_an_admitted_judgment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = _private_directory(tmp_path)
    application, _, _ = _invoke(directory)
    (artifact,) = directory.iterdir()
    monkeypatch.setattr(runtime, "_validate_output", Mock(return_value={"marker": "cobalt"}))
    replay = application.replay_rejected_output(_REQUEST, artifact=artifact)
    assert replay["validation"] == "accepted" and replay["admitted_as_judgment"] is False
    assert "output" not in replay and replay["physical_requests"] == 0


def test_replay_never_echoes_free_text_from_a_rehashed_artifact_producer_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    directory = _private_directory(tmp_path)
    _invoke(directory)
    (artifact,) = directory.iterdir()
    record = json.loads(artifact.read_bytes())
    private_text = "private-runtime-revision-sentinel"
    record["runtime_revision"] = private_text
    payload = json.dumps(record).encode()
    target = directory / f"rejected-{sha256(payload).hexdigest()}.json"
    target.write_bytes(payload)
    monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(_REQUEST.model_dump_json().encode())))
    assert cli.main(["--replay-rejected-output", str(target)]) == 1
    reported = capfdbinary.readouterr()
    assert reported.err == b"" and len(reported.out.splitlines()) == 1
    replay = json.loads(reported.out)
    assert replay["validation"] == "unavailable" and replay["admitted_as_judgment"] is False
    assert private_text.encode() not in reported.out


@pytest.mark.parametrize("exception", [RuntimeError, AssertionError])
@pytest.mark.parametrize("boundary", ["validator", "cli"])
def test_replay_unexpected_failures_emit_one_sanitized_summary_without_exception_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfdbinary: pytest.CaptureFixture[bytes],
    exception: type[Exception],
    boundary: str,
) -> None:
    directory = _private_directory(tmp_path)
    _invoke(directory)
    (artifact,) = directory.iterdir()
    private_text = "private-replay-exception-sentinel"
    failure = Mock(side_effect=exception(private_text))
    if boundary == "validator":
        monkeypatch.setattr(runtime, "_validate_output", failure)
    else:
        monkeypatch.setattr(AgentApplication, "replay_rejected_output", failure)
    factory = Mock(side_effect=AssertionError("Replay constructed a provider"))
    monkeypatch.setattr(cli, "create_runtime", factory)
    monkeypatch.setattr(cli.sys, "stdin", TextIOWrapper(BytesIO(_REQUEST.model_dump_json().encode())))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert cli.main(["--replay-rejected-output", str(artifact)]) == 1
    reported = capfdbinary.readouterr()
    assert reported.err == b"" and len(reported.out.splitlines()) == 1
    replay = json.loads(reported.out)
    assert replay["validation"] == "unavailable"
    assert replay["error_code"] == "REPLAY_VALIDATION_UNAVAILABLE"
    assert replay["physical_requests"] == 0 and replay["admitted_as_judgment"] is False
    assert private_text.encode() not in reported.out and _RAW.encode() not in reported.out
    factory.assert_not_called()
