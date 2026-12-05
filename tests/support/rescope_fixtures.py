"""What `aco rescope --add` prints for a path, read back from the CLI."""

import json
from pathlib import Path

import pytest

from aco import cli as issue_claim


def rescope_refusal(capsys: pytest.CaptureFixture[str], path: Path) -> tuple[int, str]:
    status = issue_claim.main(["rescope", "72", "--add", str(path)])
    return status, capsys.readouterr().err.removeprefix("ERROR: ").removesuffix("\n")


def rescope_json_refusal(
    capsys: pytest.CaptureFixture[str], path: Path
) -> tuple[int, str, str, str]:
    """`rescope --add <path> --json`: its status, its `reason`, its `message`
    and what stderr printed beside the envelope."""
    status = issue_claim.main(["rescope", "72", "--add", str(path), "--json"])
    captured = capsys.readouterr()
    refusal = json.loads(captured.out)
    assert refusal["ok"] is False
    return status, refusal["reason"], refusal["message"], captured.err
