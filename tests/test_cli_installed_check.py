"""`cli.run_unless_changed`: the entry that answers only when the installed aco did not
change while this call loaded it (`docs/specs/mcp.spec.md`, MCP-83, MCP-88)."""

import sys

import pytest

from aco import cli

pytestmark = pytest.mark.integration


_REFUSED_USAGE_STATUS = 2


@pytest.mark.parametrize(
    "changed",
    ["/site-packages/aco/cli.py", "RECORD"],
    ids=["a changed file", "a changed record"],
)
def test_a_changed_install_is_named_on_stderr_and_main_does_not_run(
    changed: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["aco", "status", "--json", "--nope"])

    status = cli.run_unless_changed(changed)

    streams = capsys.readouterr()
    assert (status, streams.out, streams.err) == (
        1,
        "",
        f"the installed aco changed while this call loaded it: {changed}\n",
    )


def test_an_unchanged_install_answers_with_the_status_main_returns(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["aco", "status", "--json", "--nope"])

    status = cli.run_unless_changed(None)

    assert status == _REFUSED_USAGE_STATUS
    assert "unrecognized arguments: --nope" in capsys.readouterr().out
