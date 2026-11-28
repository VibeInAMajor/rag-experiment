"""Pinned Langfuse 4.59 queue receipts must not be mistaken for unknown acknowledgements."""

from copy import deepcopy
from typing import Any

import httpx
import pytest

from apps.workbench.observability.agent_trace_export import AgentTraceExportFailure, LangfuseTraceSink


def _receipt() -> dict[str, Any]:
    return {
        "name": "otel-ingestion-job",
        "id": "123",
        "data": {
            "id": "12345678-1234-1234-1234-123456789abc",
            "timestamp": "2026-11-28T12:00:00.000Z",
            "name": "otel-ingestion-job",
            "payload": {
                "data": {"fileKey": "otel/project-id/2026/11/28/12/00/receipt.json", "publicKey": "public-key"},
                "authCheck": {"validKey": True, "scope": {"projectId": "project-id", "accessLevel": "project"}},
                "sdkName": "unknown",
                "sdkVersion": "unknown",
                "ingestionVersion": "4",
            },
        },
        "opts": {"attempts": 6, "removeOnComplete": True},
        "progress": 0,
        "returnvalue": None,
        "stacktrace": None,
        "priority": 0,
        "attemptsStarted": 0,
        "attemptsMade": 0,
        "stalledCounter": 0,
        "timestamp": 1795867200000,
        "queueQualifiedName": "bull:otel-ingestion-queue",
    }


def _send_receipt(receipt: object) -> None:
    def receive(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=receipt)

    sink = LangfuseTraceSink(
        base_url="http://127.0.0.1:3000",
        public_key="public-key",
        secret_key="private-key",
        transport=httpx.MockTransport(receive),
    )
    try:
        sink.send([{"name": "offline-transport-contract"}])
    finally:
        sink.close()


def test_pinned_queue_ack_accepts_only_newly_queued_matching_project_receipt() -> None:
    """The deployed version acknowledges enqueueing, while remote observation visibility is checked separately."""
    _send_receipt(_receipt())


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("name",), "other-job"),
        (("unknown",), True),
        (("progress",), False),
        (("attemptsMade",), 1),
        (("queueQualifiedName",), "bull:other-queue"),
        (("data", "id"), "missing-uuid"),
        (("data", "timestamp"), "not-a-timestamp"),
        (("data", "payload", "ingestionVersion"), "3"),
        (("data", "payload", "data", "publicKey"), "another-project-key"),
        (("data", "payload", "data", "fileKey"), "otel/another-project/receipt.json"),
        (("data", "payload", "authCheck", "validKey"), False),
        (("data", "payload", "authCheck", "scope", "accessLevel"), "organization"),
    ],
)
def test_unknown_or_conflicting_queue_receipt_is_not_acknowledged(path: tuple[str, ...], value: object) -> None:
    """Recognizing one deployed receipt cannot weaken permanent and ambiguous response quarantine."""
    receipt = deepcopy(_receipt())
    target = receipt
    for member in path[:-1]:
        target = target[member]
    target[path[-1]] = value
    with pytest.raises(AgentTraceExportFailure, match="INVALID_TRACE_RESPONSE"):
        _send_receipt(receipt)
