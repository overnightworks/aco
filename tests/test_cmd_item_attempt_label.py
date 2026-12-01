"""The `attempt` label follows the `[attempt]` table on the writes that can add it
(`specs/item.spec.md` ITEM-83..ITEM-85): `aco item new` and a whole-body `aco item edit`
under `github`, and none under `state-ref`. `aco outcome`'s own label is in
`test_cmd_outcome.py`."""

import json
from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, OPEN_TABLE, hand_written, state_ref_attempt_file
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import CliRun, run_cli, set_git_identity
from github_fixtures import FakeForge, serve_forge
from item_base import edit_item
from store_fixtures import seed_state_ref_checkout

from aco import body, forge, item_attempt, protocol

LABEL = item_attempt.ATTEMPT_LABEL
NO_ATTEMPT = block_body(MINIMAL_BLOCK_TOML)
ATTEMPT = hand_written(OPEN_TABLE)
NEW_ITEM = ["item", "new", "--title", "Neue Karte", "--not-a-twin"]
STATE_REF_ITEM = "aco-000001"


def _item_seven(raw: str) -> FakeForge:
    reference = forge.ItemReference(forge.ItemState.OPEN, "Karte", raw)
    return FakeForge(issue_references={7: reference})


def _partial_write_envelope(number: int) -> dict[str, object]:
    sentence = (
        f"#{number} is written, but the label {LABEL} was not set: label refused (simulated); "
        f"set it with gh issue edit {number} --add-label {LABEL}"
    )
    return {
        "ok": False,
        "reason": "partial_write",
        "written": number,
        "failed": f"set the label {LABEL} on #{number}",
        "message": sentence,
    }


def _partial_write(result: CliRun) -> tuple[int | str | None, object]:
    """The exit status and the `--json` envelope of a refused write, its stderr being the
    envelope's own sentence."""
    envelope = json.loads(result.stdout)
    assert result.stderr == f"ERROR: {envelope['message']}\n"
    return result.status, envelope


@pytest.mark.usefixtures("github_world")
class TestGitHub:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            pytest.param(ATTEMPT, [(900, LABEL)], id="with-the-table"),
            pytest.param(hand_written(ENDED_TABLE), [(900, LABEL)], id="with-an-ended-table"),
            pytest.param(NO_ATTEMPT, [], id="without-the-table"),
        ],
    )
    def test_item_new_sets_the_label_only_for_a_body_with_the_table(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        raw: str,
        expected: list[tuple[int, str]],
    ) -> None:
        """Spec: ITEM-83 -- `item new` sets `attempt` on the issue it created, after the
        create, when its body carries the table."""
        client = serve_forge(monkeypatch, FakeForge())
        result = run_cli(NEW_ITEM, capsys, stdin=raw)
        assert (result.status, client.added_labels) == (0, expected)

    @pytest.mark.parametrize(
        ("stored", "piped", "expected"),
        [
            pytest.param(NO_ATTEMPT, ATTEMPT, [(7, LABEL)], id="a-body-that-adds-the-table"),
            pytest.param(ATTEMPT, ATTEMPT, [(7, LABEL)], id="an-unchanged-body-with-the-table"),
            pytest.param(NO_ATTEMPT, NO_ATTEMPT, [], id="an-unchanged-body-without-it"),
        ],
    )
    def test_a_whole_body_edit_sets_the_label_when_its_body_carries_the_table(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        stored: str,
        piped: str,
        expected: list[tuple[int, str]],
    ) -> None:
        """Spec: ITEM-84 -- a whole-body `item edit` sets `attempt` after its write, an
        unchanged body included, so a repeat finishes a call whose label failed."""
        client = serve_forge(monkeypatch, _item_seven(stored))
        result = edit_item("7", capsys, stdin=piped)
        assert (result.status, client.added_labels) == (0, expected)

    def test_item_new_with_a_label_the_forge_refuses_leaves_the_issue_and_names_the_repair(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: ITEM-85 -- the issue stands, exit 2, `partial_write` with `written` and
        `failed`, and the sentence names the command that sets the label by hand."""
        served = FakeForge(add_label_error=protocol.ClaimError("label refused (simulated)"))
        client = serve_forge(monkeypatch, served)
        result = run_cli([*NEW_ITEM, "--json"], capsys, stdin=ATTEMPT)
        assert _partial_write(result) == (2, _partial_write_envelope(900))
        assert (len(client.created_issues), client.added_labels) == (1, [(900, LABEL)])

    def test_an_edit_with_a_label_the_forge_refuses_leaves_the_body_and_names_the_repair(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: ITEM-85 -- the same for a whole-body `item edit`."""
        served = _item_seven(NO_ATTEMPT)
        served.add_label_error = protocol.ClaimError("label refused (simulated)")
        client = serve_forge(monkeypatch, served)
        base = json.loads(run_cli(["item", "show", "7", "--json"], capsys).stdout)["body_hash"]
        result = run_cli(["item", "edit", "7", "--base", base, "--json"], capsys, stdin=ATTEMPT)
        assert _partial_write(result) == (2, _partial_write_envelope(7))
        assert (client.item_bodies[7], client.added_labels) == (ATTEMPT, [(7, LABEL)])

    def test_a_repeated_edit_sets_the_label_the_first_one_could_not(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: ITEM-84, ITEM-85 -- the same call, once the cause is gone, sets the label."""
        served = _item_seven(NO_ATTEMPT)
        served.add_label_error = protocol.ClaimError("label refused (simulated)")
        client = serve_forge(monkeypatch, served)
        first = edit_item("7", capsys, stdin=ATTEMPT)
        client.add_label_error = None
        second = edit_item("7", capsys, stdin=ATTEMPT)
        assert (first.status, second.status, client.added_labels) == (
            2,
            0,
            [(7, LABEL), (7, LABEL)],
        )

    def test_item_close_still_refuses_with_the_forge_closes_its_issues_sentence(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: PIN-11 -- an ended attempt does not change `item close` under `github`."""
        serve_forge(monkeypatch, _item_seven(hand_written(ENDED_TABLE)))
        result = run_cli(["item", "close", "7"], capsys)
        assert (result.status, result.stderr) == (
            2,
            "ERROR: the forge closes its issues; aco never governs them\n",
        )


class TestStateRef:
    @pytest.fixture(autouse=True)
    def commit_identity(self, monkeypatch: pytest.MonkeyPatch) -> None:
        set_git_identity(monkeypatch)

    @pytest.fixture(autouse=True)
    def seeded(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        bare_remote: Path,
        worktree: Path,
    ) -> None:
        """A state-ref checkout whose item `STATE_REF_ITEM` is no attempt."""
        seed_state_ref_checkout(
            monkeypatch,
            tmp_path,
            bare_remote,
            worktree,
            {f"{STATE_REF_ITEM}.md": state_ref_attempt_file(None)},
        )

    def test_item_new_with_the_table_calls_no_label(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: ITEM-86 -- a state-ref item carries no forge label: `item new` with the
        table creates the item and makes no label call, which the state-ref forge refuses."""
        result = run_cli(NEW_ITEM, capsys, stdin=ATTEMPT)
        assert (result.status, result.stdout.startswith("aco-"), result.stderr) == (0, True, "")

    def test_a_whole_body_edit_adding_the_table_calls_no_label(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: ITEM-86 -- the same for a whole-body `item edit`."""
        stored = json.loads(run_cli(["item", "show", STATE_REF_ITEM, "--json"], capsys).stdout)
        located = body.locate_block(stored["body"])
        piped = body.replace_block(
            stored["body"], located, {**located.data, item_attempt.ATTEMPT_KEY: OPEN_TABLE}
        )
        result = run_cli(
            ["item", "edit", STATE_REF_ITEM, "--base", stored["body_hash"]], capsys, stdin=piped
        )
        assert result.status == 0
