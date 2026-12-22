"""`aco next` names the first-ranked item with `first ` before its score when its level is
`first`, and an item's caller sets no level (`docs/specs/next.spec.md` NEXT-02, NEXT-80, NEXT-88,
E-NEXT-27), under both storages."""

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
    """#41 (untyped) and #42 (an `operator` item), plus #43 (labelled) when it is to top `next`."""
    return (UNTYPED, WISH, LABELLED) if top == LABELLED else (UNTYPED, WISH)


def _on_github(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, top: int
) -> tuple[str, str]:
    """A forge board whose top item is #`top`; the name and title `next` prints for it."""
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
    return f"#{top}", f"Task {top}"


def _on_the_state_ref(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, top: int
) -> tuple[str, str]:
    """The same items as records on the state ref; the name and title `next` prints for #`top`."""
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
    return items.format_item_id(top), f"Item {top}"


@pytest.mark.parametrize(
    ("top", "level"),
    [
        pytest.param(LABELLED, "first ", id="a-head-label-sets-first"),
        pytest.param(UNTYPED, "", id="the-caller-sets-no-first"),
    ],
)
@pytest.mark.parametrize(
    "arrange",
    [pytest.param(_on_github, id="github"), pytest.param(_on_the_state_ref, id="state-ref")],
)
def test_next_names_the_top_item_with_its_level(
    arrange: Callable[[pytest.MonkeyPatch, pytest.FixtureRequest, int], tuple[str, str]],
    top: int,
    level: str,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: NEXT-02, NEXT-80, NEXT-85, NEXT-88 (E-NEXT-27)."""
    name, title = arrange(monkeypatch, request, top)

    result = run_cli(["next"], capsys)

    first_line = result.stdout.splitlines()[0]
    assert (result.status, first_line) == (0, f"{name} {level}score -10: {title}")
