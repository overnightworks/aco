"""`aco board --json` read through the command line."""

import json

import pytest
from cli_fixtures import run_cli


def board_json(capsys: pytest.CaptureFixture[str]) -> dict[str, list[dict[str, object]]]:
    """The groups `aco board --json` prints, each a list of item objects."""
    return json.loads(run_cli(["board", "--json"], capsys).stdout)
