"""The optional operations surface only reads local metadata and selects future defaults."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from apps.workbench.agents.journal import AgentJournal, AgentOperationsFailure
from apps.workbench.api.application import create_app
from apps.workbench.configuration.config import ApiSettings

_BASE = "http://127.0.0.1:8011"
_ROOT = "/api/v1/agents"
_SCOPE = "local-operator"
_SELECTION = f"{_ROOT}/semantic-judge/selection"
_INTENT = {"Origin": "http://127.0.0.1:5173", "X-Workbench-Request": "agent-operations"}


def _time(*, days_ago: int = 0, minutes_ago: int = 0) -> str:
    return (datetime.now(UTC) - timedelta(days=days_ago, minutes=minutes_ago)).isoformat()


def _tariff(model: str, revision: str = "tariff-reviewed-r1") -> dict[str, Any]:
    return {
        "provider": "openai",
        "model": model,
        "service_tier": "standard",
        "version": revision,
        "currency": "USD",
        "unit": "per_million_tokens",
        "ordinary_input": "3",
        "cached_read": "0.3",
        "cached_write": None,
        "output": "18",
        "source_url": "https://platform.openai.com/docs/pricing",
        "effective_at": "2026-10-01T00:00:00Z",
        "verified_at": "2026-10-01T00:00:00Z",
        "cache_ttl_seconds": None,
        "status": "verified",
    }


def _profile(profile_id: str, model: str, *, qualified: bool, configured: bool = True) -> dict[str, Any]:
    return {
        "profile_id": profile_id,
        "provider": "openai",
        "model": model,
        "modes": ["answer_grounding", "answerability"],
        "reasoning_effort": "low",
        "max_estimated_input_tokens": 16_384,
        "max_output_tokens": 32_000,
        "max_request_bytes": 16_384,
        "max_response_bytes": 131_072,
        "timeout_seconds": 45,
        "reserve_usd": None,
        "cache_mode": "provider_default",
        "cache_ttl_seconds": None,
        "execution_eligible": configured,
        "tariff": _tariff(model),
        "qualification": {
            "state": "qualified" if qualified else "unqualified",
            "reason": "joint_pass" if qualified else "offline_only",
            "revision": "sol-qualification-v8" if qualified else None,
            "verified_at": "2026-10-01T00:00:00Z" if qualified else None,
        },
    }


def _write_catalog(directory: Path, *, alternate_configured: bool = False) -> dict[str, Any]:
    agent = {
        "agent_id": "semantic-judge",
        "display_name": "Semantic Judge",
        "runtime_revision": "0.3.2",
        "modes": ["answer_grounding", "answerability"],
        "default_profile_id": "semantic-review",
        "profiles": [
            _profile("semantic-review", "gpt-6.1-sol", qualified=True),
            _profile("semantic-review-6.2", "gpt-6.2-sol", qualified=False, configured=alternate_configured),
        ],
    }
    (directory / "catalog.json").write_text(
        json.dumps({"schema_version": 1, "scope": _SCOPE, "agents": [agent]}), encoding="utf-8"
    )
    return agent


def _event(run_id: str, sequence: int, kind: str, **fields: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "scope": _SCOPE,
        "run_id": run_id,
        "sequence": sequence,
        "timestamp": _time(),
        "kind": kind,
        **fields,
    }


def _queued(run_id: str, **fields: Any) -> dict[str, Any]:
    return _event(
        run_id,
        1,
        "run_queued",
        stage="queued",
        **fields,
        run={
            "agent_id": "semantic-judge",
            "mode": "batch",
            "origin": "evaluation",
            "profile_id": "semantic-review",
            "model": "gpt-6.1-sol",
            "provider": "openai",
            "runtime_revision": "0.3.1",
            "prompt_revision": "derive_reference/2",
            "schema_revision": "derive_reference/1",
            "cache_mode": "provider_default",
            "tariff": _tariff("gpt-6.1-sol"),
            "planned_cases": 5,
            "budget_usd": "0.5",
        },
    )


def _write_events(directory: Path, run_id: str, *events: dict[str, Any], tail: str = "") -> None:
    (directory / "runs").mkdir(exist_ok=True)
    (directory / "runs" / f"{run_id}.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in events) + tail, encoding="utf-8"
    )


def _api(ops: Path | None = None) -> TestClient:
    settings = ApiSettings(agent_operations_directory=str(ops) if ops is not None else None)
    return TestClient(create_app(settings=settings), base_url=_BASE)


def test_agent_operations_are_optional_and_independent_of_retrieval(tmp_path: Path) -> None:
    """Ordinary capabilities are independent from the opt-in local files."""
    with _api() as client:
        assert "agent_operations" not in client.get("/api/v1/capabilities").json()["features"]
        unavailable = client.get(_ROOT)
        assert unavailable.status_code == 503
        assert unavailable.json()["error"]["code"] == "AGENT_OPERATIONS_UNAVAILABLE"
    _write_catalog(tmp_path)
    with _api(tmp_path) as client:
        assert client.get("/api/v1/capabilities").json()["features"]["agent_operations"] is True
        catalog = client.get(_ROOT)
        assert catalog.status_code == 200
        assert catalog.headers["cache-control"] == "no-store"
        assert catalog.json()["history_available"] is False
        assert client.get(_ROOT + "/runs").json()["error"]["code"] == "AGENT_HISTORY_UNAVAILABLE"
        assert client.get("/api/v1/health/live").is_success


def test_agent_selection_rechecks_scope_revision_capability_and_tariff(tmp_path: Path) -> None:
    """Only a configured compatible profile with a verified tariff and matching revision may persist."""
    agent = _write_catalog(tmp_path)
    canonical = json.dumps(agent, sort_keys=True, separators=(",", ":")).encode("utf-8")
    default_revision = f"catalog-{hashlib.sha256(canonical).hexdigest()}"
    change = {"profile_id": "semantic-review-6.2", "expected_revision": default_revision}
    with _api(tmp_path) as client:
        row = client.get(_ROOT).json()["agents"][0]
        assert row["selection"] == {"profile_id": "semantic-review", "revision": default_revision}
        default, alternate = row["profiles"]
        assert default["selectable"] and not alternate["selectable"]
        assert alternate["profile_id"] == "semantic-review-6.2"
        assert [item["max_output_tokens"] for item in (default, alternate)] == [32_000, 32_000]
        for headers in (
            {"Origin": _INTENT["Origin"]},
            {"X-Workbench-Request": "agent-operations"},
            {**_INTENT, "Origin": "https://example.com"},
        ):
            assert client.put(_SELECTION, json=change, headers=headers).status_code == 403
        assert client.put(_SELECTION, json={**change, "model": "invented"}, headers=_INTENT).status_code == 400
        response = client.put(_SELECTION, json=change, headers=_INTENT)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "AGENT_PROFILE_INELIGIBLE"
        assert not (tmp_path / "selection.json").exists()

        _write_catalog(tmp_path, alternate_configured=True)
        stale = client.put(_SELECTION, json=change, headers=_INTENT)
        assert stale.json()["error"]["code"] == "AGENT_SELECTION_CONFLICT"
        current = client.get(_ROOT).json()["agents"][0]
        revision = current["selection"]["revision"]
        enabled = current["profiles"][1]
        assert enabled["selectable"] and enabled["qualification"]["state"] == "unqualified"
        unknown = client.put(
            _SELECTION, json={"profile_id": "invented", "expected_revision": revision}, headers=_INTENT
        )
        assert unknown.json()["error"]["code"] == "AGENT_PROFILE_INELIGIBLE"
        response = client.put(_SELECTION, json={**change, "expected_revision": revision}, headers=_INTENT)
        assert response.status_code == 200
        saved = response.json()["selection"]
        assert saved["profile_id"] == "semantic-review-6.2"
        assert saved["revision"] != revision
    stored = json.loads((tmp_path / "selection.json").read_text(encoding="utf-8"))
    assert stored["selections"]["semantic-judge"] == saved
    with _api(tmp_path) as client:
        assert client.get(_ROOT).json()["agents"][0]["selection"] == saved


def test_max_reasoning_is_discoverable_without_copying_medium_qualification(tmp_path: Path) -> None:
    """Select a configured Max variant while keeping historical evidence and tariff checks separate."""
    agent = _write_catalog(tmp_path)
    variant = _profile("semantic-review-max", "gpt-6.1-sol", qualified=False)
    variant["reasoning_effort"] = "max"
    agent["profiles"].append(variant)
    (tmp_path / "catalog.json").write_text(
        json.dumps({"schema_version": 1, "scope": _SCOPE, "agents": [agent]}), encoding="utf-8"
    )
    with _api(tmp_path) as client:
        response = client.get(_ROOT)
        assert response.status_code == 200
        exported = response.json()["agents"][0]
        maximum = next(profile for profile in exported["profiles"] if profile["profile_id"] == variant["profile_id"])
        assert maximum["reasoning_effort"] == "max"
        assert maximum["selectable"] is True
        assert maximum["qualification"]["state"] == "unqualified"
        variant["tariff"]["status"] = "stale"
        (tmp_path / "catalog.json").write_text(
            json.dumps({"schema_version": 1, "scope": _SCOPE, "agents": [agent]}), encoding="utf-8"
        )
        updated = client.get(_ROOT).json()["agents"][0]
        assert not updated["profiles"][-1]["selectable"]
        rejected = client.put(
            _SELECTION,
            json={"profile_id": variant["profile_id"], "expected_revision": updated["selection"]["revision"]},
            headers=_INTENT,
        )
        assert rejected.status_code == 409
        assert rejected.json()["error"]["code"] == "AGENT_PROFILE_INELIGIBLE"
        assert not (tmp_path / "selection.json").exists()


def test_pending_per_call_progress_and_completed_counts_survive_reload(tmp_path: Path) -> None:
    """Only physical and terminal call metadata contribute usage; costs sum as exact decimals."""
    _write_catalog(tmp_path)
    run_id = "local-run"
    queued = _queued(run_id)
    started = _event(run_id, 2, "run_started", stage="admission")
    pending = _event(
        run_id,
        3,
        "call_pending",
        stage="provider",
        call={"call_id": "call-1", "case_id": "case-1", "reserve_usd": "0.05"},
    )
    _write_events(tmp_path, run_id, queued, pending, started, tail='{"incomplete":')
    path = f"{_ROOT}/runs/{run_id}"
    with _api(tmp_path) as client:
        limited = client.get(path, params={"limit": 2}).json()
        assert limited["has_more"]
        assert [event["sequence"] for event in limited["events"]] == [1, 2]
        waiting = client.get(path, params={"cursor": limited["next_cursor"]}).json()
        assert [event["sequence"] for event in waiting["events"]] == [3]
        assert waiting["run"]["pending_calls"] == 1
        assert waiting["run"]["pending_reserve_usd"] == "0.05"
        assert waiting["run"]["physical_requests"] == 0
        assert waiting["run"]["usage"]["input_tokens"] is None

        used = {
            "input_tokens": 19,
            "ordinary_input_tokens": 10,
            "cached_read_tokens": 5,
            "cached_write_tokens": 4,
            "output_tokens": 7,
            "reasoning_tokens": 2,
        }
        charged_failure = _event(
            run_id,
            4,
            "call_completed",
            status="failed",
            reason="INVALID_OUTPUT",
            stage="output_validation",
            call={
                "call_id": "call-1",
                "case_id": "case-1",
                "requests": 1,
                "actual_model": "gpt-6.1-sol",
                "usage": used,
                "estimated_cost_usd": "0.0001425",
                "estimated_cost_kind": "exact_categories",
            },
        )
        followup = _event(
            run_id,
            5,
            "call_completed",
            status="completed",
            call={
                "call_id": "call-2",
                "case_id": "case-2",
                "requests": 1,
                "actual_model": "gpt-6.1-sol",
                "usage": {"input_tokens": 11, "output_tokens": 3, "reasoning_tokens": 5},
                "estimated_cost_usd": "0.0000575",
            },
        )
        blocked = _event(
            run_id,
            6,
            "call_completed",
            status="blocked",
            reason="EGRESS_DISABLED",
            call={"call_id": "call-3", "case_id": "case-3", "requests": 0},
        )
        reused = _event(run_id, 7, "checkpoint_reused", case_id="case-4")
        finished = _event(run_id, 9, "run_finished", status="completed", stage="finalizing")
        _write_events(
            tmp_path,
            run_id,
            queued,
            started,
            pending,
            charged_failure,
            charged_failure,
            followup,
            blocked,
            reused,
            {**charged_failure, "sequence": 8},
            finished,
        )
        body = client.get(path, params={"cursor": waiting["next_cursor"]}).json()
        assert [event["sequence"] for event in body["events"]] == [4, 5, 6, 7, 8, 9]
        assert body["run"]["status"] == "completed"
        assert body["run"]["prompt_revision"] == "derive_reference/2"
        assert body["run"]["actual_models"] == ["gpt-6.1-sol"]
        assert body["run"]["physical_requests"] == 2
        assert body["run"]["reused_cases"] == 1
        assert body["run"]["usage"] == {
            "input_tokens": 30,
            "ordinary_input_tokens": 10,
            "cached_read_tokens": 5,
            "cached_write_tokens": 4,
            "output_tokens": 10,
            "reasoning_tokens": 2,
            "total_tokens": 40,
        }
        assert body["run"]["estimated_cost_usd"] == "0.0002000"
        assert body["run"]["cost_coverage"] == {"known_calls": 2, "total_calls": 2}
        assert body["run"]["cache_observed_requests"] == body["run"]["cache_hit_requests"] == 1
        assert body["run"]["cache_hit_percent"] == 100
        assert body["run"]["cache_read_percent"] == 26.32
        assert body["run"]["cache_read_share_observed_requests"] == 1
        assert body["run"]["cache_write_observed_requests"] == 1
        assert body["events"][0]["call"]["estimated_cost_kind"] == "exact_categories"
        assert body["run"]["pending_reserve_usd"] is None
        duplicate = body["events"][4]
        assert duplicate["replayed"]
        assert duplicate["call"]["call_id"] == "call-1"
        assert duplicate["call"]["requests"] is None
        assert duplicate["call"]["estimated_cost_usd"] is None
        assert duplicate["call"]["estimated_cost_kind"] is None
        unchanged = client.get(path, params={"cursor": body["next_cursor"]}).json()
        assert unchanged["events"] == [] and unchanged["next_cursor"] == body["next_cursor"]
    with _api(tmp_path) as client:
        assert client.get(path).json()["run"] == body["run"]


def test_history_retention_filtering_and_cursor_scope(tmp_path: Path) -> None:
    """A cursor from another run or filter cannot be applied and aged terminal items are hidden."""
    _write_catalog(tmp_path)
    _write_events(
        tmp_path,
        "retired",
        _queued("retired", timestamp=_time(days_ago=31)),
        _event("retired", 2, "run_finished", timestamp=_time(days_ago=31), status="completed"),
    )
    _write_events(tmp_path, "current-a", _queued("current-a"))
    _write_events(tmp_path, "current-b", _queued("current-b", timestamp=_time(minutes_ago=6)))
    with _api(tmp_path) as client:
        prefix = _ROOT + "/runs"
        first = client.get(prefix, params={"limit": 1, "model": "gpt-6.1-sol"}).json()
        assert [item["run_id"] for item in first["runs"]] == ["current-a"]
        cursor = first["next_cursor"]
        assert client.get(prefix, params={"cursor": cursor}).json()["error"]["code"] == "INVALID_AGENT_CURSOR"
        next_page = client.get(prefix, params={"cursor": cursor, "model": "gpt-6.1-sol"}).json()
        assert next_page["runs"][0]["status"] == "interrupted"
        assert next_page["runs"][0]["finished_at"] is None
        filtered = client.get(prefix, params={"status": "queued"}).json()
        assert [item["run_id"] for item in filtered["runs"]] == ["current-a"]
        event_cursor = client.get(prefix + "/current-a").json()["next_cursor"]
        assert client.get(prefix + "/current-b", params={"cursor": event_cursor}).status_code == 400
        assert client.get(prefix + "/retired").status_code == 404
        assert client.get(prefix, params={"scope": "other"}).status_code == 400
        assert client.get(prefix + "/unknown").status_code == 404


def test_unsafe_records_and_conflicting_sequences_are_unavailable(tmp_path: Path) -> None:
    """Reject source-like event fields, forged scope, and conflicting replays."""
    _write_catalog(tmp_path)
    _write_events(tmp_path, "raw-data", _queued("raw-data", raw_prompt="DO NOT SHOW THIS"))
    _write_events(tmp_path, "wrong-scope", _queued("wrong-scope", scope="other-operator"))
    _write_events(
        tmp_path,
        "raw-diagnostic",
        _queued("raw-diagnostic"),
        _event("raw-diagnostic", 2, "case_completed", diagnostic={"reason": "DO NOT SHOW THIS"}),
    )
    run_id = "conflicting"
    _write_events(
        tmp_path,
        run_id,
        _queued(run_id),
        _event(run_id, 2, "run_started"),
        _event(run_id, 2, "run_finished", status="completed"),
    )
    with _api(tmp_path) as client:
        prefix = _ROOT + "/runs"
        assert client.get(prefix).json()["runs"] == []
        for unsafe in ["raw-data", "wrong-scope", "raw-diagnostic", "conflicting"]:
            response = client.get(f"{prefix}/{unsafe}")
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "AGENT_RUN_UNAVAILABLE"
            assert "DO NOT SHOW THIS" not in response.text
        assert client.get(_ROOT, headers={"Origin": "https://example.com"}).status_code == 403
        assert client.get(_ROOT, headers={"Host": "example.com"}).status_code == 403


def test_diagnostic_and_reverse_activity_pages_preserve_safe_progress(tmp_path: Path) -> None:
    """Keep old journal decoding and scope opaque cursors with more than 300 records."""
    run_id = "diagnostic"
    queued = _queued(run_id)
    queued["run"]["planned_by_mode"] = {"judge_context": 3}
    common = {"case_id": "case-stable", "mode": "judge_context", "language": "uk"}
    case_events = [
        _event(run_id, 2, "run_started"),
        _event(run_id, 3, "stage_changed", stage="output_validation", call_id="attempt-1", **common),
        _event(
            run_id,
            4,
            "call_completed",
            status="failed",
            reason="INVALID_OUTPUT",
            call={"call_id": "attempt-1", "case_id": "case-stable", "mode": "judge_context", "requests": 1},
            diagnostic={
                "stage": "output_schema",
                "reason": "schema_literal_error",
                "field": "sufficiency",
                "validation": "failed",
            },
            **common,
        ),
        _event(run_id, 5, "case_completed", status="failed", call_id="attempt-1", **common),
        _event(
            run_id,
            6,
            "checkpoint_reused",
            case_id="case-resumed",
            mode="judge_context",
            reason="CHECKPOINT_REUSED",
            semantic={"sufficiency": "insufficient", "expected_no_answer": True},
        ),
        _event(run_id, 7, "case_completed", case_id="unknown", mode="judge_context", status="interrupted"),
    ]
    _write_events(
        tmp_path,
        run_id,
        queued,
        *case_events,
        *(_event(run_id, seq, "stage_changed", stage="finalizing", mode="scoring") for seq in range(8, 318)),
        _event(run_id, 318, "run_finished", status="completed"),
    )
    _write_events(tmp_path, "another-run", _queued("another-run"))
    path = f"{_ROOT}/runs/{run_id}"
    with _api(tmp_path) as client:
        latest = client.get(path, params={"direction": "latest", "limit": 50}).json()
        assert [event["sequence"] for event in latest["events"]] == list(range(269, 319))
        assert latest["has_more"] is False
        assert latest["older_cursor"]
        assert latest["run"]["last_event_at"] == latest["events"][-1]["timestamp"]
        assert latest["run"]["operation"] == "scoring"
        assert latest["run"]["stage_progress"] == [{"mode": "judge_context", "planned_cases": 3, "completed_cases": 3}]
        assert latest["run"]["unknown_cases"] == latest["run"]["failed_cases"] == latest["run"]["reused_cases"] == 1
        assert latest["run"]["physical_requests"] == 1
        assert client.get(path, params={"direction": "older", "cursor": latest["next_cursor"]}).status_code == 400
        assert (
            client.get(
                f"{_ROOT}/runs/another-run", params={"direction": "older", "cursor": latest["older_cursor"]}
            ).status_code
            == 400
        )
        page = latest
        while page["older_cursor"] is not None:
            page = client.get(path, params={"direction": "older", "cursor": page["older_cursor"], "limit": 50}).json()
        assert [event["sequence"] for event in page["events"]] == list(range(1, 19))
        assert page["events"][1]["diagnostic"] is None
        assert page["events"][3]["diagnostic"]["reason"] == "schema_literal_error"
        assert page["events"][3]["call"]["case_id"] == page["events"][4]["case_id"]
        assert page["events"][5]["semantic"]["expected_no_answer"] is True
        newer = client.get(path, params={"cursor": page["next_cursor"], "limit": 50}).json()
        assert newer["events"][0]["sequence"] == 19


def test_journal_rejects_linked_metadata_file(tmp_path: Path) -> None:
    """A link is unsafe even when its target belongs to the designated directory."""
    _write_events(tmp_path, "target", _queued("target"))
    directory = tmp_path / "runs"
    try:
        (directory / "linked.jsonl").symlink_to(directory / "target.jsonl")
    except OSError:
        pytest.skip("Creating file links requires a local filesystem permission")
    with pytest.raises(AgentOperationsFailure, match="AGENT_RUN_UNAVAILABLE"):
        AgentJournal(str(tmp_path)).events("linked")


def _observed_call() -> dict[str, Any]:
    return {
        "call_id": "attempt-observed",
        "case_id": "case-observed",
        "requests": 1,
        "actual_model": "gpt-6.1-sol",
        "estimated_cost_usd": "0.00000275",
        "estimated_cost_kind": "exact_categories",
        "cache_layout_revision": "scoped-reference/v1",
        "usage": {
            "input_tokens": 1,
            "ordinary_input_tokens": 0,
            "cached_read_tokens": 0,
            "cached_write_tokens": 1,
            "output_tokens": 0,
        },
        "cache": {
            "schema_version": 1,
            "policy_revision": "explicit-30m/v2",
            "policy_fingerprint": "a" * 64,
            "requested_layout": "scoped-reference",
            "layout_revision": "scoped-reference/v1",
            "eligibility": "eligible",
            "scope_hash": "b" * 64,
            "key_hash": "c" * 64,
            "prefix_tokens": 1200,
            "suffix_tokens": 10,
            "estimate_method": "o200k_base/offline/v1",
        },
        "input_measurement": {
            "schema_version": 1,
            "wire_bytes": 2000,
            "instructions_bytes": 500,
            "schema_bytes": 300,
            "input_bytes": 1000,
            "reference_bytes": 800,
            "estimated_input_tokens": 500,
            "token_estimate_method": "utf8-upper-bound/v1",
            "estimates_additive": False,
            "billable": False,
        },
        "quota": {
            "schema_version": 1,
            "source": "provider_headers/v1",
            "request_limit": 10,
            "request_remaining": 8,
            "token_remaining": 1234,
            "retry_after_seconds": 2.5,
        },
        "accounting": {
            "schema_version": 1,
            "policy_revision": "usage-accounting/v2",
            "tariff_fingerprint": "d" * 64,
            "pricing_version": "tariff-reviewed-r1",
            "regional_allowance": "1.10",
            "currency": "USD",
            "cost_is_invoice": False,
            "estimated_without_cache_usd": "0.00000220",
            "estimated_net_savings_usd": "-0.00000055",
            "savings_basis": "exact_categories",
            "unknown_reason": None,
        },
    }


def test_versioned_safe_observations_preserve_failure_accounting_and_legacy_history(tmp_path: Path) -> None:
    """Read old records and new nullable evidence without inventing savings or cache hits."""
    _write_catalog(tmp_path)
    run_id = "observed"
    call = _observed_call()
    _write_events(
        tmp_path,
        run_id,
        _queued(run_id),
        _event(run_id, 2, "call_completed", call=call, status="failed", reason="INVALID_OUTPUT"),
        _event(run_id, 3, "run_finished", status="failed"),
    )
    _write_events(tmp_path, "legacy", _queued("legacy"))
    with _api(tmp_path) as client:
        response = client.get(f"{_ROOT}/runs/{run_id}")
        assert response.status_code == 200
        body = response.json()
        observed = body["events"][1]["call"]
        assert observed["cache"]["layout_revision"] == "scoped-reference/v1"
        assert observed["input_measurement"]["reference_bytes"] == 800
        assert observed["input_measurement"]["candidate_bytes"] is None
        assert observed["quota"]["retry_after_seconds"] == 2.5
        assert observed["quota"]["token_limit"] is None
        assert observed["accounting"]["estimated_net_savings_usd"] == "-0.00000055"
        assert body["run"]["physical_requests"] == body["run"]["cost_coverage"]["known_calls"] == 1
        assert body["run"]["estimated_cost_usd"] == "0.00000275"
        assert client.get(f"{_ROOT}/runs/legacy").status_code == 200


@pytest.mark.parametrize(
    ("runtime", "explicit", "expected"),
    [
        ("0.4.2", None, "explicit-30m/v2"),
        ("0.4.3", None, "explicit-30m/v3"),
        ("0.4.3", "explicit-30m/v2", "explicit-30m/v2"),
        ("0.4.3", "explicit-30m/v3", "explicit-30m/v3"),
    ],
)
def test_missing_cache_policy_uses_exact_producer_contract_without_rewriting_history(
    tmp_path: Path, runtime: str, explicit: str | None, expected: str
) -> None:
    """Repair the omitted v3 projection while retaining explicit and historical evidence."""
    _write_catalog(tmp_path)
    run_id = "cache-policy"
    queued = _queued(run_id)
    queued["run"]["runtime_revision"] = runtime
    call = _observed_call()
    if explicit is None:
        call["cache"].pop("policy_revision")
    else:
        call["cache"]["policy_revision"] = explicit
    _write_events(tmp_path, run_id, queued, _event(run_id, 2, "call_completed", call=call, status="completed"))
    path = tmp_path / "runs" / f"{run_id}.jsonl"
    original = path.read_bytes()
    with _api(tmp_path) as client:
        response = client.get(f"{_ROOT}/runs/{run_id}")
        assert response.status_code == 200
        assert response.json()["events"][1]["call"]["cache"]["policy_revision"] == expected
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("input_measurement", "raw_prompt", "private-observation-sentinel"),
        ("input_measurement", "billable", True),
        ("input_measurement", "schema_version", True),
        ("cache", "scope_hash", "private-observation-sentinel"),
        ("cache", "raw_scope", "private-observation-sentinel"),
        ("quota", "raw_headers", "private-observation-sentinel"),
        ("quota", "retry_after_seconds", 86401.0),
        ("accounting", "cost_is_invoice", True),
    ],
)
def test_untrusted_observation_extensions_are_quarantined(
    tmp_path: Path, section: str, field: str, value: object
) -> None:
    """New metadata is a strict finite contract, never a raw provider diagnostic tunnel."""
    call = _observed_call()
    call[section][field] = value
    _write_events(
        tmp_path,
        "unsafe-observation",
        _queued("unsafe-observation"),
        _event("unsafe-observation", 2, "call_completed", call=call, status="failed"),
    )
    with _api(tmp_path) as client:
        response = client.get(f"{_ROOT}/runs/unsafe-observation")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "AGENT_RUN_UNAVAILABLE"
        assert "private-observation-sentinel" not in response.text


def test_catalog_policy_revision_is_optional_and_never_requires_model_pass(tmp_path: Path) -> None:
    """The configured alternate is selectable while its historical qualification remains absent."""
    agent = _write_catalog(tmp_path, alternate_configured=True)
    with _api(tmp_path) as client:
        assert client.get(_ROOT).json()["agents"][0]["selection_policy_revision"] is None
        agent["selection_policy_revision"] = "configured-capabilities/v1"
        (tmp_path / "catalog.json").write_text(
            json.dumps({"schema_version": 1, "scope": _SCOPE, "agents": [agent]}), encoding="utf-8"
        )
        body = client.get(_ROOT).json()["agents"][0]
        assert body["selection_policy_revision"] == "configured-capabilities/v1"
        assert body["profiles"][1]["selectable"]
        assert body["profiles"][1]["qualification"]["state"] == "unqualified"


def test_model_mismatch_and_duplicate_calls_clear_nested_savings_evidence(tmp_path: Path) -> None:
    """Rejected cost provenance cannot reappear through the supplementary accounting object."""
    run_id = "mismatch"
    call = _observed_call()
    call["actual_model"] = "gpt-6.2-sol"
    terminal = _event(run_id, 2, "call_completed", call=call, status="completed")
    _write_events(
        tmp_path,
        run_id,
        _queued(run_id),
        terminal,
        {**terminal, "sequence": 3},
        _event(run_id, 4, "run_finished", status="completed"),
    )
    with _api(tmp_path) as client:
        body = client.get(f"{_ROOT}/runs/{run_id}").json()
        assert body["events"][1]["call"]["accounting"] is None
        assert body["events"][2]["call"]["accounting"] is None
        assert body["run"]["estimated_cost_usd"] is None
        assert body["run"]["physical_requests"] == 1


@pytest.mark.parametrize("usage", [None, {"input_tokens": 1, "output_tokens": 0}])
def test_incomplete_usage_cannot_claim_exact_cache_savings(tmp_path: Path, usage: dict[str, int] | None) -> None:
    """A conservative or missing breakdown does not establish exact savings through nested metadata."""
    run_id = "incomplete-accounting"
    call = _observed_call()
    call["usage"] = usage
    call["estimated_cost_kind"] = "conservative_upper_bound"
    _write_events(
        tmp_path,
        run_id,
        _queued(run_id),
        _event(run_id, 2, "call_completed", call=call, status="completed"),
        _event(run_id, 3, "run_finished", status="completed"),
    )
    with _api(tmp_path) as client:
        body = client.get(f"{_ROOT}/runs/{run_id}").json()
        assert body["events"][1]["call"]["accounting"] is None
        assert body["run"]["physical_requests"] == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"estimated_net_savings_usd": "0.500000"},
        {"pricing_version": "another-tariff"},
        {"savings_basis": "not_measurable"},
    ],
)
def test_contradictory_savings_are_not_propagated(tmp_path: Path, changes: dict[str, Any]) -> None:
    """The supplementary claim must reconcile with its own canonical cost and tariff."""
    call = _observed_call()
    call["accounting"].update(changes)
    _write_events(
        tmp_path,
        "inconsistent",
        _queued("inconsistent"),
        _event("inconsistent", 2, "call_completed", call=call, status="completed"),
        _event("inconsistent", 3, "run_finished", status="completed"),
    )
    with _api(tmp_path) as client:
        body = client.get(f"{_ROOT}/runs/inconsistent").json()
    assert body["events"][1]["call"]["accounting"] is None
    assert body["events"][1]["call"]["accounting_rejection"] in {
        "inconsistent_savings",
        "tariff_mismatch",
        "unmeasurable_savings",
    }
    assert body["run"]["estimated_cost_usd"] == "0.00000275"
    assert body["run"]["cache_savings"]["estimated_net_savings_usd"] is None
    assert body["run"]["cache_savings"]["coverage"] == {"known_calls": 0, "total_calls": 1}


def test_cache_savings_sum_unique_physical_observations_with_coverage(tmp_path: Path) -> None:
    """A charged failure and negative saving count once; replay and missing data do not become savings."""
    run_id = "savings-total"
    first = _observed_call()
    second = _observed_call()
    second.update(call_id="second", case_id="second", estimated_cost_usd="0.00001000")
    second["accounting"].update(estimated_without_cache_usd="0.00003000", estimated_net_savings_usd="0.00002000")
    missing = {
        **_observed_call(),
        "call_id": "missing",
        "case_id": "missing",
        "usage": None,
        "estimated_cost_usd": None,
        "accounting": None,
    }
    _write_events(
        tmp_path,
        run_id,
        _queued(run_id),
        _event(run_id, 2, "call_completed", call=first, status="completed"),
        _event(run_id, 3, "call_completed", call=first, status="completed"),
        _event(run_id, 4, "call_completed", call=second, status="failed", reason="INVALID_OUTPUT"),
        _event(run_id, 5, "call_completed", call=missing, status="failed"),
        _event(run_id, 6, "checkpoint_reused", case_id="saved"),
        _event(run_id, 7, "run_finished", status="completed"),
    )
    with _api(tmp_path) as client:
        body = client.get(f"{_ROOT}/runs/{run_id}").json()
    assert body["run"]["physical_requests"] == 3
    assert body["events"][2]["replayed"] is True
    assert body["run"]["cache_savings"] == {
        "estimated_without_cache_usd": "0.00003220",
        "estimated_net_savings_usd": "0.00001945",
        "coverage": {"known_calls": 2, "total_calls": 3},
        "unavailable_reason": None,
    }


def test_cache_savings_overflow_keeps_the_aggregate_pair_unavailable(tmp_path: Path) -> None:
    """Supported per-call decimals must not create a half-populated run aggregate."""
    run_id = "aggregate-boundary"
    calls = []
    for index in range(2):
        call = _observed_call()
        call.update(call_id=f"call-{index}", case_id=f"case-{index}", estimated_cost_usd="499999999999999999")
        call["accounting"].update(estimated_without_cache_usd="500000000000000000", estimated_net_savings_usd="1")
        calls.append(call)
    _write_events(
        tmp_path,
        run_id,
        _queued(run_id),
        _event(run_id, 2, "call_completed", call=calls[0], status="completed"),
        _event(run_id, 3, "call_completed", call=calls[1], status="completed"),
        _event(run_id, 4, "run_finished", status="completed"),
    )
    with _api(tmp_path) as client:
        body = client.get(f"{_ROOT}/runs/{run_id}").json()
    assert body["run"]["cache_savings"] == {
        "estimated_without_cache_usd": None,
        "estimated_net_savings_usd": None,
        "coverage": {"known_calls": 2, "total_calls": 2},
        "unavailable_reason": "aggregate_limit",
    }
