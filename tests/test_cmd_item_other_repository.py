"""`item show` and `item edit --now-append` on another repository's item, named
`OWNER/REPO#n`, from a checkout under the configured root
(`docs/specs/item.spec.md`), on real checkouts and the real state ref. The forge
is the only fake."""

import json

import pytest
from board_fixtures import complete_contract
from cli_fixtures import run_cli
from discovery_fixtures import Fleet
from github_fixtures import FakeForge

from aco import body, forge, forge_records, github

CHILD = "example/child"
PROGRAM = "example/program"
PARENT = f"{PROGRAM}#1511"
SENTENCE = "The first slice landed."
PROGRAM_BODY = complete_contract("Plan the second slice.", now="Ready.")
CHILD_BODY = complete_contract("Ship it.")


pytestmark = [pytest.mark.usefixtures("isolated_global_git_config"), pytest.mark.integration]


def _issue(text: str, *, parent: forge_records.IssueReference | None = None) -> forge.ItemReference:
    return forge.ItemReference(forge.ItemState.OPEN, "Title", text, parent=parent)


def _forge_of(label: str, issues: dict[int, forge.ItemReference]) -> FakeForge:
    return FakeForge(repository=github.repository_id(label), issue_references=issues)


@pytest.fixture
def child(monkeypatch: pytest.MonkeyPatch, fleet: Fleet) -> FakeForge:
    """The repository the command runs in: its #7 is a sub-issue of the program's #1511, and
    it holds a #1511 of its own."""
    fake = _forge_of(
        CHILD,
        {
            7: _issue(CHILD_BODY, parent=forge_records.IssueReference(PROGRAM, 1511)),
            1511: _issue(CHILD_BODY),
        },
    )
    monkeypatch.chdir(fleet.add("child", fake))
    return fake


@pytest.fixture
def program(fleet: Fleet) -> FakeForge:
    """The other repository, under the same root."""
    fake = _forge_of(PROGRAM, {1511: _issue(PROGRAM_BODY)})
    fleet.add("program", fake)
    return fake


@pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
def test_item_show_names_the_repository_of_a_parent_in_another_one(
    flags: list[str], child: FakeForge, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-107."""
    result = run_cli(["item", "show", "7", *flags], capsys)

    assert result.status == 0
    if flags:
        assert json.loads(result.stdout)["parent"] == PARENT
    else:
        header = f"aco-000007 · #7 · open · parent {PARENT} · origin none"
        assert result.stdout.splitlines()[0] == header


def test_the_printed_parent_takes_a_sentence_and_shows_its_next(
    child: FakeForge, program: FakeForge, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-107, ITEM-108. The calling repository's own #1511 is untouched."""
    parent = json.loads(run_cli(["item", "show", "7", "--json"], capsys).stdout)["parent"]

    appended = run_cli(["item", "edit", parent, "--now-append", SENTENCE], capsys)
    shown = run_cli(["item", "show", parent, "--json"], capsys)

    assert appended.stdout == f"EDITED #1511 now=Ready. {SENTENCE}\n"
    [(number, written)] = program.body_writes
    assert (number, body.locate_block(written).data["now"]) == (1511, f"Ready. {SENTENCE}")
    assert json.loads(shown.stdout)["next"] == "Plan the second slice."
    assert child.body_writes == []
