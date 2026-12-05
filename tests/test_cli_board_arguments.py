"""What `aco board` refuses before it reads anything."""

import pytest

from aco import cli as issue_claim

pytestmark = pytest.mark.integration


def test_board_naming_no_output_mode_refuses_before_any_read(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """BOARD-44: `board` has no
    default mode, so a bare `aco board` must name `--json` instead of
    reading a forge, a pin, or a repository just to guess."""
    status = issue_claim.main(["board"])

    assert status == 2
    assert capsys.readouterr().err == "ERROR: aco board requires --json or --url\n"


def test_board_serve_flag_is_an_unknown_argument(capsys: pytest.CaptureFixture[str]) -> None:
    """`aco board --serve` is not declared, so argparse
    refuses it like any unknown flag (BOARD-44's neighbour)."""
    with pytest.raises(SystemExit) as refused:
        issue_claim.main(["board", "--serve"])

    assert refused.value.code == 2
    assert "aco: error: unrecognized arguments: --serve" in capsys.readouterr().err
