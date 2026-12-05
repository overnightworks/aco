"""The arguments `aco reset` refuses before it reads anything."""

from pathlib import Path

import pytest
from cli_fixtures import count_context_reads, run_cli

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(["--bogus"], id="unknown-option"),
        pytest.param(["--no-export"], id="no-export-flag"),
        pytest.param(["extra"], id="positional"),
        pytest.param(["--json"], id="json"),
        pytest.param(["--conf", "--f"], id="abbreviated"),
    ],
)
def test_reset_refuses_undefined_arguments_before_any_read(
    clone: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
) -> None:
    """Spec: RESET-10, OUT-09 -- undefined arguments refuse before repository reads."""
    reads = count_context_reads(monkeypatch)
    capsys.readouterr()
    result = run_cli(["reset", *arguments], capsys)
    assert (result.status, result.stderr.splitlines()[-1:], reads.drain()) == (
        2,
        [f"aco: error: unrecognized arguments: {' '.join(arguments)}"],
        ({}, {}, {}),
    )
