"""`aco item edit --caller` writes only the item's `[caller]` table under both storages
(`docs/specs/item.spec.md` ITEM-88, ITEM-49, ITEM-51, ITEM-64): the prose and every other key stay,
a repeat writes nothing, and no stdin is read. The forge is the only fake."""

import json
from pathlib import Path

import pytest
from caller_world import CallerWorld, updated_at
from cli_fixtures import empty_harness_socket_on_stdin, run_cli
from github_fixtures import FakeForge, serve_forge

from aco import body, forge

pytestmark = pytest.mark.integration


PROSE = "Prose above the block."


def test_the_edit_writes_the_table_and_keeps_the_prose_byte_for_byte(
    caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-88 -- the table holds the kind, the prose above the block is unchanged and
    state-ref moves `record.updated_at`."""
    caller_world.seed(PROSE)
    before = updated_at(caller_world.stored())

    result = run_cli(["item", "edit", caller_world.item, "--caller", "operator"], capsys)

    stored = caller_world.stored()
    assert (result.status, result.stdout) == (0, f"EDITED {caller_world.label} caller=operator\n")
    assert (updated_at(stored) != before) == (caller_world.storage is body.Storage.STATE_REF)
    assert body.locate_block(stored).data["caller"] == {"kind": "operator"}
    assert stored.partition("```aco")[0] == f"{PROSE}\n\n"


def test_a_kind_already_set_writes_nothing_and_reports_it_unchanged(
    caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-88, ITEM-64 -- the call prints `UNCHANGED`, stores no new body and leaves
    `record.updated_at` where it was."""
    caller_world.seed(PROSE, "person")
    before = caller_world.stored()

    result = run_cli(["item", "edit", caller_world.item, "--caller", "person", "--json"], capsys)

    envelope = json.loads(result.stdout)
    assert (result.status, envelope["reason"], envelope["caller"]) == (0, "unchanged", "person")
    assert caller_world.stored() == before


def test_the_json_names_the_item_and_the_kind(
    caller_world: CallerWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-88 -- `--json` carries `reason: "edited"`, then `item` and `caller`."""
    caller_world.seed(PROSE)

    result = run_cli(["item", "edit", caller_world.item, "--caller", "agent", "--json"], capsys)

    envelope = json.loads(result.stdout)
    assert (result.status, envelope["reason"], list(envelope)[-2:]) == (
        0,
        "edited",
        ["item", "caller"],
    )
    assert envelope["caller"] == "agent"


@pytest.mark.parametrize(
    ("flag", "value", "printed"),
    [
        pytest.param("--caller", "ruling", "caller=ruling", id="caller"),
        pytest.param("--now-append", "Done.", "now=N Done.", id="now-append"),
    ],
)
def test_the_edit_passes_the_socket_an_agent_harness_hands_it_unread(
    flag: str,
    value: str,
    printed: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caller_world: CallerWorld,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: ITEM-51 -- a stdin that never delivers a body is no reason to refuse."""
    caller_world.seed(PROSE)

    with empty_harness_socket_on_stdin(tmp_path) as stdin:
        monkeypatch.setattr("sys.stdin", stdin)
        result = run_cli(["item", "edit", caller_world.item, flag, value], capsys)

    assert (result.status, result.stdout) == (0, f"EDITED {caller_world.label} {printed}\n")


@pytest.mark.usefixtures("github_world")
def test_an_item_without_a_block_is_refused_as_a_size_edit_is(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-88 -- a body with no valid block refuses and the forge writes nothing."""
    client = serve_forge(
        monkeypatch,
        FakeForge(
            issue_references={
                72: forge.ItemReference(forge.ItemState.OPEN, "Claims", "prose, no block\n")
            }
        ),
    )

    sized = run_cli(["item", "edit", "72", "--size", "L"], capsys)
    typed = run_cli(["item", "edit", "72", "--caller", "operator"], capsys)

    assert (typed.status, typed.stderr) == (2, sized.stderr.replace("--size", "--caller"))
    assert client.item_bodies == {}


@pytest.mark.usefixtures("github_world")
def test_an_invalid_whole_on_a_missing_item_is_refused_as_the_missing_item(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A flag's value is checked after the item is read."""
    serve_forge(monkeypatch, FakeForge())

    sized = run_cli(["item", "edit", "72", "--size", "L"], capsys)
    whole = run_cli(["item", "edit", "72", "--whole", ""], capsys)

    assert (whole.status, whole.stderr) == (2, sized.stderr.replace("--size", "--whole"))
