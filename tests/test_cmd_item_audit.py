"""`aco item new --audit NAME` opens the item with the label of the `[[audit]]` entry `NAME`
(`docs/specs/item.spec.md` ITEM-102..ITEM-106), under either storage."""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from attempt_tables import OPEN_TABLE, hand_written
from audit_world import LABEL, NAME, entry_toml
from board_fixtures import board_issue, complete_contract, write_repository_config
from cli_fixtures import forbid_github_construction, run_cli, set_git_identity
from github_fixtures import FakeForge, serve_forge
from store_fixtures import SeedItem, state_ref_body, state_ref_tip

from aco import board_config, body, item_attempt, protocol
from aco.untyped_data import is_table

pytestmark = pytest.mark.integration


BODY = complete_contract("Ship it.")
NEW_ITEM = ["item", "new", "--title", "Audit findings", "--not-a-twin", "--audit"]
SPACED_LABEL = "audit findings"
PARENT = 90


def _labels_of(stored_body: str) -> object:
    record = body.locate_block(stored_body).data["record"]
    assert is_table(record)
    return record["labels"]


@pytest.mark.usefixtures("github_world")
class TestGitHub:
    @pytest.fixture(autouse=True)
    def entry(self, github_clone: Path) -> None:
        write_repository_config(github_clone, entry_toml())

    def test_item_new_labels_the_created_issue_with_the_entrys_label(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: ITEM-102, ITEM-104."""
        client = serve_forge(monkeypatch, FakeForge())

        result = run_cli([*NEW_ITEM, NAME], capsys, stdin=BODY)

        assert (result.status, result.stdout) == (0, "#900\n")
        assert client.added_labels == [(900, LABEL)]

    def test_an_attempt_body_gets_the_entrys_label_and_the_attempt_label(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: ITEM-102 -- `--audit` adds to what `item new` already does."""
        client = serve_forge(monkeypatch, FakeForge())

        result = run_cli([*NEW_ITEM, NAME], capsys, stdin=hand_written(OPEN_TABLE))

        assert result.status == 0
        assert client.added_labels == [(900, LABEL), (900, item_attempt.ATTEMPT_LABEL)]

    @pytest.mark.parametrize(
        ("refused", "unset"),
        [
            pytest.param(LABEL, (LABEL, item_attempt.ATTEMPT_LABEL), id="the-audit-label"),
            pytest.param(
                item_attempt.ATTEMPT_LABEL,
                (item_attempt.ATTEMPT_LABEL,),
                id="the-attempt-label",
            ),
        ],
    )
    def test_a_refused_label_names_every_label_still_unset(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        refused: str,
        unset: tuple[str, ...],
    ) -> None:
        """Spec: ITEM-83, ITEM-85, ITEM-104."""
        client = serve_forge(monkeypatch, FakeForge())
        add_label = client.add_label

        def refuse_one(number: int, label: str) -> None:
            if label == refused:
                client.add_label_error = protocol.ClaimError("label refused (simulated)")
            add_label(number, label)

        monkeypatch.setattr(client, "add_label", refuse_one)

        result = run_cli([*NEW_ITEM, NAME], capsys, stdin=hand_written(OPEN_TABLE))

        flags = " ".join(f"--add-label {label}" for label in unset)
        assert result.status == 2
        assert result.stderr.endswith(f"gh issue edit 900 {flags}\n")

    @pytest.mark.parametrize(
        ("label", "command"),
        [
            pytest.param(LABEL, f"--add-label {LABEL}", id="a-plain-label"),
            pytest.param(SPACED_LABEL, f"--add-label '{SPACED_LABEL}'", id="a-label-with-a-space"),
        ],
    )
    def test_a_label_the_forge_refuses_leaves_the_issue_and_names_the_repair(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        github_clone: Path,
        label: str,
        command: str,
    ) -> None:
        """Spec: ITEM-104."""
        write_repository_config(github_clone, entry_toml(label=label))
        client = serve_forge(
            monkeypatch,
            FakeForge(add_label_error=protocol.ClaimError("label refused (simulated)")),
        )

        result = run_cli([*NEW_ITEM, NAME, "--json"], capsys, stdin=BODY)

        sentence = (
            f"#900 is written, but the label {label} was not set: label refused (simulated); "
            f"set it with gh issue edit 900 {command}"
        )
        envelope = json.loads(result.stdout)
        assert (result.status, envelope) == (
            2,
            {
                "ok": False,
                "reason": "partial_write",
                "written": 900,
                "failed": f"set the label {label} on #900",
                "message": sentence,
            },
        )
        assert len(client.created_issues) == 1

    @pytest.mark.parametrize(
        ("forge_failure", "repair", "failed"),
        [
            pytest.param(
                "fail_create_child_relation",
                "record that sub-issue relation on the forge by hand",
                f"record #900 as a sub-issue of #{PARENT}",
                id="the-parent-relation",
            ),
            pytest.param(
                "drop_created_issue_type",
                f"set that type and record it under #{PARENT} on the forge by hand",
                "set #900's type Task",
                id="the-issue-type",
            ),
        ],
    )
    def test_a_write_failing_before_the_label_names_the_label_as_unset_too(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        forge_failure: str,
        repair: str,
        failed: str,
    ) -> None:
        """Spec: ITEM-105."""
        parent = board_issue(PARENT, "Epic", BODY, kind=body.ItemKind.CONTAINER)
        served = FakeForge(board_issues=(parent,))
        setattr(served, forge_failure, True)
        client = serve_forge(monkeypatch, served)

        result = run_cli([*NEW_ITEM, NAME, "--parent", str(PARENT), "--json"], capsys, stdin=BODY)

        envelope = json.loads(result.stdout)
        assert (result.status, envelope["written"], envelope["failed"]) == (2, 900, failed)
        assert envelope["message"].endswith(
            f"; {repair}; the label {LABEL} was not set, set it with "
            f"gh issue edit 900 --add-label {LABEL}"
        )
        assert client.added_labels == []


@dataclass(frozen=True)
class Refusal:
    entries: str
    sentence: str


REFUSALS = {
    "an-unknown-name": Refusal(
        entry_toml() + entry_toml(name="other", label="audit-other"),
        "--audit 'nope' names no [[audit]] entry; .aco/board.toml declares scenario, other",
    ),
    "no-entry-at-all": Refusal(
        "", "--audit 'nope' names no [[audit]] entry; .aco/board.toml declares none"
    ),
}


@pytest.mark.usefixtures("github_world")
@pytest.mark.parametrize("refusal", REFUSALS.values(), ids=REFUSALS.keys())
def test_an_unknown_name_refuses_before_the_forge_is_built(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    refusal: Refusal,
) -> None:
    """Spec: ITEM-106 -- nothing of the forge is read or written."""
    write_repository_config(github_clone, refusal.entries)
    forbid_github_construction(monkeypatch)

    result = run_cli([*NEW_ITEM, "nope"], capsys, stdin=BODY)

    assert (result.status, result.stderr) == (2, f"ERROR: {refusal.sentence}\n")


class TestStateRef:
    @pytest.fixture(autouse=True)
    def seeded(self, monkeypatch: pytest.MonkeyPatch, seed_item: SeedItem, worktree: Path) -> None:
        set_git_identity(monkeypatch)
        seed_item(state_ref_body("Seeded.").encode())
        config = worktree / board_config.CONFIG_PATH
        config.write_text(config.read_text(encoding="utf-8") + entry_toml(), encoding="utf-8")

    def test_item_new_records_the_entrys_label(self, capsys: pytest.CaptureFixture[str]) -> None:
        """Spec: ITEM-103."""
        result = run_cli([*NEW_ITEM, NAME], capsys, stdin=BODY)

        assert result.status == 0
        shown = run_cli(["item", "show", result.stdout.strip(), "--json"], capsys)
        assert _labels_of(json.loads(shown.stdout)["body"]) == [LABEL]

    def test_an_unknown_name_writes_nothing(
        self, capsys: pytest.CaptureFixture[str], bare_remote: Path
    ) -> None:
        """Spec: ITEM-106."""
        seeded = state_ref_tip(bare_remote)

        result = run_cli([*NEW_ITEM, "nope", "--json"], capsys, stdin=BODY)

        assert (result.status, json.loads(result.stdout)["reason"]) == (2, "precondition_failed")
        assert state_ref_tip(bare_remote) == seeded
