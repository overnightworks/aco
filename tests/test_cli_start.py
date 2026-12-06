"""`aco start`'s command line (`docs/specs/start.spec.md`, START-32): which of its four forms
and options may be named together is the parser's refusal, before any repository is read."""

import pytest
from cli_fixtures import run_cli

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("arguments", "usage_error"),
    [
        pytest.param(
            [],
            "aco start: error: name exactly one of <item>, --branch, --pr, or <item> with --pr",
            id="no-form",
        ),
        pytest.param(
            ["5", "--branch", "fix/x", "--scope", "a"],
            "aco start: error: name exactly one of <item>, --branch, --pr, or <item> with --pr",
            id="item-and-branch",
        ),
        pytest.param(
            ["5", "--pr", "45", "--no-item", "deps"],
            "aco start: error: --no-item goes only with --pr",
            id="no-item-with-an-item-on-a-pull-request",
        ),
        pytest.param(
            ["5", "--branch", "fix/x", "--pr", "45", "--scope", "a"],
            "aco start: error: name exactly one of <item>, --branch, --pr, or <item> with --pr",
            id="item-branch-and-pull-request",
        ),
        pytest.param(
            ["5", "--pr", "45", "--slug", "x"],
            "aco start: error: --slug goes only with <item>",
            id="slug-with-an-item-on-a-pull-request",
        ),
        pytest.param(
            ["--branch", "fix/x", "--pr", "45", "--no-item", "deps", "--scope", "a"],
            "aco start: error: name exactly one of <item>, --branch, --pr, or <item> with --pr",
            id="branch-and-pull-request",
        ),
        pytest.param(
            ["--branch", "fix/x", "--scope", "a", "--slug", "x"],
            "aco start: error: --slug goes only with <item>",
            id="slug-with-a-branch",
        ),
        pytest.param(
            ["--pr", "45", "--no-item", "deps", "--slug", "x"],
            "aco start: error: --slug goes only with <item>",
            id="slug-with-a-pull-request",
        ),
        pytest.param(
            ["--branch", "fix/x", "--scope", "a", "--out-of-order", "why"],
            "aco start: error: --out-of-order goes only with <item> or <item> with --pr",
            id="out-of-order-with-a-branch",
        ),
        pytest.param(
            ["--pr", "45", "--no-item", "deps", "--out-of-order", "why"],
            "aco start: error: --out-of-order goes only with <item> or <item> with --pr",
            id="out-of-order-with-a-pull-request",
        ),
        pytest.param(
            ["--pr", "45", "--no-item", "deps", "--scope", "a"],
            "aco start: error: --scope goes only with <item> or --branch or <item> with --pr",
            id="scope-with-a-pull-request",
        ),
        pytest.param(
            ["5", "--no-item", "deps"],
            "aco start: error: --no-item goes only with --pr",
            id="no-item-with-an-item",
        ),
        pytest.param(
            ["--branch", "fix/x", "--scope", "a", "--no-item", "deps"],
            "aco start: error: --no-item goes only with --pr",
            id="no-item-with-a-branch",
        ),
        pytest.param(
            ["--pr", "45"],
            "aco start: error: --pr requires <item> or --no-item",
            id="pull-request-without-a-kind",
        ),
        pytest.param(
            ["--pr", "45", "--no-item", "chore"],
            "aco start: error: argument --no-item: invalid choice: 'chore' (choose from",
            id="unknown-kind",
        ),
        pytest.param(
            ["--pr", "0", "--no-item", "deps"],
            "aco start: error: argument --pr: 0 is not a positive number",
            id="pull-request-zero",
        ),
        pytest.param(
            ["--pr", "-1", "--no-item", "deps"],
            "aco start: error: argument --pr: -1 is not a positive number",
            id="pull-request-negative",
        ),
        pytest.param(
            ["--pr", "abc", "--no-item", "deps"],
            "aco start: error: argument --pr: invalid int value: 'abc'",
            id="pull-request-text",
        ),
        pytest.param(
            ["--pr", "45", "46", "--no-item", "deps"],
            "aco start: error: --no-item goes only with --pr",
            id="an-item-and-a-pull-request-with-a-kind",
        ),
    ],
)
def test_start_refuses_a_command_line_that_names_no_single_lane_at_the_parser(
    capsys: pytest.CaptureFixture[str], arguments: list[str], usage_error: str
) -> None:
    """Spec: START-32 -- argparse's usage block and sentence, exit 2, nothing read."""
    result = run_cli(["start", *arguments], capsys)

    assert (result.status, result.stdout) == (2, "")
    assert result.stderr.startswith("usage: aco ")
    assert result.stderr.splitlines()[-1].startswith(usage_error)
