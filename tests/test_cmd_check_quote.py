"""`aco check <n>` on an item whose stored body carries an edited quote of his words
(`specs/body-block.spec.md` BODY-177). The cases of `aco check -` are in
`test_cmd_check_attempt.py` and `test_cmd_check_tables.py`."""

from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, hand_written, served_issue, state_ref_attempt_file
from cli_fixtures import run_cli
from github_fixtures import serve_forge
from said_twice_tables import words_of
from store_fixtures import seed_state_ref_checkout

FIRST = words_of("Try it weekly, and drop it if nobody reads it.")
EDITED_FIRST = {**FIRST, "text": "Try it monthly, and drop it if nobody reads it."}
EDITED_ENTRY = (
    "attempt.words[0].hash: attempt.words[0] was edited after it was recorded; "
    "a corrected quote is recorded anew"
)


@pytest.mark.usefixtures("github_world")
def test_check_of_an_issue_edited_past_aco_names_the_quote(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: BODY-177, CHECK-06 -- the stored body, edited past aco, is named by number."""
    stored = hand_written({**ENDED_TABLE, "words": [EDITED_FIRST]})
    serve_forge(monkeypatch, served_issue(stored))

    result = run_cli(["check", "7"], capsys)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        f"ISSUE #7 body malformed: {EDITED_ENTRY}\n",
    )


def test_check_of_a_hand_written_state_ref_item_names_the_quote(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: BODY-177, BODY-52 -- a file written past aco is refused as malformed."""
    stored = state_ref_attempt_file({**ENDED_TABLE, "words": [EDITED_FIRST]})
    files = {"aco-000001.md": stored}
    seed_state_ref_checkout(monkeypatch, tmp_path, bare_remote, worktree, files)

    result = run_cli(["check", "aco-000001"], capsys)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        f"ERROR: item aco-000001 has a malformed aco block (body malformed: {EDITED_ENTRY}); "
        "repair it with aco item edit aco-000001 --base <body_hash> and a body whose aco block "
        "carries a valid [record]; aco item show aco-000001 --json prints the body_hash\n",
    )
