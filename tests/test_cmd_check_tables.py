"""`aco check -` on a body whose block carries a `said_twice` or a `caller` table
(`specs/body-block.spec.md`, E-BODY-27, E-BODY-28 and E-BODY-30). The tables' cases are
`tests/test_item_said_twice.py` and `tests/test_item_caller.py`."""

import pytest
from attempt_tables import written_by_hand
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
        pytest.param(written_by_hand("caller", {"kind": "operator"}), id="caller-operator"),
    ],
)
def test_check_prints_body_ok_for_a_block_without_a_table_and_for_a_complete_one(
    capsys: pytest.CaptureFixture[str], raw_body: str
) -> None:
    """Spec: BODY-146, BODY-147, BODY-164, BODY-165. Examples: E-BODY-27, E-BODY-30."""
    result = run_cli(["check", "-"], capsys, stdin=raw_body)

    assert (result.status, result.stdout, result.stderr) == (0, "body ok\n", "")


@pytest.mark.parametrize(
    ("raw_body", "refusal"),
    [
        pytest.param(
            hand_written({**RECORD, "cause": "not_asked"}),
            "said_twice.cause: said_twice.cause must be not_written, not_found, or not_followed",
            id="a-fourth-cause",
        ),
        pytest.param(
            hand_written({**RECORD, "words": {**WORDS, "hash": "abc"}}),
            "said_twice.words.hash: "
            "said_twice.words.hash must be sha256: followed by 64 lowercase hex digits",
            id="hash-without-its-form",
        ),
        pytest.param(
            hand_written(without(RECORD, "words")),
            "said_twice.words: said_twice.words must be a table",
            id="without-the-words-table",
        ),
        pytest.param(
            written_by_hand("caller", {"kind": "boss"}),
            "caller.kind: caller.kind must be operator, person, incident, ruling, or agent",
            id="a-sixth-kind",
        ),
    ],
)
def test_check_refuses_a_table_by_its_key_with_exit_2(
    capsys: pytest.CaptureFixture[str], raw_body: str, refusal: str
) -> None:
    """Spec: BODY-149, BODY-153, BODY-155, BODY-167. Examples: E-BODY-27, E-BODY-28, E-BODY-30."""
    result = run_cli(["check", "-"], capsys, stdin=raw_body)

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr == f"body malformed: {refusal}\n"
