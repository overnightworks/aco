"""`aco next` names the first-ranked item with `first ` before its score when its level is
`first` (`specs/next.spec.md` NEXT-02, NEXT-80, NEXT-88, E-NEXT-27), under both storages."""

from collections.abc import Callable

import pytest
from board_fixtures import board_issue, typed_body
from cli_fixtures import run_cli, set_git_identity
from github_fixtures import FakeForge, serve_forge
from store_fixtures import seed_state_ref_checkout, state_ref_body

from aco import items

FIRST_LABEL = "priority:first"
OPERATOR_CALLER = '[caller]\nkind = "operator"\n'
UNTYPED, WISH, LABELLED = 41, 42, 43


def _on_github(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> str:
    """A forge board of #41 (untyped), #42 (a wish) and #43 (labelled); `next`'s first line."""
    request.getfixturevalue("github_world")
    issues = (
        board_issue(UNTYPED, f"Task {UNTYPED}", typed_body(f"Ship {UNTYPED}.", None)),
        board_issue(WISH, f"Task {WISH}", typed_body(f"Ship {WISH}.", "operator")),
        board_issue(
            LABELLED,
            f"Task {LABELLED}",
            typed_body(f"Ship {LABELLED}.", None),
            labels=(FIRST_LABEL,),
        ),
    )
    serve_forge(monkeypatch, FakeForge(board_issues=issues))
    return f"#{LABELLED} first score -10: Task {LABELLED}"


def _on_the_state_ref(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> str:
    """The same three items as records on the state ref; `next`'s first line."""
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
    }
    seed_state_ref_checkout(
        monkeypatch,
        request.getfixturevalue("tmp_path"),
        request.getfixturevalue("bare_remote"),
        request.getfixturevalue("worktree"),
        files,
    )
    return f"{items.format_item_id(LABELLED)} first score -10: Item {LABELLED}"


@pytest.mark.parametrize(
    "arrange",
    [pytest.param(_on_github, id="github"), pytest.param(_on_the_state_ref, id="state-ref")],
)
def test_next_names_the_labelled_item_first_with_its_level(
    arrange: Callable[[pytest.MonkeyPatch, pytest.FixtureRequest], str],
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: NEXT-02, NEXT-80, NEXT-85, NEXT-88 (E-NEXT-27)."""
    expected_first_line = arrange(monkeypatch, request)

    result = run_cli(["next"], capsys)

    assert (result.status, result.stdout.splitlines()[0]) == (0, expected_first_line)
