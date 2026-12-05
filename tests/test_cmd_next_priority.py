"""`aco next` names the first-ranked item with `first ` before its score when its level is
`first` (`docs/specs/next.spec.md` NEXT-02, NEXT-80, NEXT-88, E-NEXT-27), under both storages."""

from collections.abc import Callable

import pytest
from board_fixtures import board_issue, typed_body
from cli_fixtures import run_cli, set_git_identity
from github_fixtures import FakeForge, serve_forge
from store_fixtures import seed_state_ref_checkout, state_ref_body

from aco import items

pytestmark = pytest.mark.integration


FIRST_LABEL = "priority:first"
OPERATOR_CALLER = '[caller]\nkind = "operator"\n'
UNTYPED, WISH, LABELLED = 41, 42, 43


def _numbers_on_board(top: int) -> tuple[int, ...]:
    """#41 (untyped) and #42 (a wish), plus #43 (labelled) when it is to top `next`."""
    return (UNTYPED, WISH, LABELLED) if top == LABELLED else (UNTYPED, WISH)


def _on_github(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, top: int) -> str:
    """A forge board whose top item is #`top`; `next`'s first line."""
    request.getfixturevalue("github_world")
    issues = tuple(
        board_issue(
            number,
            f"Task {number}",
            typed_body(f"Ship {number}.", "operator" if number == WISH else None),
            labels=(FIRST_LABEL,) if number == LABELLED else (),
        )
        for number in _numbers_on_board(top)
    )
    serve_forge(monkeypatch, FakeForge(board_issues=issues))
    return f"#{top} first score -10: Task {top}"


def _on_the_state_ref(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, top: int
) -> str:
    """The same items as records on the state ref; `next`'s first line."""
    set_git_identity(monkeypatch)
    files = {
        f"{items.format_item_id(number)}.md": state_ref_body(
            f"Item {number}.", extra_toml, title=f"Item {number}", labels=labels
        ).encode()
        for number, extra_toml, labels in (
            (UNTYPED, "", ()),
            (WISH, OPERATOR_CALLER, ()),
            (LABELLED, "", (FIRST_LABEL,)),
        )
        if number in _numbers_on_board(top)
    }
    seed_state_ref_checkout(
        monkeypatch,
        request.getfixturevalue("tmp_path"),
        request.getfixturevalue("bare_remote"),
        request.getfixturevalue("worktree"),
        files,
    )
    return f"{items.format_item_id(top)} first score -10: Item {top}"


@pytest.mark.parametrize(
    "top",
    [
        pytest.param(LABELLED, id="a-head-label-sets-first"),
        pytest.param(WISH, id="the-caller-sets-first"),
    ],
)
@pytest.mark.parametrize(
    "arrange",
    [pytest.param(_on_github, id="github"), pytest.param(_on_the_state_ref, id="state-ref")],
)
def test_next_names_the_top_item_first_with_its_level(
    arrange: Callable[[pytest.MonkeyPatch, pytest.FixtureRequest, int], str],
    top: int,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: NEXT-02, NEXT-80, NEXT-85, NEXT-88 (E-NEXT-27)."""
    expected_first_line = arrange(monkeypatch, request, top)

    result = run_cli(["next"], capsys)

    assert (result.status, result.stdout.splitlines()[0]) == (0, expected_first_line)
