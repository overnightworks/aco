"""`item show` and `item edit --now-append` on another repository's item, named
`OWNER/REPO#n`, from a checkout under the configured root
(`docs/specs/item.spec.md`), on real checkouts and the real state ref. The forge
is the only fake."""

import json
from pathlib import Path

import pytest
from board_fixtures import complete_contract
from cli_fixtures import CliRun, run_cli
from discovery_fixtures import Fleet, unreadable_checkout
from github_fixtures import FakeForge
from store_fixtures import push_item_tree, state_ref_body

from aco import body, forge, forge_records, github, items

CHILD = "example/child"
PROGRAM = "example/program"
PARENT = f"{PROGRAM}#1511"
SENTENCE = "The first slice landed."
PROGRAM_BODY = complete_contract("Plan the second slice.", now="Ready.")
CHILD_BODY = complete_contract("Ship it.")
STATE_REF_CONFIG = 'storage = "state-ref"\n'
STATE_REF_BLOCK = 'version = 1\nnow = "Ready."\nnext = "Ship it."\ndone_when = "D"\n'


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


def _keep_in_state_ref(fleet: Fleet, name: str, checkout: Path, number: int) -> None:
    """Item `number` of the `state-ref` repository `name`, whose `now` is `Ready.`."""
    stored = state_ref_body("Prose.", block_toml=STATE_REF_BLOCK)
    push_item_tree(
        fleet.bare_parent / f"{name}.git",
        checkout,
        {f"{items.format_item_id(number)}.md": stored.encode()},
    )


def test_the_sentence_lands_in_a_state_ref_repository(
    child: FakeForge, fleet: Fleet, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-108."""
    checkout = fleet.add("program", FakeForge(), STATE_REF_CONFIG)
    _keep_in_state_ref(fleet, "program", checkout, 1511)

    appended = run_cli(["item", "edit", PARENT, "--now-append", SENTENCE], capsys)
    shown = run_cli(["item", "show", PARENT, "--json"], capsys)

    assert appended.stdout == f"EDITED aco-0005e7 now=Ready. {SENTENCE}\n"
    assert json.loads(shown.stdout)["now"] == f"Ready. {SENTENCE}"
    assert child.body_writes == []


@pytest.mark.parametrize(
    ("own_parent", "named"),
    [
        pytest.param(
            forge_records.IssueReference(PROGRAM, 1), f"{PROGRAM}#1", id="a-parent-beside-it"
        ),
        pytest.param(
            forge_records.IssueReference(CHILD, 2),
            "aco-000002",
            id="a-parent-in-the-calling-repository",
        ),
    ],
)
def test_another_repositorys_item_names_its_parent_as_the_calling_one_reads_it(
    own_parent: forge_records.IssueReference,
    named: str,
    child: FakeForge,
    program: FakeForge,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: ITEM-107."""
    program.issue_references[1511] = _issue(PROGRAM_BODY, parent=own_parent)

    shown = run_cli(["item", "show", PARENT, "--json"], capsys)

    assert json.loads(shown.stdout)["parent"] == named


@pytest.mark.parametrize("own_config", ["", STATE_REF_CONFIG], ids=["github", "state-ref"])
def test_this_repositorys_own_qualified_name_needs_no_configured_root(
    own_config: str,
    monkeypatch: pytest.MonkeyPatch,
    fleet: Fleet,
    config_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: ITEM-109."""
    checkout = fleet.add("child", _forge_of(CHILD, {7: _issue(CHILD_BODY)}), own_config)
    _keep_in_state_ref(fleet, "child", checkout, 7)
    monkeypatch.chdir(checkout)
    config_file.unlink()
    own = f"{CHILD}#7"

    shown = run_cli(["item", "show", own], capsys)
    appended = run_cli(["item", "edit", own, "--now-append", SENTENCE], capsys)
    sized = run_cli(["item", "edit", own, "--size", "S"], capsys)

    assert [result.status for result in (shown, appended, sized)] == [0, 0, 0]
    assert shown.stdout.startswith("aco-000007 · #7 · open · parent none ")


def _assert_refused_without_a_write(
    result: CliRun, stderr: str, reason: str, flags: list[str], fleet: Fleet
) -> None:
    assert result.status == 2
    assert result.stderr.startswith(stderr)
    if flags:
        assert json.loads(result.stdout)["reason"] == reason
    for fake in fleet.forges.values():
        assert (fake.body_writes, fake.retyped_items, fake.added_labels) == ([], [], [])


def _now_append_only(command: str) -> str:
    return (
        "ERROR: item edit writes only --now-append in another repository; "
        f"edit {command} from that repository's checkout\n"
    )


def _foreign_repo(repository: str) -> str:
    return (
        f"ERROR: forge target {repository} does not match canonical remote {CHILD}; "
        "run aco from that repository's checkout\n"
    )


APPEND = ["--now-append", SENTENCE]
PRECONDITION = "precondition_failed"
USAGE = "invalid_usage"


@pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
@pytest.mark.parametrize(
    ("command", "stderr", "reason"),
    [
        pytest.param(
            ["item", "edit", PARENT, "--size", "S"],
            _now_append_only(PARENT),
            PRECONDITION,
            id="size",
        ),
        pytest.param(
            ["item", "edit", PARENT, "--kind", "container"],
            _now_append_only(PARENT),
            PRECONDITION,
            id="kind",
        ),
        pytest.param(
            ["item", "edit", PARENT, "--base", f"sha256:{'0' * 64}"],
            _now_append_only(PARENT),
            PRECONDITION,
            id="whole-body",
        ),
        pytest.param(
            ["item", "edit", PARENT, "--restore-revision"],
            _now_append_only(PARENT),
            PRECONDITION,
            id="restore-revision",
        ),
        pytest.param(
            ["item", "show", "example/absent#4"],
            "ERROR: no repository example/absent found\n",
            PRECONDITION,
            id="show-undiscovered",
        ),
        pytest.param(
            ["item", "edit", "example/absent#4", *APPEND],
            "ERROR: no repository example/absent found\n",
            PRECONDITION,
            id="append-undiscovered",
        ),
        pytest.param(
            ["item", "show", "example/broken#4"],
            "ERROR: repository example/broken is unreadable: {root}/broken: ",
            PRECONDITION,
            id="show-unreadable",
        ),
        pytest.param(
            ["item", "edit", "example/broken#4", *APPEND],
            "ERROR: repository example/broken is unreadable: {root}/broken: ",
            PRECONDITION,
            id="append-unreadable",
        ),
        pytest.param(
            ["item", "show", f"{PROGRAM}#99"],
            f"ERROR: #99 does not exist in {PROGRAM}\n",
            PRECONDITION,
            id="show-missing-number",
        ),
        pytest.param(
            ["item", "edit", f"{PROGRAM}#99", *APPEND],
            "ERROR: #99 does not exist\n",
            PRECONDITION,
            id="append-missing-number",
        ),
        pytest.param(
            ["--repo", "example/other", "item", "show", "example/absent#4"],
            _foreign_repo("example/other"),
            PRECONDITION,
            id="show-beside-a-foreign-repo",
        ),
        pytest.param(
            ["--repo", "example/absent", "item", "edit", "example/absent#4", *APPEND],
            _foreign_repo("example/absent"),
            PRECONDITION,
            id="append-beside-the-items-repo",
        ),
        pytest.param(
            ["item", "show", "a/b#x"],
            "ERROR: 'a/b#x' is not OWNER/REPO#n\n",
            USAGE,
            id="no-number",
        ),
        pytest.param(
            ["item", "edit", "a/b/c#5", *APPEND],
            "ERROR: repository must be OWNER/REPO, not 'a/b/c'\n",
            USAGE,
            id="no-repository-shape",
        ),
        pytest.param(
            ["item", "close", "a/b#5"],
            "ERROR: 'a/b#5' is not an item reference; use aco-xxxxxx, #n, or the bare number n\n",
            USAGE,
            id="close-takes-no-repository",
        ),
    ],
)
def test_a_refused_name_of_another_repositorys_item_writes_nothing(
    command: list[str],
    stderr: str,
    reason: str,
    flags: list[str],
    child: FakeForge,
    program: FakeForge,
    fleet: Fleet,
    root: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: ITEM-10, ITEM-68, ITEM-78, ITEM-110, ITEM-111, ITEM-112, PIN-08."""
    program.issue_references[99] = forge.ItemReference(forge.ItemState.MISSING)
    unreadable_checkout(root / "broken", "https://github.com/example/broken")

    result = run_cli(
        [*command, *flags], capsys, stdin=PROGRAM_BODY if "--base" in command else None
    )

    _assert_refused_without_a_write(result, stderr.format(root=root), reason, flags, fleet)


@pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
@pytest.mark.parametrize(
    "command",
    [["item", "show", "example/absent#4"], ["item", "edit", "example/absent#4", *APPEND]],
    ids=["show", "append"],
)
def test_repo_beside_another_repositorys_item_is_refused_under_state_ref(
    command: list[str],
    flags: list[str],
    monkeypatch: pytest.MonkeyPatch,
    fleet: Fleet,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: ITEM-110, PIN-04."""
    monkeypatch.chdir(fleet.add("child", FakeForge(), STATE_REF_CONFIG))

    result = run_cli(["--repo", CHILD, *command, *flags], capsys)

    stderr = "ERROR: --repo is meaningless under storage = state-ref\n"
    _assert_refused_without_a_write(result, stderr, PRECONDITION, flags, fleet)
