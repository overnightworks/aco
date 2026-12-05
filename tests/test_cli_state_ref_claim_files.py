"""`aco status` over hand-edited claim files on a real `refs/aco/state`: a malformed claim key,
text field or commit id stops the read with the named refusal (CLAIM-59, CLAIM-62, CLAIM-64,
STAT-18)."""

import json
from pathlib import Path

import pytest
from store_fixtures import (
    SeedItem,
    blob,
    push_raw_state_tree,
    raw_tree,
    state_ref_body,
    state_ref_tip,
)

from aco import cli as issue_claim
from aco import protocol, store

pytestmark = pytest.mark.integration


def _push_hand_edited_claims(
    worktree: Path, remote: Path, claim_names: list[str], **edited_fields: str
) -> str:
    """Push a state tree whose claim files hold one valid claim body, with `edited_fields` (raw
    TOML values) replacing its fields; returns the new state tip."""
    state_tip = state_ref_tip(remote)
    assert state_tip is not None
    fields = {
        "claim_id": '"a1"',
        "agent": '"Ada"',
        "role": '"builder"',
        "base": f'"{"c" * 40}"',
        "branch": '"claude/issue-72-cut"',
        "scope": '["src/x.py"]',
        "opened_commit": f'"{state_tip}"',
        **edited_fields,
    }
    claim_blob = blob(
        worktree, "".join(f"{key} = {text}\n" for key, text in fields.items()).encode()
    )
    claims_tree = raw_tree(
        worktree, [("100644", "blob", claim_blob, f"{name}.toml") for name in claim_names]
    )
    return push_raw_state_tree(
        remote,
        worktree,
        [
            ("100644", "blob", blob(worktree, b"version = 2\n"), "schema.toml"),
            ("040000", "tree", claims_tree, store.CLAIMS_DIRECTORY),
        ],
        successor_of=state_tip,
    )


_UNREADABLE_NUMBERS = (
    pytest.param("²", id="superscript-digit"),
    pytest.param("٧٢", id="non-ascii-digits"),
    pytest.param("7" * (protocol.MAXIMUM_ISSUE_NUMBER_DIGITS + 1), id="past-the-bound"),
    pytest.param("7" * 5000, id="past-the-int-digit-limit"),
)


@pytest.mark.parametrize("number", _UNREADABLE_NUMBERS)
@pytest.mark.parametrize("as_json", [False, True], ids=["text", "json"])
def test_status_refuses_a_state_ref_claim_key_whose_issue_number_is_unreadable(
    capsys: pytest.CaptureFixture[str],
    seed_item: SeedItem,
    bare_remote: Path,
    worktree: Path,
    number: str,
    as_json: bool,
) -> None:
    """Spec: CLAIM-64, STAT-18. A hand-corrupted `claims/issue-<number>.toml` beside a
    valid `issue-72` stops the read with the named refusal, never a traceback
    and never a second claim on issue 72."""
    seed_item(state_ref_body("Item.").encode())
    _push_hand_edited_claims(worktree, bare_remote, ["issue-72", f"issue-{number}"])
    refusal = f"claim key has a malformed issue number: 'issue-{number}'"

    status = issue_claim.main(["status", *(["--json"] if as_json else [])])

    assert status == 2
    captured = capsys.readouterr()
    if as_json:
        payload = json.loads(captured.out)
        assert (payload["ok"], payload["reason"], payload["message"]) == (
            False,
            "unavailable",
            refusal,
        )
    else:
        assert captured.err == f"ERROR: {refusal}\n"


@pytest.mark.parametrize(
    ("field", "value", "sentence"),
    [
        pytest.param("agent", '""', "field 'agent' must be non-empty text", id="text-field-empty"),
        pytest.param("base", '"not-a-sha"', "has a malformed commit id", id="commit-id-not-hex"),
    ],
)
def test_status_refuses_a_hand_edited_claim_file_whose_text_or_commit_id_field_is_malformed(
    capsys: pytest.CaptureFixture[str],
    seed_item: SeedItem,
    bare_remote: Path,
    worktree: Path,
    field: str,
    value: str,
    sentence: str,
) -> None:
    """Spec: CLAIM-59, CLAIM-62."""
    seed_item(state_ref_body("Item.").encode())
    state_tip = _push_hand_edited_claims(worktree, bare_remote, ["issue-72"], **{field: value})

    status = issue_claim.main(["status"])

    assert status == 2
    assert capsys.readouterr().err == (
        f"ERROR: claim file issue-72.toml at {state_tip} {sentence}\n"
    )
