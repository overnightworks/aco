"""`aco status` over live claims whose branches changed paths outside their scope: the
overlap those paths make, and the warning an unread branch leaves. The forge is never
reached."""

import json
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from cli_fixtures import (
    forbid_forge_resolution,
    push_repository_trunk,
    real_git,
    run_cli,
    stub_one_git_call,
    track_board_config,
)
from store_fixtures import claim_intent, publish_claims_from_a_second_clone

from aco import protocol

TRUNK = "refs/remotes/origin/main"
STORAGES = pytest.mark.parametrize(
    ("pin", "label"),
    [
        pytest.param("", r"issue #\d+", id="github"),
        pytest.param('storage = "state-ref"\n', r"issue aco-\d+", id="state-ref"),
    ],
)


def issue_claim(number: int, agent: str, scope: str) -> protocol.ClaimIntent:
    return claim_intent(
        identity=protocol.IssueIdentity(number),
        agent=agent,
        branch=f"{agent.lower()}/issue-{number}",
        scope=(scope,),
        claim_id=f"claim-{number}",
        operation_id=f"op-claim-{number}",
    )


Arrange = Callable[[str, str], str]


@pytest.fixture
def arrange(clone: Path, bare_remote: Path, monkeypatch: pytest.MonkeyPatch) -> Arrange:
    """Ada's claim #72 over `ada_scope` and Bob's #55 over `docs/b.md`, whose local branch
    commits `src/a.py`; returns Bob's tip."""
    forbid_forge_resolution(monkeypatch)

    def place(pin: str, ada_scope: str) -> str:
        if pin:
            track_board_config(clone, pin)
            push_repository_trunk(clone, "origin")
        publish_claims_from_a_second_clone(
            clone,
            bare_remote,
            (issue_claim(72, "Ada", ada_scope), issue_claim(55, "Bob", "docs/b.md")),
        )
        real_git(clone, "checkout", "-q", "-b", "bob/issue-55")
        (clone / "src").mkdir(exist_ok=True)
        (clone / "src" / "a.py").write_text("changed on the branch\n")
        real_git(clone, "add", ".")
        real_git(clone, "commit", "-q", "-m", "branch work")
        tip = real_git(clone, "rev-parse", "HEAD").stdout.strip()
        real_git(clone, "checkout", "-q", "-")
        return tip

    return place


@STORAGES
def test_a_touched_path_makes_two_disjoint_claims_name_each_other_in_every_form(
    arrange: Arrange, capsys: pytest.CaptureFixture[str], pin: str, label: str
) -> None:
    """Spec: STAT-06, STAT-08, STAT-24, CLAIM-78"""
    arrange(pin, "src/a.py")

    text = run_cli(["status"], capsys)
    one = run_cli(["status", "72"], capsys)
    structured = run_cli(["status", "--json"], capsys)

    assert text.status == one.status == structured.status == 0
    for listing in (text.stdout, one.stdout):
        lines = listing.splitlines()
        assert (
            sum(
                re.fullmatch(f"  overlaps {label} \\(claim-\\d+\\)", line) is not None
                for line in lines
            )
            == 2
        )
    claims = {claim["claim_id"]: claim for claim in json.loads(structured.stdout)["claims"]}
    assert [peer["claim_id"] for peer in claims["claim-72"]["overlaps"]] == ["claim-55"]
    assert [peer["claim_id"] for peer in claims["claim-55"]["overlaps"]] == ["claim-72"]
    assert claims["claim-55"]["scope"] == ["docs/b.md"]


def test_no_trunk_leaves_every_claim_on_its_scope_alone_without_a_warning(
    arrange: Arrange, clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLAIM-79"""
    arrange("", "src/a.py")
    real_git(clone, "update-ref", "refs/remotes/origin/renamed", TRUNK)
    real_git(clone, "update-ref", "-d", TRUNK)
    real_git(clone, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")

    result = run_cli(["status"], capsys)

    assert result.status == 0
    assert "overlaps" not in result.stdout
    assert "WARNING" not in result.stdout


@STORAGES
def test_an_unread_branch_warns_in_its_block_right_after_the_scope_lines(
    arrange: Arrange,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    pin: str,
    label: str,
) -> None:
    """Spec: STAT-34, CLAIM-80"""
    tip = arrange(pin, "docs/b.md")
    answered = stub_one_git_call(
        monkeypatch,
        ["diff", "--name-only", "-z", f"{TRUNK}...{tip}"],
        exit_status=128,
        stderr="fatal: broken \x1b[31m",
    )
    warning = re.compile(
        f"  WARNING: {label}'s branch is unread, so it overlaps on its scope alone: "
        r"fatal: broken \\x1b\[31m"
    )

    text = run_cli(["status"], capsys)
    one = run_cli(["status", "55"], capsys)
    structured = run_cli(["status", "--json"], capsys)

    assert text.status == one.status == structured.status == 0
    for listing in (text.stdout, one.stdout):
        lines = listing.splitlines()
        [position] = [at for at, line in enumerate(lines) if warning.fullmatch(line)]
        assert lines[position - 1] == "  docs/b.md"
        assert lines[position + 1].startswith("  overlaps ")
    assert answered
    assert "WARNING" not in structured.stdout


def test_status_path_reads_no_branch(
    arrange: Arrange, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: STAT-34"""
    tip = arrange("", "docs/b.md")
    answered = stub_one_git_call(
        monkeypatch,
        ["diff", "--name-only", "-z", f"{TRUNK}...{tip}"],
        exit_status=128,
        stderr="fatal: broken",
    )

    result = run_cli(["status", "--path", "docs/b.md"], capsys)

    assert result.status == 0
    assert "WARNING" not in result.stdout
    assert answered == []
