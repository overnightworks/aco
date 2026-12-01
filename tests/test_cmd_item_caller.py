"""`aco item new --caller` writes the item's `[caller]` table under both storages
(`specs/item.spec.md` ITEM-87, ITEM-62): into the block the flags build, into a piped block
that lacks it, kept when a piped one carries an equal table. The forge is the only fake."""

import pytest
from board_fixtures import complete_contract
from caller_world import CallerWorld
from cli_fixtures import run_cli, set_git_identity

from aco import body, item_caller

_NEW = ["item", "new", "--title", "Fresh"]


@pytest.fixture(autouse=True)
def commit_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    set_git_identity(monkeypatch)


def _caller_of(stored: str) -> object:
    return body.locate_block(stored).data.get("caller")


@pytest.mark.parametrize(
    ("filling_flags", "piped", "kind"),
    [
        pytest.param(
            ["--now", "Asked.", "--next", "Build.", "--done-when", "Built."],
            "",
            "ruling",
            id="block-built-from-the-flags",
        ),
        pytest.param([], complete_contract("Ship it."), "operator", id="piped-block-lacking-it"),
        pytest.param(
            [],
            complete_contract("Ship it.", caller={"kind": "incident"}),
            "incident",
            id="piped-block-with-an-equal-table",
        ),
    ],
)
def test_a_new_item_with_a_caller_flag_stores_the_table(
    caller_world: CallerWorld,
    capsys: pytest.CaptureFixture[str],
    filling_flags: list[str],
    piped: str,
    kind: str,
) -> None:
    """Spec: ITEM-87, ITEM-62, BODY-159 -- the table holds the flag's kind, whichever block
    the item was built from."""
    caller_world.seed("Seeded.")

    created = run_cli([*_NEW, *filling_flags, "--caller", kind], capsys, stdin=piped)

    assert created.status == 0, created.stderr
    stored = caller_world.created(created.stdout.strip())
    assert _caller_of(stored) == {"kind": kind}


def test_a_new_item_without_the_flag_has_no_caller_table(
    caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BODY-158 -- an item typed by no flag carries no table, its kind unknown."""
    caller_world.seed("Seeded.")

    created = run_cli(
        [*_NEW, "--now", "Asked.", "--next", "Build.", "--done-when", "Built."], capsys, stdin=""
    )

    assert created.status == 0, created.stderr
    assert _caller_of(caller_world.created(created.stdout.strip())) is None


def test_a_sixth_kind_is_refused_by_the_parser_and_creates_nothing(
    caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-87 -- argparse refuses any value but the kinds, before anything is created."""
    caller_world.seed("Seeded.")
    before = caller_world.item_count()

    result = run_cli([*_NEW, "--caller", "boss"], capsys, stdin="")

    assert (result.status, result.stdout) == (2, "")
    assert "argument --caller: invalid choice: 'boss'" in result.stderr
    assert all(kind in result.stderr for kind in item_caller.CALLER_KINDS)
    assert caller_world.item_count() == before
