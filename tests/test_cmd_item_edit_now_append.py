"""`aco item edit --now-append` writes only the block's `now` under both storages
(`docs/specs/item.spec.md` ITEM-90, ITEM-91, ITEM-92, ITEM-93, ITEM-50): the sentence joins
the `now` after one space, the prose and every other field stay, and no stdin is read. The
forge is the only fake."""

import json

import pytest
from board_fixtures import block_body
from caller_world import CallerWorld, updated_at
from cli_fixtures import run_cli
from github_fixtures import FakeForge, serve_forge

from aco import body, forge
from aco.cmd_item_edit import appended_now

pytestmark = pytest.mark.integration


PROSE = "Prose above the block."
SENTENCE = 'Landed with "PR" #7 \\ done.'
NO_NOW_BLOCK = 'version = 1\nnext = "X"\ndone_when = "D"\n'


def test_the_sentence_joins_the_now_and_the_prose_stays_byte_for_byte(
    caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-90 -- the sentence follows the `now` after one space, quotes and backslashes
    read back as given, the prose above the block is unchanged and state-ref moves
    `record.updated_at`."""
    caller_world.seed(PROSE)
    before = updated_at(caller_world.stored())

    result = run_cli(["item", "edit", caller_world.item, "--now-append", SENTENCE], capsys)

    stored = caller_world.stored()
    assert (updated_at(stored) != before) == (caller_world.storage is body.Storage.STATE_REF)
    assert body.locate_block(stored).data["now"] == f"N {SENTENCE}"
    assert stored.partition("```aco")[0] == f"{PROSE}\n\n"
    assert result.status == 0


def test_the_json_names_the_item_and_the_now_as_stored(
    caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-91 -- `--json` carries `reason: "edited"`, then `item` and `now`."""
    caller_world.seed(PROSE)

    result = run_cli(
        ["item", "edit", caller_world.item, "--now-append", SENTENCE, "--json"], capsys
    )

    envelope = json.loads(result.stdout)
    assert (result.status, envelope["reason"], list(envelope)[-2:]) == (
        0,
        "edited",
        ["item", "now"],
    )
    assert envelope["now"] == f"N {SENTENCE}"


DISPLAY_CONTROLS = {"escape": ("\x1b", "\\x1b"), "bidi-override": ("\u202e", "\\u202e")}


@pytest.mark.parametrize(
    ("control", "printed_escape"), DISPLAY_CONTROLS.values(), ids=list(DISPLAY_CONTROLS)
)
def test_the_printed_now_escapes_a_display_control(
    control: str, printed_escape: str, caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-91 -- the printed `now` shows a display control as its escape."""
    caller_world.seed(PROSE, now=f"N{control}")

    printed = run_cli(["item", "edit", caller_world.item, "--now-append", "Done."], capsys)

    assert printed.stdout == f"EDITED {caller_world.label} now=N{printed_escape} Done.\n"


@pytest.mark.parametrize(
    "control", [control for control, _ in DISPLAY_CONTROLS.values()], ids=list(DISPLAY_CONTROLS)
)
def test_the_json_now_keeps_the_stored_bytes_of_a_display_control(
    control: str, caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-91 -- `--json` carries the `now` as stored."""
    held = f"N{control}"
    caller_world.seed(PROSE, now=held)

    json_run = run_cli(
        ["item", "edit", caller_world.item, "--now-append", "Done.", "--json"], capsys
    )

    assert json.loads(json_run.stdout)["now"] == f"{held} Done."
    assert body.locate_block(caller_world.stored()).data["now"] == f"{held} Done."


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param(" Done.", id="leading-blank"),
        pytest.param("Done. ", id="trailing-blank"),
        pytest.param("One.\nTwo.", id="line-break"),
        pytest.param("One.\tTwo.", id="tab"),
        pytest.param("One.\x1b[2JTwo.", id="display-control"),
        pytest.param("x" * 513, id="over-512-characters"),
    ],
)
def test_a_text_that_is_not_one_bounded_line_is_refused_and_nothing_is_written(
    text: str, caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-92 -- the refusal names the flag, exit 2, and the item holds what it held."""
    caller_world.seed(PROSE)
    before = caller_world.stored()

    result = run_cli(["item", "edit", caller_world.item, "--now-append", text], capsys)

    assert (result.status, result.stderr) == (
        2,
        "ERROR: --now-append must be one bounded non-empty line\n",
    )
    assert caller_world.stored() == before


@pytest.mark.parametrize(
    ("flags", "refusal"),
    [
        pytest.param(
            ["--size", "S"],
            "argument --size: not allowed with argument --now-append",
            id="beside-size",
        ),
        pytest.param(
            ["--base", "sha256:" + "0" * 64],
            "argument --base: not allowed with argument --now-append",
            id="beside-base",
        ),
    ],
)
def test_the_flag_excludes_every_other_edit_at_the_parser(
    flags: list[str], refusal: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-50 -- argparse refuses the second flag, exit 2."""
    result = run_cli(["item", "edit", "72", "--now-append", "Done.", *flags], capsys)

    assert (result.status, result.stderr.strip().splitlines()[-1]) == (
        2,
        f"aco item edit: error: {refusal}",
    )


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize(
    "held",
    [
        pytest.param("prose, no block\n", id="no-block"),
        pytest.param(block_body(NO_NOW_BLOCK), id="block-without-now"),
    ],
)
def test_an_item_without_a_valid_block_is_refused_as_a_size_edit_is(
    held: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-93 -- a body with no valid block, a missing `now` included, refuses and the
    forge writes nothing."""
    client = serve_forge(
        monkeypatch,
        FakeForge(issue_references={72: forge.ItemReference(forge.ItemState.OPEN, "Claims", held)}),
    )

    sized = run_cli(["item", "edit", "72", "--size", "L"], capsys)
    appended = run_cli(["item", "edit", "72", "--now-append", "Done."], capsys)

    assert (appended.status, appended.stderr) == (2, sized.stderr.replace("--size", "--now-append"))
    assert client.item_bodies == {}


@pytest.mark.parametrize(
    ("now", "text", "expected"),
    [
        pytest.param("", "Done.", "Done.", id="empty-now-takes-the-text-alone"),
        pytest.param("Ready.", "Done.", "Ready. Done.", id="text-follows-after-one-space"),
        pytest.param("Done.", "Done.", "Done.", id="now-that-is-the-text-stays"),
        pytest.param("Ready. Done.", "Done.", "Ready. Done.", id="now-ending-in-the-text-stays"),
        pytest.param("Ready.Done.", "Done.", "Ready.Done. Done.", id="text-without-a-space-before"),
    ],
)
def test_the_append_rule_joins_with_one_space_and_never_repeats_the_text(
    now: str, text: str, expected: str
) -> None:
    """Spec: ITEM-90, ITEM-94 -- an empty `now` takes the text alone; a `now` already ending in
    the text after a space is returned as it is."""
    assert appended_now(now, text) == expected
