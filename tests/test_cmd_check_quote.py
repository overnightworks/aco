"""`aco check` on a body that carries his quoted words (`specs/body-block.spec.md` BODY-177,
E-BODY-32): an edit in place is named wherever the body is read, a removal reads as before."""

from pathlib import Path

import pytest
from attempt_tables import ENDED_TABLE, hand_written, served_issue, state_ref_attempt_file
from cli_fixtures import run_cli
from github_fixtures import serve_forge
from said_twice_tables import RECORD, words_of
from said_twice_tables import hand_written as said_twice_written
from store_fixtures import seed_state_ref_checkout

FIRST = words_of("Try it weekly, and drop it if nobody reads it.")
EDITED_FIRST = {**FIRST, "text": "Try it monthly, and drop it if nobody reads it."}
SAID = words_of("I said this last week already.")
EDITED_SAID = {**SAID, "text": "I said this last month already."}
EDITED_ENTRY = (
    "attempt.words[0].hash: attempt.words[0] was edited after it was recorded; "
    "a corrected quote is recorded anew"
)
EDITED_SAID_TWICE = (
    "said_twice.words.hash: said_twice.words was edited after it was recorded; "
    "a corrected quote is recorded anew"
)


@pytest.mark.usefixtures("clone")
@pytest.mark.parametrize(
    ("raw_body", "status", "stdout", "stderr"),
    [
        pytest.param(
            hand_written({**ENDED_TABLE, "words": [FIRST]}), 0, "body ok\n", "", id="entry-intact"
        ),
        pytest.param(
            hand_written({**ENDED_TABLE, "words": [EDITED_FIRST]}),
            2,
            "",
            f"body malformed: {EDITED_ENTRY}\n",
            id="entry-edited",
        ),
        pytest.param(hand_written(ENDED_TABLE), 0, "body ok\n", "", id="entry-removed"),
        pytest.param(
            said_twice_written({**RECORD, "words": EDITED_SAID}),
            2,
            "",
            f"body malformed: {EDITED_SAID_TWICE}\n",
            id="said-twice-words-edited",
        ),
    ],
)
def test_check_names_an_edit_of_his_words_and_passes_their_removal(
    capsys: pytest.CaptureFixture[str], raw_body: str, status: int, stdout: str, stderr: str
) -> None:
    """Spec: BODY-177, BODY-178. Example: E-BODY-32."""
    result = run_cli(["check", "-"], capsys, stdin=raw_body)

    assert (result.status, result.stdout, result.stderr) == (status, stdout, stderr)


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
