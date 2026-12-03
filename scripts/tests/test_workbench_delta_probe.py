"""The explicit main proof cannot substitute workspace bytes or bypass its mutation fences."""

from pathlib import Path

import pytest

from scripts import workbench_delta_probe as probe


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_comment_edit_preserves_exact_bytes_outside_one_existing_code_fence(newline: bytes) -> None:
    """BOM, non-ASCII source, existing HTML comments and original line endings survive unchanged."""
    original = b"\xef\xbb\xbf" + "# Пам'ять".encode() + newline + newline + b"<!-- preserve original -->" + newline
    original += b"```bash" + newline + b"hatch run test:unit" + newline + b"```" + newline
    updated = probe._comment_edit(original)
    inserted = b"# Delta verification: immutable generations use exact input reuse." + newline
    assert updated.replace(inserted, b"", 1) == original
    assert updated.count(inserted) == 1
    assert updated.startswith(b"\xef\xbb\xbf")


@pytest.mark.parametrize(
    "original",
    [
        b"ordinary source",
        b"Inline literal ```bash is not a fence\n",
        b"```bash\n# Delta verification: immutable generations use exact input reuse.\n```\n",
    ],
)
def test_comment_edit_refuses_missing_or_repeated_target(original: bytes) -> None:
    """A replay or unqualified location never becomes another purported one-line delta."""
    with pytest.raises(probe.DeltaProbeError, match="INSERTION_NOT_AVAILABLE"):
        probe._comment_edit(original)


@pytest.mark.parametrize(
    "arguments", [["--mode", "main-update"], ["--mode", "main-update", "--run"], ["--mode", "isolated"]]
)
def test_cli_refuses_mutating_modes_without_the_required_explicit_controls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, arguments: list[str]
) -> None:
    """Missing opt-in or exact CAS arguments fail before credentials, infrastructure or files are touched."""
    monkeypatch.setattr(probe.sys, "argv", ["delta-probe", *arguments, "--output", str(tmp_path / "proof.json")])
    with pytest.raises(SystemExit) as stopped:
        probe.main()
    assert stopped.value.code == 2
    assert not list(tmp_path.iterdir())
