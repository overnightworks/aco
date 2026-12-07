"""`aco start` beside a higher-ranked item under `storage = "state-ref"`: the out-of-order
refusal stands only for a rank difference before the container (CLM-08, CLM-39, CLM-40),
against a real bare remote."""

from pathlib import Path

import pytest
from cli_fixtures import set_git_identity
from store_fixtures import (
    enter_claim_lane,
    seed_state_ref_checkout,
    state_ref_body,
    state_ref_listing,
)

from aco import agent_identity, items
from aco import cli as issue_claim

pytestmark = pytest.mark.integration


SCOPE = 'scope = ["src/work.py"]\n'


def _file(number: int, *, blocked_by: tuple[int, ...] = ()) -> tuple[str, bytes]:
    text = state_ref_body(
        f"Item {number}.",
        SCOPE,
        title=f"Item {number}",
        blocked_by=tuple(items.format_item_id(blocker) for blocker in blocked_by),
    )
    return f"{items.format_item_id(number)}.md", text.encode()


def _lane_over(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    files: dict[str, bytes],
) -> None:
    set_git_identity(monkeypatch)
    seed_state_ref_checkout(monkeypatch, tmp_path, bare_remote, worktree, files)
    enter_claim_lane(monkeypatch, worktree)
    monkeypatch.setenv(agent_identity.ACO_AGENT_ENV, "Codex Sol")


def _start_second_item() -> int:
    return issue_claim.main(["start", "aco-000002", "--slug", "s", "--scope", "src/work.py"])


def test_start_of_an_item_ahead_only_by_its_number_needs_no_reason(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """Spec: CLM-39, CLM-40."""
    _lane_over(monkeypatch, tmp_path, bare_remote, worktree, dict((_file(1), _file(2))))

    status = _start_second_item()

    captured = capsys.readouterr()
    assert status == 0
    assert "WARNING" not in captured.out + captured.err
    assert "higher-priority" not in captured.out + captured.err
    assert (worktree.parent / f"{worktree.name}-worktrees").is_dir()


def test_start_of_an_item_behind_a_blocker_is_refused_before_building_anything(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """Spec: CLM-08, CLM-39."""
    files = dict((_file(1), _file(2), _file(3, blocked_by=(1,))))
    _lane_over(monkeypatch, tmp_path, bare_remote, worktree, files)
    before = state_ref_listing(bare_remote)

    status = _start_second_item()

    assert status == 2
    assert capsys.readouterr().err == (
        "ERROR: higher-priority actionable item aco-000001 (score 10) is free: Item 1; "
        "use --out-of-order REASON to proceed\n"
    )
    assert state_ref_listing(bare_remote) == before
    assert not (worktree.parent / f"{worktree.name}-worktrees").exists()
