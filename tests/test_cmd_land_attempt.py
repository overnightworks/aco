"""`aco land` of a pull request whose work item is an attempt (`docs/specs/land.spec.md`
LANDCMD-101, `docs/specs/release.spec.md` REL-76): a running attempt is refused before the merge,
the claim live."""

from collections.abc import Callable
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE, hand_written, missing_outcome_sentence
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import CliRun, run_cli
from github_fixtures import FakeForge, LandedWorld, landed_world
from landing_refusals import refusal_observations
from store_fixtures import state_ref_tip

from aco import forge

pytestmark = pytest.mark.integration


ITEM = 72
PULL_REQUEST = 12
RUNNING_BODY = hand_written(OPEN_TABLE)
ENDED_BODY = hand_written(ENDED_TABLE)
LANDABLE_BODY = f"Work-Item: #{ITEM}\n\nCloses #{ITEM}"

type Arrangement = Callable[[FakeForge, str], None]


def _serving(body: str, *, state: forge.ItemState = forge.ItemState.OPEN) -> Arrangement:
    """The arrangement that makes the forge answer every read of the work item with `body`."""

    def serve(client: FakeForge, _head: str) -> None:
        client.issue_references[ITEM] = forge.ItemReference(state, "", body)

    return serve


def _land(world: LandedWorld, capsys: pytest.CaptureFixture[str]) -> CliRun:
    capsys.readouterr()
    return run_cli(["land", str(PULL_REQUEST), "--head", world.landing.head], capsys)


@pytest.mark.parametrize(
    ("state", "pull_request_body", "sentence"),
    [
        pytest.param(
            forge.ItemState.OPEN,
            LANDABLE_BODY,
            missing_outcome_sentence(f"work item #{ITEM}"),
            id="running",
        ),
        pytest.param(
            forge.ItemState.OPEN,
            f"Work-Item: #{ITEM}",
            missing_outcome_sentence(f"work item #{ITEM}"),
            id="running-before-a-closing-defect",
        ),
        pytest.param(
            forge.ItemState.CLOSED,
            LANDABLE_BODY,
            f"work item #{ITEM} is not open; it cannot be landed",
            id="closed-is-refused-as-before",
        ),
    ],
)
def test_a_running_attempt_refuses_the_landing_before_the_merge_and_the_claim_stays(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    state: forge.ItemState,
    pull_request_body: str,
    sentence: str,
) -> None:
    """Spec: BODY-158, LANDCMD-08, LANDCMD-09, LANDCMD-101. Example: E-LANDCMD-101 -- exit 2,
    nothing merged, closed or released; the sentence follows LANDCMD-08 and precedes
    LANDCMD-09's."""
    arrange = _serving(RUNNING_BODY, state=state)
    world = landed_world(
        github_clone, bare_remote, monkeypatch, body=pull_request_body, extra_arrange=arrange
    )

    observed, expected = refusal_observations(world.landing, _land(world, capsys), sentence)

    assert observed == expected


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(block_body(MINIMAL_BLOCK_TOML), id="no-table"),
        pytest.param(ENDED_BODY, id="ended"),
        pytest.param("no aco block here", id="malformed"),
    ],
)
def test_an_item_without_a_running_attempt_lands_as_before(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    body: str,
) -> None:
    """Spec: BODY-158, LANDCMD-101 -- no table, an ended table and a body the grammar refuses
    are merged and released."""
    world = landed_world(github_clone, bare_remote, monkeypatch, extra_arrange=_serving(body))

    result = _land(world, capsys)

    forge_state = world.landing.forge
    assert (result.status, len(forge_state.merge_calls), forge_state.closed_issues) == (
        0,
        1,
        {ITEM},
    )


def test_a_merge_whose_item_runs_keeps_its_claim_and_the_rerun_releases_after_its_outcome(
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: REL-76, LANDCMD-15 -- the release after the merge refuses with the sentence inside
    the follow-up-incomplete frame, the claim live; the rerun releases once the item ended."""

    def read_ended_then_running(client: FakeForge, head: str) -> None:
        _serving(ENDED_BODY)(client, head)
        client.scripted_item_reads.extend([None, ENDED_BODY, RUNNING_BODY])

    world = landed_world(
        github_clone, bare_remote, monkeypatch, extra_arrange=read_ended_then_running
    )
    claimed = state_ref_tip(bare_remote)

    first = _land(world, capsys)
    claim_kept = state_ref_tip(bare_remote) == claimed
    second = _land(world, capsys)

    sentence = missing_outcome_sentence(f"work item #{ITEM}")
    assert (first.status, claim_kept) == (2, True)
    assert f"follow-up incomplete: release ({sentence})" in first.stderr
    assert (second.status, world.landing.forge.closed_issues) == (0, {ITEM})
