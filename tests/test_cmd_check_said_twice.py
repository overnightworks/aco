"""`aco check -` on a body whose block carries a `said_twice` table
(`specs/body-block.spec.md`, E-BODY-27 and E-BODY-28). The table's cases are
`tests/test_item_said_twice.py`."""

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli
from mcp_echoes import without
from said_twice_tables import RECORD, WORDS, hand_written

pytestmark = pytest.mark.usefixtures("clone")


@pytest.mark.parametrize(
    "raw_body",
    [
        pytest.param(block_body(MINIMAL_BLOCK_TOML), id="no-table"),
        pytest.param(hand_written(RECORD), id="complete-record"),
    ],
)
def test_check_prints_body_ok_for_a_block_without_the_table_and_for_a_complete_record(
    capsys: pytest.CaptureFixture[str], raw_body: str
) -> None:
    """Spec: BODY-146, BODY-147. Example: E-BODY-27."""
    result = run_cli(["check", "-"], capsys, stdin=raw_body)

    assert (result.status, result.stdout) == (0, "body ok\n")


@pytest.mark.parametrize(
    ("table", "refusal"),
    [
        pytest.param(
            {**RECORD, "cause": "not_asked"},
            "said_twice.cause: said_twice.cause must be not_written, not_found, or not_followed",
            id="a-fourth-cause",
        ),
        pytest.param(
            {**RECORD, "words": {**WORDS, "hash": "abc"}},
            "said_twice.words.hash: "
            "said_twice.words.hash must be sha256: followed by 64 lowercase hex digits",
            id="hash-without-its-form",
        ),
        pytest.param(
            without(RECORD, "words"),
            "said_twice.words: said_twice.words must be a table",
            id="without-the-words-table",
        ),
    ],
)
def test_check_refuses_a_said_twice_table_by_its_key_with_exit_2(
    capsys: pytest.CaptureFixture[str], table: dict[str, object], refusal: str
) -> None:
    """Spec: BODY-149, BODY-153, BODY-155. Examples: E-BODY-27, E-BODY-28."""
    result = run_cli(["check", "-"], capsys, stdin=hand_written(table))

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr == f"body malformed: {refusal}\n"
