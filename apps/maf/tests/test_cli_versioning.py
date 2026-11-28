import json
import os
import subprocess
import sys
from io import BytesIO, TextIOWrapper
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from agent_runtime import cli
from agent_runtime.contracts import Usage
from agent_runtime.runtime import AgentRuntime, ProviderObservation

_REQUEST = {
    "schema_version": 1,
    "request_id": "versioned-marker",
    "agent_id": "structured-smoke",
    "profile_id": "semantic-review",
    "input": {"text": "The synthetic marker is cobalt."},
}


@pytest.mark.parametrize("version", [1, 2])
def test_explicit_result_version_keeps_zero_egress_errors_decodable(tmp_path: Path, version: int) -> None:
    environment = dict(os.environ)
    environment.pop("OPENAI_API_KEY", None)
    environment["WORKBENCH_AGENT_OPERATIONS_DIR"] = ""
    process = subprocess.run(
        [sys.executable, "-I", "-m", "agent_runtime", "--result-schema-version", str(version)],
        input=json.dumps(_REQUEST).encode(),
        env=environment,
        cwd=tmp_path,
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert process.returncode == 1 and process.stderr == b""
    assert len(process.stdout.splitlines()) == 1
    result = json.loads(process.stdout)
    assert result["schema_version"] == version
    assert result["error"]["code"] == "EGRESS_DISABLED"
    assert result["metadata"]["requests"] == result["metadata"]["retries"] == 0
    assert result["request_id"] == _REQUEST["request_id"]
    if version == 1:
        assert not {"cache", "accounting", "input_measurement", "quota"}.intersection(result["metadata"])
    else:
        assert {"cache", "accounting", "input_measurement", "quota"} <= result["metadata"].keys()


def test_cli_cache_permission_is_explicit_and_terminal_stdout_remains_one_json(
    monkeypatch: pytest.MonkeyPatch, capfdbinary: pytest.CaptureFixture[bytes]
) -> None:
    observations: list[ProviderObservation] = []

    async def invoke(**fields: object) -> str:
        observation = fields["observation"]
        assert isinstance(observation, ProviderObservation)
        observation.requests = 1
        observation.model = "gpt-6.1-sol"
        observation.usage = Usage(
            input_tokens=50, cached_input_tokens=20, cached_write_input_tokens=10, output_tokens=3, reasoning_tokens=1
        )
        observations.append(observation)
        return '{"marker":"cobalt"}'

    runtime = AsyncMock(spec=AgentRuntime)
    runtime.invoke.side_effect = invoke
    monkeypatch.setattr(cli, "create_runtime", lambda: runtime)
    monkeypatch.setenv("OPENAI_API_KEY", "offline-only-key-sentinel")
    monkeypatch.setenv("WORKBENCH_AGENT_OPERATIONS_DIR", "")
    monkeypatch.delenv("MAF_OPERATIONS_DIAGNOSTICS", raising=False)
    with TextIOWrapper(BytesIO(json.dumps(_REQUEST).encode()), encoding="utf-8") as stdin:
        monkeypatch.setattr(sys, "stdin", stdin)
        exit_code = cli.main(
            [
                "--allow-external",
                "--data-classification",
                "synthetic",
                "--result-schema-version",
                "2",
                "--cache-layout",
                "scoped-reference",
                "--cache-scope",
                "isolated-control-scope",
                "--allow-cache-data-reuse",
            ]
        )
    captured = capfdbinary.readouterr()
    assert exit_code == 0 and captured.err == b""
    assert len(captured.out.splitlines()) == 1
    result = json.loads(captured.out)
    assert result["schema_version"] == 2 and result["output"] == {"marker": "cobalt"}
    assert result["metadata"]["requests"] == 1
    assert observations[0].cache_policy.layout == "scoped-reference"
    assert observations[0].cache_policy.scope == "isolated-control-scope"
    assert observations[0].cache_policy.data_reuse_allowed is True
    assert b"offline-only-key-sentinel" not in captured.out
    assert b"isolated-control-scope" not in captured.out
