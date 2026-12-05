"""`aco item edit --restore-revision` under `storage = "state-ref"` (`docs/specs/item.spec.md`):
the flag reads GitHub's edit history, so it refuses by name and writes nothing."""

import json

import pytest
from cli_fixtures import run_cli, set_git_identity
from item_base import shown_body_hash
from store_fixtures import SeedItem, state_ref_body

pytestmark = pytest.mark.integration

ITEM_ID = "aco-000001"


def test_restore_revision_refuses_under_state_ref_and_leaves_the_body(
    seed_item: SeedItem, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-99 -- the flag names the storage it cannot serve, exit 2."""
    set_git_identity(monkeypatch)
    seed_item(state_ref_body("Stored.").encode())
    before = shown_body_hash(ITEM_ID, capsys)

    result = run_cli(["item", "edit", ITEM_ID, "--restore-revision", "--json"], capsys)

    sentence = "--restore-revision reads GitHub's edit history; this board's storage is state-ref"
    envelope = {"ok": False, "reason": "precondition_failed", "message": sentence}
    assert (result.status, json.loads(result.stdout)) == (2, envelope)
    assert shown_body_hash(ITEM_ID, capsys) == before


def test_restore_revision_under_state_ref_refuses_before_reading_the_named_item(
    seed_item: SeedItem, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ITEM-99 -- the refusal comes before any read: an item that does not exist
    gets the storage sentence, not the missing-item one."""
    set_git_identity(monkeypatch)
    seed_item(state_ref_body("Stored.").encode())

    result = run_cli(["item", "edit", "aco-000099", "--restore-revision", "--json"], capsys)

    sentence = "--restore-revision reads GitHub's edit history; this board's storage is state-ref"
    envelope = {"ok": False, "reason": "precondition_failed", "message": sentence}
    assert (result.status, json.loads(result.stdout)) == (2, envelope)
