"""`aco.store` fails loud when a git plumbing call fails, through its public entry points."""

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from store_fixtures import UNRESOLVABLE_OBJECT_ID, fail_git_subprocesses_carrying

from aco import process, protocol, store

pytestmark = pytest.mark.integration


def test_bootstrap_fails_loud_when_a_plumbing_write_exits_nonzero(
    monkeypatch: pytest.MonkeyPatch, bare_remote: Path, worktree: Path
) -> None:
    def failing_write(*_args: object, **_kwargs: object) -> process.CapturedResult:
        return process.CapturedResult(exit_status=128, stdout=b"", stderr=b"fatal: bad input")

    monkeypatch.setattr(store.process, "run_bounded_captured", failing_write)

    with pytest.raises(protocol.ClaimError, match="bad input"):
        store.bootstrap(worktree=worktree, remote=str(bare_remote))


def test_stamp_directory_fails_loud_when_the_worktree_is_not_a_repository(tmp_path: Path) -> None:
    not_a_repo = tmp_path / "not-a-repo"
    not_a_repo.mkdir()

    with pytest.raises(protocol.ClaimError):
        store.stamp_directory(not_a_repo)


def _probe_reports_a_tip_on_a_remote_without_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """The `ls-remote` probe answers with a tip the remote no longer serves -- the
    ref deleted between the probe and the fetch."""
    real_run_captured = process.run_captured

    def vanished_tip(arguments: list[str]) -> process.CapturedResult:
        if "ls-remote" in arguments:
            line = f"{UNRESOLVABLE_OBJECT_ID}\t{store.STATE_REF}\n"
            return process.CapturedResult(exit_status=0, stdout=line.encode(), stderr=b"")
        return real_run_captured(arguments)

    monkeypatch.setattr(store.process, "run_captured", vanished_tip)


@pytest.mark.parametrize(
    "read_state", [store.fetch_state, store.peek_state], ids=["fetch_state", "peek_state"]
)
def test_state_read_fails_loud_when_the_ref_vanishes_before_the_fetch(
    monkeypatch: pytest.MonkeyPatch,
    bare_remote: Path,
    worktree: Path,
    read_state: Callable[..., object],
) -> None:
    """CAS-05."""
    _probe_reports_a_tip_on_a_remote_without_one(monkeypatch)

    with pytest.raises(protocol.ClaimError, match="cannot fetch"):
        read_state(worktree=worktree, remote=str(bare_remote))


def test_fetch_state_never_quotes_a_stray_stdout_line(
    monkeypatch: pytest.MonkeyPatch, worktree: Path
) -> None:
    """A failed `git fetch` never writes its result to stdout, so a stray
    line there on a stderr-empty failure must not be mistaken for the
    failure detail: the fetch reads
    `process.git_failure_detail_from_stderr`, not `git_failure_detail`."""
    real_run_captured = process.run_captured

    def fake_run_captured(command: list[str]) -> process.CapturedResult:
        if "fetch" in command:
            return process.CapturedResult(exit_status=1, stdout=b"advertised refs\n", stderr=b"")
        return real_run_captured(command)

    monkeypatch.setattr(store.process, "run_captured", fake_run_captured)
    _probe_reports_a_tip_on_a_remote_without_one(monkeypatch)

    with pytest.raises(protocol.ClaimError, match=process.UNKNOWN_GIT_FAILURE):
        store.fetch_state(worktree=worktree, remote="irrelevant-remote")


def test_fetch_state_fails_loud_when_the_anchor_cannot_be_read_back(
    monkeypatch: pytest.MonkeyPatch, bare_remote: Path, worktree: Path
) -> None:
    """CAS-50: The fetch that lands the tip in `FETCH_ANCHOR_REF` and the
    `rev-parse` that reads it back are two separate git calls -- a failure
    of the second (the ref vanishing in between, a vanishingly rare race)
    must refuse loud with git's own detail, never be read as an empty or
    absent tip."""
    store.bootstrap(worktree=worktree, remote=str(bare_remote))
    real_run_captured = process.run_captured

    def fail_only_the_readback(command: list[str]) -> process.CapturedResult:
        if command[-1] == store.FETCH_ANCHOR_REF:
            return process.CapturedResult(exit_status=128, stdout=b"", stderr=b"broken ref")
        return real_run_captured(command)

    monkeypatch.setattr(store.process, "run_captured", fail_only_the_readback)

    with pytest.raises(protocol.ClaimError) as raised:
        store.fetch_state(worktree=worktree, remote=str(bare_remote))

    assert str(raised.value) == (
        f"cannot read the fetched tip at {store.FETCH_ANCHOR_REF}: broken ref"
    )


def test_read_item_files_fails_loud_on_an_unresolvable_commit(worktree: Path) -> None:
    with pytest.raises(protocol.MalformedStateTreeError):
        store.read_item_files(worktree, UNRESOLVABLE_OBJECT_ID)


def test_read_item_files_fails_loud_when_the_tree_cannot_be_listed(
    monkeypatch: pytest.MonkeyPatch, bare_remote: Path, worktree: Path
) -> None:
    tip = store.bootstrap(worktree=worktree, remote=str(bare_remote))
    fail_git_subprocesses_carrying(monkeypatch, "ls-tree", stderr=b"simulated listing failure")

    with pytest.raises(protocol.MalformedStateTreeError, match="cannot list the state tree"):
        store.read_item_files(worktree, tip)


def _run_git_status(worktree: Path, _remote: Path) -> None:
    store.run_git(worktree, ["status"])


def _bootstrap(worktree: Path, remote: Path) -> None:
    store.bootstrap(worktree=worktree, remote=str(remote))


@pytest.mark.parametrize(
    "raised",
    [
        pytest.param(process.ExecutableMissingError("git"), id="executable-missing"),
        pytest.param(process.ProcessTimedOutError(), id="timed-out"),
    ],
)
@pytest.mark.parametrize(
    ("process_function", "entry_point"),
    [
        pytest.param("run_captured", _run_git_status, id="run_git-status"),
        pytest.param("run_bounded_captured", _bootstrap, id="bootstrap"),
    ],
)
def test_entry_point_translates_process_failures_to_claim_error(
    monkeypatch: pytest.MonkeyPatch,
    bare_remote: Path,
    worktree: Path,
    process_function: str,
    entry_point: Callable[[Path, Path], None],
    raised: Exception,
) -> None:
    def failing_process(*_args: object, **_kwargs: object) -> None:
        raise raised

    monkeypatch.setattr(store.process, process_function, failing_process)

    with pytest.raises(protocol.ClaimError):
        entry_point(worktree, bare_remote)


def test_bootstrap_fails_loud_when_the_commit_cannot_be_created(
    monkeypatch: pytest.MonkeyPatch, bare_remote: Path, worktree: Path
) -> None:
    fail_git_subprocesses_carrying(monkeypatch, "commit-tree", stderr=b"simulated commit failure")

    with pytest.raises(protocol.ClaimError, match="simulated commit failure"):
        store.bootstrap(worktree=worktree, remote=str(bare_remote))


def test_hash_blob_returns_the_object_id_git_prints_on_stdout_while_tracing(
    worktree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"claim state"
    expected = (
        subprocess.run(
            ["git", "-C", str(worktree), "hash-object", "--stdin"],
            input=content,
            check=True,
            capture_output=True,
        )
        .stdout.decode()
        .strip()
    )
    monkeypatch.setenv("GIT_TRACE", "1")

    assert store.hash_blob(worktree, content) == expected


def test_a_failing_hash_object_reports_the_stderr_git_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LC_ALL", "C")
    outside_any_repository = tmp_path / "plain"
    outside_any_repository.mkdir()

    with pytest.raises(protocol.ClaimError, match="not a git repository"):
        store.hash_blob(outside_any_repository, b"claim state")
