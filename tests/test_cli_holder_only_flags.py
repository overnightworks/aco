"""`land`, `release`, `rescope`, `handover` and `lane-record` take their acting identity from the
session only: the flags that named another identity or a claim are refused at the parser, before
any repository read (`docs/specs/release.spec.md`, `docs/specs/land.spec.md`,
`docs/specs/rescope.spec.md`, `docs/specs/handover.spec.md`, `docs/specs/lane-record.spec.md`)."""

from pathlib import Path

import pytest
from cli_fixtures import count_context_reads, run_cli

pytestmark = pytest.mark.integration


RELEASE = ["release", "--branch", "fix/example", "--abandoned", "stopped"]
LAND = ["land", "7"]
RESCOPE = ["rescope", "7", "--add", "AGENTS.md"]
HANDOVER = ["handover", "--branch", "fix/example", "--from", "Ada", "--reason", "stopped"]
LANE_RECORD_BEGIN = ["lane-record", "begin", "7", "--run", "first"]
LANE_RECORD_ADD = [
    "lane-record",
    "add",
    "7",
    "record.toml",
    "--run",
    "first",
    "--end-tip",
    "0" * 40,
    "--ran",
    "build",
]


@pytest.mark.parametrize(
    ("command", "removed_flag"),
    [
        pytest.param(RELEASE, "--agent", id="release-agent"),
        pytest.param(RELEASE, "--role", id="release-role"),
        pytest.param(RELEASE, "--coordinator-override", id="release-coordinator-override"),
        pytest.param(RELEASE, "--claim-id", id="release-claim-id"),
        pytest.param(LAND, "--agent", id="land-agent"),
        pytest.param(LAND, "--role", id="land-role"),
        pytest.param(LAND, "--coordinator-override", id="land-coordinator-override"),
        pytest.param(RESCOPE, "--agent", id="rescope-agent"),
        pytest.param(RESCOPE, "--claim-id", id="rescope-claim-id"),
        pytest.param(HANDOVER, "--agent", id="handover-agent"),
        pytest.param(LANE_RECORD_BEGIN, "--agent", id="lane-record-begin-agent"),
        pytest.param(LANE_RECORD_ADD, "--agent", id="lane-record-add-agent"),
    ],
)
def test_a_flag_that_named_another_identity_or_claim_is_refused_before_any_read(
    clone: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: list[str],
    removed_flag: str,
) -> None:
    """Spec: HANDOVER-16, LANREC-52, LANREC-55."""
    reads = count_context_reads(monkeypatch)
    capsys.readouterr()

    result = run_cli([*command, removed_flag], capsys)

    assert (result.status, result.stdout, result.stderr.splitlines()[-1:], reads.drain()) == (
        2,
        "",
        [f"aco: error: unrecognized arguments: {removed_flag}"],
        ({}, {}, {}),
    )
