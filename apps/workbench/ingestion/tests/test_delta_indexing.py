"""Exact-input deltas keep occurrence provenance independent of reusable vector values."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Any

import pytest

from apps.workbench.chunking.chunking import ChunkingInput, prepare_chunks
from apps.workbench.chunking.chunking_profiles import structural_token_profile
from apps.workbench.configuration.document_processing import DocumentProcessingSettings, NativeModelGuardSettings
from apps.workbench.embedding.embedding import (
    EmbeddingItem,
    EmbeddingProfile,
    EmbeddingRequest,
    prepare_embedding_request,
)
from apps.workbench.embedding.embedding_ingestion import embedding_candidate_input
from apps.workbench.embedding.embedding_jobs import EmbeddingCacheKey, EmbeddingCandidate
from apps.workbench.embedding.tests.test_embedding_ingestion import _Counter, _profile
from apps.workbench.ingestion.delta_indexing import SourceObservation, plan_chunk_reuse, plan_source_change
from apps.workbench.parsing.parsing import parse_source


def _chunk(index: int, *, version: str = "old", text: str | None = None, **changes: Any) -> EmbeddingCandidate:
    content = text or f"Evidence paragraph number {index} remains exact."
    return EmbeddingCandidate(
        **{
            "workspace_id": "development",
            "source_id": "source",
            "version_id": version,
            "chunk_id": f"{version}-{index}",
            "content": content,
            "content_hash": sha256(content.encode()).hexdigest(),
            "metadata": {
                "ordinal": index,
                "heading_path": [f"Section {index}"],
                "source_span": {"start": index * 80, "end": index * 80 + len(content)},
            },
            "version_metadata": {"parser_revision": "parser-r1", "normalization_policy": "utf8-source"},
            **changes,
        }
    )


def _input_key(
    item: EmbeddingCandidate,
    profile: EmbeddingProfile | None = None,
    processing: DocumentProcessingSettings | None = None,
) -> EmbeddingCacheKey:
    profile = profile or _profile()
    text, policy = embedding_candidate_input(item, profile, processing=processing)
    prepared = prepare_embedding_request(
        profile,
        EmbeddingRequest(
            profile_id=profile.profile_id,
            profile_revision=profile.profile_revision,
            task_kind="document",
            workspace_id=item.workspace_id,
            trace_id="delta-test",
            deadline=monotonic() + 10,
            items=(EmbeddingItem(item_id=item.chunk_id, text=text, input_hash=sha256(text.encode()).hexdigest()),),
        ),
        _Counter(),
    )[0]
    return policy, prepared.input_hash


def test_one_edit_among_one_hundred_reuses_only_verified_exact_inputs() -> None:
    """The planner uses the real formatter and requires 99 physical cache hits, not body-only similarity."""
    previous = [_chunk(index) for index in range(100)]
    current = [
        _chunk(index, version="new", text="Changed definition." if index == 47 else None) for index in range(100)
    ]
    plan = plan_chunk_reuse(
        previous, current, input_key=_input_key, verified_cache_keys=frozenset(map(_input_key, previous))
    )
    assert plan.counts() == {
        "unchanged": 99,
        "modified": 1,
        "added": 0,
        "removed": 0,
        "reused_vectors": 99,
        "new_vectors": 1,
    }
    assert plan.modified[0].current_chunk_id == "new-47"
    assert plan.modified[0].previous_chunk_id == "old-47"
    assert plan.old_source_version == "old" and plan.new_source_version == "new"


def test_actual_ast_insertion_and_later_edit_match_symbols_after_line_shift() -> None:
    """Real Python metadata uses a symbols list; insertion must not hide a later modified method."""

    def function(name: str, *, edited: bool = False) -> str:
        lines = [f"def {name}():", f'    """Independent method {name}."""']
        lines.extend(
            f"    value_{index} = '{name} independent provenance preserving ledger field {index}'"
            for index in range(48)
        )
        lines.append("    return value_47" if not edited else "    return 'changed definition'")
        return "\n".join(lines) + "\n\n\n"

    before = function("first") + function("second") + function("last")
    after = function("first") + function("second") + function("inserted") + function("last", edited=True)

    def candidates(text: str, version: str) -> list[EmbeddingCandidate]:
        prepared = prepare_chunks(
            ChunkingInput(
                parsed_document=parse_source(text.encode(), safe_basename="ledger.py"),
                normalized_content=text,
                workspace_id="development",
                source_id="code",
                source_version_id=version,
            ),
            profile=structural_token_profile(),
        )
        return [
            EmbeddingCandidate(
                workspace_id="development",
                source_id="code",
                version_id=version,
                chunk_id=item.chunk_id,
                content=item.content,
                content_hash=item.content_hash,
                metadata=item.metadata(),
                version_metadata={},
            )
            for item in prepared
        ]

    previous, current = candidates(before, "old"), candidates(after, "new")
    assert len(previous) == 3 and len(current) == 4
    plan = plan_chunk_reuse(
        previous, current, input_key=_input_key, verified_cache_keys=frozenset(map(_input_key, previous))
    )
    assert len(plan.unchanged) == 2 and len(plan.modified) == 1 and len(plan.added) == 1
    assert not plan.removed and plan.reused_vectors == 2 and plan.new_vectors == 2
    assert plan.modified[0].previous_chunk_id == previous[-1].chunk_id
    assert plan.modified[0].current_chunk_id == current[-1].chunk_id
    assert current[-1].metadata["start_line"] > previous[-1].metadata["start_line"]


def test_duplicate_add_remove_and_shift_keep_independent_occurrence_ids() -> None:
    """One vector can support multiple new citations without replacing their occurrence identities."""
    previous = [_chunk(index, text="Repeated exact evidence.") for index in range(3)]
    current = [_chunk(index + 10, version="new", text="Repeated exact evidence.") for index in range(4)]
    plan = plan_chunk_reuse(
        previous, current, input_key=_input_key, verified_cache_keys=frozenset({_input_key(previous[0])})
    )
    assert len(plan.unchanged) == 3 and len(plan.added) == 1
    assert plan.reused_vectors == 4 and plan.new_vectors == 0
    assert [item.previous_chunk_id for item in plan.unchanged] == ["old-0", "old-1", "old-2"]
    assert [item.current_chunk_id for item in plan.matches] == ["new-10", "new-11", "new-12", "new-13"]
    removed = plan_chunk_reuse(previous, current[:1], input_key=_input_key, verified_cache_keys=frozenset())
    assert removed.removed == ("old-1", "old-2")
    assert removed.matches[0].reason == "missing_vector" and removed.new_vectors == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"model_digest": "d" * 64},
        {"tokenizer_digest": "d" * 64},
        {"profile_revision": "other-r1"},
        {"dimensions": 64},
        {"query_instruction": "Different retrieval instruction"},
    ],
)
def test_profile_changes_cannot_reuse_old_model_values(changes: dict[str, Any]) -> None:
    """Every immutable model/profile change changes the actual policy key before matching."""
    old, new = _chunk(0), _chunk(0, version="new")
    profile = _profile(**changes)
    plan = plan_chunk_reuse(
        [old],
        [new],
        input_key=lambda item: _input_key(item, profile if item.version_id == "new" else _profile()),
        verified_cache_keys=frozenset({_input_key(old)}),
    )
    assert plan.reused_vectors == 0 and plan.new_vectors == 1
    assert len(plan.modified) == 1


@pytest.mark.parametrize("change", ["heading", "prefix", "normalization"])
def test_heading_instruction_and_normalization_are_not_raw_body_reuse(change: str, tmp_path: Path) -> None:
    """The existing input owner binds effective context and normalization even for identical bodies."""
    settings = DocumentProcessingSettings(
        native_model_guard=NativeModelGuardSettings(
            enabled=True, include_heading_path=True, local_asset_directory=str(tmp_path)
        )
    )
    new_settings = (
        settings
        if change != "prefix"
        else DocumentProcessingSettings(
            native_model_guard=NativeModelGuardSettings(
                enabled=True, include_heading_path=True, prefix="Instruction: ", local_asset_directory=str(tmp_path)
            )
        )
    )
    old = _chunk(
        0, version_metadata={"document_processing": settings.safe_manifest(), "normalization_policy": "original-r1"}
    )
    new = _chunk(
        0,
        version="new",
        metadata={"ordinal": 0, "heading_path": ["Other heading" if change == "heading" else "Section 0"]},
        version_metadata={
            "document_processing": new_settings.safe_manifest(),
            "normalization_policy": "changed-r2" if change == "normalization" else "original-r1",
        },
    )
    plan = plan_chunk_reuse(
        [old],
        [new],
        input_key=lambda item: _input_key(item, processing=settings if item.version_id == "old" else new_settings),
        verified_cache_keys=frozenset({_input_key(old, processing=settings)}),
    )
    assert plan.reused_vectors == 0 and plan.new_vectors == 1


def test_heading_metadata_without_model_context_preserves_exact_reuse() -> None:
    """New provenance alone does not invalidate an unchanged formatted model input."""
    old = _chunk(0)
    new = _chunk(
        0,
        version="new",
        metadata={"ordinal": 0, "heading_path": ["Renamed"], "source_span": {"start": 800, "end": 900}},
    )
    plan = plan_chunk_reuse([old], [new], input_key=_input_key, verified_cache_keys=frozenset({_input_key(old)}))
    assert plan.reused_vectors == 1
    assert not hasattr(plan.matches[0], "source_span")
    assert new.metadata["source_span"] == {"start": 800, "end": 900}


def test_missing_vectors_and_disabled_optimization_require_inference() -> None:
    """An unchanged source match cannot substitute for physical existence or compatible state."""
    old, new = _chunk(0), _chunk(0, version="new")
    for compatible in (True, False):
        plan = plan_chunk_reuse(
            [old],
            [new],
            input_key=_input_key,
            verified_cache_keys=frozenset() if compatible else frozenset({_input_key(old)}),
            compatible=compatible,
        )
        assert len(plan.unchanged) == int(compatible) and plan.new_vectors == 1 and plan.reused_vectors == 0
    assert plan.skipped_reason == "INCOMPATIBLE_PROFILE"


def test_incompatible_fallback_does_not_reconstruct_unavailable_historical_affixes() -> None:
    """A declared full reindex can prepare current inputs even when old private affixes are no longer configured."""
    old, new = _chunk(0), _chunk(0, version="new")

    def current_key(item: EmbeddingCandidate) -> EmbeddingCacheKey:
        assert item.version_id == "new", "Historical affix reconstruction is forbidden in fallback"
        return _input_key(item)

    plan = plan_chunk_reuse([old], [new], input_key=current_key, verified_cache_keys=frozenset(), compatible=False)
    assert len(plan.modified) == 1 and plan.new_vectors == 1 and plan.reused_vectors == 0


@pytest.mark.parametrize("change", [{"workspace_id": "foreign"}, {"source_id": "foreign"}])
def test_foreign_scope_is_refused_before_input_lookup(change: dict[str, str]) -> None:
    """No foreign previous occurrence or cached metadata can establish inheritance."""
    with pytest.raises(ValueError, match="Cross-source"):
        plan_chunk_reuse(
            [_chunk(0)],
            [_chunk(0, version="new", **change)],
            input_key=lambda _: pytest.fail("No input lookup expected"),
            verified_cache_keys=frozenset(),
        )


def test_identical_chunk_ids_across_versions_do_not_overwrite_keys() -> None:
    """Version-owned occurrence identity remains explicit even for producer-local IDs."""
    old = _chunk(0, chunk_id="same-id")
    new = _chunk(0, version="new", chunk_id="same-id", text="Changed body")
    plan = plan_chunk_reuse([old], [new], input_key=_input_key, verified_cache_keys=frozenset({_input_key(old)}))
    assert len(plan.modified) == 1 and plan.new_vectors == 1 and plan.reused_vectors == 0


@pytest.mark.parametrize("case", ["duplicate", "mixed-version", "oversized", "malformed-key", "immutable-input"])
def test_invalid_source_plans_are_refused(case: str) -> None:
    """Bounds and canonical identities cannot be bypassed by malformed producer handoffs."""
    old, new = [_chunk(0)], [_chunk(0, version="new")]
    if case == "duplicate":
        new *= 2
    elif case == "mixed-version":
        new.append(_chunk(1))
    elif case == "oversized":
        new *= 10001
    elif case == "immutable-input":
        new = [_chunk(0, text="Changed immutable occurrence")]
    with pytest.raises(ValueError):
        plan_chunk_reuse(
            old,
            new,
            input_key=(lambda _: ("not-a-hash", "not-a-hash")) if case == "malformed-key" else _input_key,
            verified_cache_keys=frozenset(),
        )


def test_all_source_events_require_observed_identity_and_authorized_deletion() -> None:
    """Rename, ACL and deletion remain observation classifications rather than inferred upload actions."""
    old = SourceObservation(
        "development", "source", "development-corpus-v1", "old", "a" * 64, "b" * 64, "c" * 64, "document.md"
    )
    assert plan_source_change(None, old) == "NEW"
    assert plan_source_change(old, replace(old, version_id="new")) == "UNCHANGED"
    assert plan_source_change(old, replace(old, name="renamed.md")) == "RENAME"
    assert plan_source_change(old, replace(old, content_sha256="d" * 64)) == "CHANGED"
    assert plan_source_change(old, replace(old, processing_fingerprint="d" * 64)) == "PROFILE_CHANGE"
    assert plan_source_change(old, replace(old, authorization_revision="operator-observed-acl-r2")) == "METADATA_ACL"
    assert plan_source_change(old, replace(old, authorization_revision="acl-r2", content_sha256="d" * 64)) == "CHANGED"
    assert (
        plan_source_change(old, replace(old, authorization_revision="acl-r2", processing_fingerprint="d" * 64))
        == "PROFILE_CHANGE"
    )
    assert plan_source_change(old, None, authorized_absence=True) == "DELETED"
    with pytest.raises(ValueError, match="authorized absence"):
        plan_source_change(old, None)
    with pytest.raises(ValueError, match="different scopes"):
        plan_source_change(old, replace(old, workspace_id="foreign"))
