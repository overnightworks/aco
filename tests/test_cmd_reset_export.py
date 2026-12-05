"""Reset's export step against a real state ref and a real export directory."""

from pathlib import Path

import pytest
from cli_fixtures import freeze_cli_now, run_cli
from store_fixtures import expected_reset_bundle, state_ref_tip

from aco import store

pytestmark = pytest.mark.integration


def test_reset_refuses_an_export_path_that_already_carries_the_bundles_name(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CAS-42: the earlier export stays as it is and the ref on the remote is not deleted."""
    freeze_cli_now(monkeypatch)
    tip = store.bootstrap(worktree=clone, remote="origin")
    store.fetch_state(worktree=clone, remote="origin")
    export_dir = clone.parent / "export"
    export_dir.mkdir()
    bundle = expected_reset_bundle(export_dir, clone, tip)
    bundle.write_bytes(b"an earlier export")

    refused = run_cli(["reset", "--confirm", "--export-dir", str(export_dir)], capsys)

    assert refused.status == 2
    assert f"{bundle} already exists; refusing to overwrite an export\n" in refused.stderr
    assert bundle.read_bytes() == b"an earlier export"
    assert state_ref_tip(bare_remote) == tip
