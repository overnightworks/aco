"""`aco release --merged` of a work item that is an attempt (`specs/release.spec.md` REL-76,
REL-77): a running attempt is not closed by the release, its claim stays live. The forge is the
only fake; the claims and the state-ref items are real."""

import json
from pathlib import Path

import pytest
from attempt_tables import (
    ENDED_TABLE,
    OPEN_TABLE,
    end_attempt,
    hand_written,
    missing_outcome_sentence,
)
from board_fixtures import MINIMAL_BLOCK_TOML, REPOSITORY, block_body, write_repository_config
from cli_fixtures import CliRun, real_git, run_cli
from github_fixtures import LANDING_BRANCH, WORK_ITEM_ISSUE, FakeForge
from merged_release import arrange_merged_pull_request, seed_open_item, state_ref_claims

from aco import forge, protocol

TRAILER = (f"Work-Item: #{WORK_ITEM_ISSUE}",)


def _merged_github_item(
    monkeypatch: pytest.MonkeyPatch,
    clone: Path,
    remote: Path,
    body: str,
    state: forge.ItemState,
) -> FakeForge:
    """The forge of work item `WORK_ITEM_ISSUE`'s merged pull request, which serves the item as
    `body` in `state`; its claim is live on the real state ref."""
    landing = arrange_merged_pull_request(
        monkeypatch,
        clone,
        remote,
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        trailers=TRAILER,
        pull_request_body="",
    )
    landing.forge.issue_references[WORK_ITEM_ISSUE] = forge.ItemReference(state, "", body)
    if state is forge.ItemState.CLOSED:
        landing.forge.closed_issues.add(WORK_ITEM_ISSUE)
    return landing.forge


def _release(capsys: pytest.CaptureFixture[str], *flags: str) -> CliRun:
    return run_cli(
        ["--repo", REPOSITORY, "release", str(WORK_ITEM_ISSUE), "--merged", "12", *flags], capsys
    )


def test_a_running_attempt_refuses_the_release_with_its_item_open_and_its_claim_live(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> None:
    """Spec: BODY-158, REL-76. Example: E-REL-35 -- exit 2 with the sentence, nothing closed, the
    claim live."""
    client = _merged_github_item(
        monkeypatch, github_clone, bare_remote, hand_written(OPEN_TABLE), forge.ItemState.OPEN
    )

    result = _release(capsys)

    sentence = missing_outcome_sentence(f"work item #{WORK_ITEM_ISSUE}")
    assert (result.status, result.stderr, client.closed_issues) == (
        2,
        f"ERROR: {sentence}\n",
        set(),
    )
    assert state_ref_claims(github_clone, bare_remote) != {}


def test_the_refusal_of_a_running_attempt_names_its_sentence_in_the_json_envelope(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> None:
    """Spec: REL-24, REL-76 -- `--json` carries the sentence as `message`."""
    _merged_github_item(
        monkeypatch, github_clone, bare_remote, hand_written(OPEN_TABLE), forge.ItemState.OPEN
    )

    result = _release(capsys, "--json")

    sentence = missing_outcome_sentence(f"work item #{WORK_ITEM_ISSUE}")
    assert (result.status, json.loads(result.stdout)["message"]) == (2, sentence)


@pytest.mark.parametrize(
    ("body", "state"),
    [
        pytest.param(hand_written(ENDED_TABLE), forge.ItemState.OPEN, id="ended"),
        pytest.param(block_body(MINIMAL_BLOCK_TOML), forge.ItemState.OPEN, id="no-table"),
        pytest.param("no aco block here", forge.ItemState.OPEN, id="malformed"),
        pytest.param(hand_written(OPEN_TABLE), forge.ItemState.CLOSED, id="closed-by-the-forge"),
    ],
)
def test_an_item_not_found_open_and_running_is_released_as_before(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
    body: str,
    state: forge.ItemState,
) -> None:
    """Spec: BODY-158, REL-23, REL-76 -- an open item with an ended attempt, no table or a body
    the grammar refuses, and a running attempt the forge already closed, release; the claim
    is gone."""
    _merged_github_item(monkeypatch, github_clone, bare_remote, body, state)

    result = _release(capsys)

    assert (result.status, result.stderr) == (0, "")
    assert state_ref_claims(github_clone, bare_remote) == {}


def test_a_state_ref_release_refuses_a_running_attempt_and_passes_after_its_outcome(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> None:
    """Spec: BODY-162, REL-77 -- the close is refused as the grammar refuses a closed running
    attempt, the claim live; after `aco outcome` the same release closes the item."""
    landing = arrange_merged_pull_request(
        monkeypatch,
        github_clone,
        bare_remote,
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        trailers=TRAILER,
        pull_request_body="",
    )
    seed_open_item(github_clone, bare_remote, attempt=OPEN_TABLE)
    real_git(github_clone, "pull", "-q", "--ff-only", "origin", "main")
    write_repository_config(github_clone, 'storage = "state-ref"\n')
    real_git(github_clone, "checkout", "-q", LANDING_BRANCH)
    release = ["release", str(WORK_ITEM_ISSUE), "--agent", "Ada", "--merged", landing.merge_commit]

    refused = run_cli(release, capsys)
    claim_kept = state_ref_claims(github_clone, bare_remote) != {}
    ended = end_attempt(str(WORK_ITEM_ISSUE), capsys)
    released = run_cli(release, capsys)

    sentence = missing_outcome_sentence("a closed item")
    assert (refused.status, f"body malformed: attempt: {sentence}" in refused.stderr) == (2, True)
    assert claim_kept
    assert (ended.status, released.status, state_ref_claims(github_clone, bare_remote)) == (
        0,
        0,
        {},
    )
