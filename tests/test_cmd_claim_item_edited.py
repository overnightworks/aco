"""`aco claim` under `storage = "state-ref"` when the item changes after the checks read it
(`docs/specs/claim.spec.md` CLM-31), against a real bare remote."""

from pathlib import Path

import pytest
from cli_fixtures import fresh_observation, set_git_identity
from store_fixtures import (
    enter_claim_lane,
    seed_state_ref_checkout,
    state_ref_body,
)

from aco import checkout, items, protocol, store
from aco import cli as issue_claim

pytestmark = pytest.mark.integration


ITEM_ID = items.format_item_id(1)


def _item_text(prose: str) -> bytes:
    return state_ref_body(prose, 'scope = ["src/work.py"]\n', title="Item 1").encode()


def _edit_item_under_the_claims_push(
    monkeypatch: pytest.MonkeyPatch, worktree: Path, bare_remote: Path
) -> None:
    """The edit lands after the claim's write read the ref, so its first push is rejected and
    only the retry sees the edited item."""
    real_push = store.GitPushTransport.push
    edit_pending = [True]

    def edit_lands_first(
        transport: store.GitPushTransport,
        *,
        worktree: Path,
        remote: str,
        ref: str,
        new_oid: protocol.ObjectId,
    ) -> None:
        if edit_pending:
            edit_pending.clear()
            store.commit_transition(
                observed=fresh_observation(worktree, bare_remote),
                subject=store.TransitionSubject(f"write item {ITEM_ID}"),
                intent=protocol.ItemWriteIntent(
                    item_id=ITEM_ID,
                    expected=store.hash_blob(worktree, _item_text("Item.")),
                    new_oid=store.hash_blob(worktree, _item_text("Item, edited.")),
                    operation_id="edit-op",
                ),
            )
        real_push(transport, worktree=worktree, remote=remote, ref=ref, new_oid=new_oid)

    monkeypatch.setattr(store.GitPushTransport, "push", edit_lands_first)


def test_a_claim_whose_item_is_edited_after_its_checks_refuses_and_writes_no_claim(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
) -> None:
    """Spec: CLM-31."""
    set_git_identity(monkeypatch)
    seed_state_ref_checkout(
        monkeypatch, tmp_path, bare_remote, worktree, {f"{ITEM_ID}.md": _item_text("Item.")}
    )
    enter_claim_lane(monkeypatch, worktree)
    monkeypatch.setenv(checkout.ACO_AGENT_ENV, "Codex Sol")
    _edit_item_under_the_claims_push(monkeypatch, worktree, bare_remote)

    status = issue_claim.main(["claim", ITEM_ID, "--scope", "src/work.py"])

    captured = capsys.readouterr()
    assert status == 2
    assert "was written since it was read" in captured.err
    assert not store.fetch_state(worktree=worktree, remote=f"file://{bare_remote}").claims
