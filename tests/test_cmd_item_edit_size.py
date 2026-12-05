"""`aco item edit --size` refuses what argparse refuses (`docs/specs/item.spec.md` ITEM-22)."""

import pytest
from cli_fixtures import run_cli

pytestmark = pytest.mark.integration


def test_an_invalid_size_is_refused_by_argparse_with_exit_two_before_any_write(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: ITEM-22 -- `item edit --size XL` names the invalid choice and exits `2`; no board
    is configured, so a write could not have happened."""
    result = run_cli(["item", "edit", "42", "--size", "XL"], capsys)

    assert (result.status, result.stdout, "invalid choice" in result.stderr) == (2, "", True)
