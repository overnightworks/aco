"""A `release --merged` names the first-ranked open item on its `next:` line with `first ` before
the score when its level is `first` (`docs/specs/landing-grammar.spec.md` LAND-49,
`docs/specs/next.spec.md` NEXT-80, NEXT-88), under both storages."""

from collections.abc import Callable

import pytest
from board_fixtures import REPOSITORY, board_issue, typed_body
from cli_fixtures import run_cli
from github_fixtures import LANDING_BRANCH, WORK_ITEM_ISSUE
from merged_release import adopt_state_ref_storage, arrange_merged_pull_request, seed_open_item

from aco import items, protocol
from aco.forge_records import Issue

pytestmark = pytest.mark.integration


FIRST_LABEL = "priority:first"
PLAIN, LABELLED = 80, 81
Arrangement = tuple[list[str], str]


def _landed_on_github(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, *open_items: Issue
) -> list[str]:
    """The landing merged on the forge with `open_items` open; the release's arguments."""
    landing = arrange_merged_pull_request(
        monkeypatch,
        request.getfixturevalue("github_clone"),
        request.getfixturevalue("bare_remote"),
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        trailers=(f"Work-Item: #{WORK_ITEM_ISSUE}",),
        pull_request_body=f"Work-Item: #{WORK_ITEM_ISSUE}\n\nCloses #{WORK_ITEM_ISSUE}",
    )
    landing.forge.closed_issues.add(WORK_ITEM_ISSUE)
    landing.forge.board_issues = open_items
    return ["--repo", REPOSITORY, "release", str(WORK_ITEM_ISSUE), "--merged", "12"]


def _on_github(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> Arrangement:
    """The landing merged on the forge, #80 and the labelled #81 open; the release's arguments
    and its `next:` line."""
    arguments = _landed_on_github(
        monkeypatch,
        request,
        board_issue(PLAIN, f"Task {PLAIN}", typed_body(f"Ship {PLAIN}.", None)),
        board_issue(
            LABELLED,
            f"Task {LABELLED}",
            typed_body(f"Ship {LABELLED}.", None),
            labels=(FIRST_LABEL,),
        ),
    )
    return (arguments, f"next: #{LABELLED} first score -10: Task {LABELLED}")


def _on_the_state_ref(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Arrangement:
    """The landing merged on the real remote, the same two items as records on the state ref;
    the release's arguments and its `next:` line."""
    clone = request.getfixturevalue("github_clone")
    remote = request.getfixturevalue("bare_remote")
    merged = arrange_merged_pull_request(
        monkeypatch,
        clone,
        remote,
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        trailers=(f"Work-Item: #{WORK_ITEM_ISSUE}",),
        pull_request_body="",
    )
    seed_open_item(clone, remote)
    seed_open_item(clone, remote, number=PLAIN)
    seed_open_item(clone, remote, number=LABELLED, labels=(FIRST_LABEL,))
    adopt_state_ref_storage(clone, lane_branch=LANDING_BRANCH)
    return (
        ["release", str(WORK_ITEM_ISSUE), "--merged", merged.merge_commit],
        f"next: {items.format_item_id(LABELLED)} first score -10: Item",
    )


@pytest.mark.parametrize(
    "arrange",
    [pytest.param(_on_github, id="github"), pytest.param(_on_the_state_ref, id="state-ref")],
)
def test_the_next_line_of_a_release_prints_first_before_the_score_of_a_labelled_item(
    arrange: Callable[[pytest.MonkeyPatch, pytest.FixtureRequest], Arrangement],
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: LAND-49, NEXT-80, NEXT-85, NEXT-88."""
    arguments, expected_next_line = arrange(monkeypatch, request)

    result = run_cli(arguments, capsys)

    assert (result.status, result.stderr) == (0, "")
    assert expected_next_line in result.stdout.splitlines()


def test_the_next_line_of_a_release_escapes_the_display_controls_of_the_title(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: REL-40."""
    title = "a\N{RIGHT-TO-LEFT OVERRIDE}b Größe\tx"
    arguments = _landed_on_github(
        monkeypatch, request, board_issue(PLAIN, title, typed_body(f"Ship {PLAIN}.", None))
    )

    result = run_cli(arguments, capsys)

    assert (result.status, result.stderr) == (0, "")
    [next_line] = [line for line in result.stdout.splitlines() if line.startswith("next:")]
    assert next_line.endswith(": a\\u202eb Größe\tx")
