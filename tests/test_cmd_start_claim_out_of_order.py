"""`aco start` beside a higher-ranked item or an open blocker, on real temporary git worktrees and
the real state ref: the out-of-order refusal and its downgrade, the items that do not rank, and
the resume that skips the check. The forge is the only fake."""

from pathlib import Path

import pytest
from board_fixtures import (
    HELD_FOR_THE_OPERATOR,
    TRIGGER_WAIT,
    block_dependency,
    blocked_issue,
    board_issue,
    complete_contract,
    container_with_children,
)
from claim_worktrees import StandIn, Standpoint, make_stand_in, standing_claims, start
from github_fixtures import FakeForge, serve_forge
from option_cards import returned_option_entry

from aco import forge, forge_records, protocol

pytestmark = pytest.mark.integration


TRUNK_FILES = ("src/work.py",)
CLAIMED_SCOPE = ("src/work.py",)
TOP_SCOPE = ["src/top.py"]
HIGHER_PRIORITY = "ERROR: higher-priority actionable item #11"
OUT_OF_ORDER_REASON = "Urgent customer incident."


def needless_hint(issue: int) -> str:
    return (
        f"hint: --out-of-order was not needed for #{issue}: nothing free ranks above it "
        "and nothing blocks it; aco refuses a start that needs one"
    )


@pytest.fixture
def stand_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_clone: Path, bare_remote: Path
) -> StandIn:
    return make_stand_in(monkeypatch, tmp_path, github_clone, bare_remote, TRUNK_FILES)


def lane_branch(issue: int) -> str:
    return f"codex/issue-{issue}-out-of-order"


def claimable(number: int, title: str) -> forge_records.Issue:
    """An item whose body scope is the one `start` passes."""
    return board_issue(
        number, title, complete_contract(f"Claim #{number}.", scope=list(CLAIMED_SCOPE))
    )


def top_item(title: str = "Top work", *, open_dependents: int = 1) -> forge_records.Issue:
    return board_issue(
        11,
        title,
        complete_contract("Claim #11.", scope=TOP_SCOPE),
        open_dependents=open_dependents,
    )


def serve_board(
    monkeypatch: pytest.MonkeyPatch,
    issues: tuple[forge_records.Issue, ...],
    *,
    dependencies: dict[int, tuple[forge_records.IssueDependency, ...]] | None = None,
    pull_requests: tuple[forge_records.PullRequest, ...] = (),
) -> FakeForge:
    """The forge serving `issues` open, as the board lists them and as item references."""
    served = FakeForge(
        board_issues=issues,
        board_dependencies=dependencies or {},
        board_open_pull_requests=pull_requests,
    )
    for issue in issues:
        served.issue_references[issue.number] = forge.ItemReference(
            forge.ItemState.OPEN, issue.title, issue.body
        )
    serve_forge(monkeypatch, served)
    return served


def claimed_issues(standpoint: Standpoint) -> list[protocol.ClaimIdentity]:
    return [held.identity for held in standing_claims(standpoint)]


def issues_behind_a_top_item() -> tuple[forge_records.Issue, ...]:
    """#10 to claim, #11 ranked above it, #12 waiting for #11."""
    dependent, _ = blocked_issue(12, "Depends on top", block_dependency(11))
    return (claimable(10, "Lower work"), top_item(), dependent)


def dependency_of_the_dependent() -> dict[int, tuple[forge_records.IssueDependency, ...]]:
    return {12: (block_dependency(11),)}


def test_claim_refuses_out_of_order_without_a_reason_before_mutating(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-08."""
    standpoint = stand_in(at_main=True)
    serve_board(monkeypatch, issues_behind_a_top_item(), dependencies=dependency_of_the_dependent())

    status = start(monkeypatch, scope=CLAIMED_SCOPE, issue=10)

    assert status == 2
    err = capsys.readouterr().err
    assert HIGHER_PRIORITY in err
    assert "Top work" in err
    assert "--out-of-order REASON" in err
    assert claimed_issues(standpoint) == []


def test_claim_allows_out_of_order_with_a_reason_and_records_it(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-09."""
    standpoint = stand_in(at_main=True)
    serve_board(monkeypatch, issues_behind_a_top_item(), dependencies=dependency_of_the_dependent())

    status = start(
        monkeypatch, "--out-of-order", OUT_OF_ORDER_REASON, scope=CLAIMED_SCOPE, issue=10
    )

    assert status == 0
    output = capsys.readouterr().out
    assert "WARNING: higher-priority actionable item #11" in output
    assert claimed_issues(standpoint) == [protocol.IssueIdentity(10)]


def test_claim_refuses_when_the_higher_priority_item_needs_refining(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-08."""
    standpoint = stand_in(at_main=True)
    unruled = board_issue(
        11,
        "Needs rulings",
        complete_contract(
            "Claim #11.",
            scope=["src/needs-rulings.py"],
            expectation=[returned_option_entry("Name it.")],
        ),
        open_dependents=1,
    )
    waiting, waiting_dependencies = blocked_issue(
        12, "Waits for rulings", block_dependency(11), next_step="Claim #12."
    )
    serve_board(
        monkeypatch,
        (claimable(10, "Ready work"), unruled, waiting),
        dependencies=waiting_dependencies,
    )

    status = start(monkeypatch, scope=CLAIMED_SCOPE, issue=10)

    assert status == 2
    err = capsys.readouterr().err
    assert HIGHER_PRIORITY in err
    assert "Needs rulings" in err
    assert "--out-of-order REASON" in err
    assert claimed_issues(standpoint) == []


def test_claim_refuses_for_a_higher_priority_item_even_at_a_lower_score(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-08. `board`/`next` rank a labelled blocker ahead of an
    unlabelled item even when the blocker scores lower; the refusal must agree,
    or claiming the unlabelled item would silently skip past the very item
    `next` would have named."""
    standpoint = stand_in(at_main=True)
    blocker = board_issue(
        50,
        "Prerequisite the operator prioritized",
        complete_contract("Unblock #52.", scope=["src/prerequisite.py"]),
        open_dependents=1,
    )
    dependent, dependent_blockers = blocked_issue(
        52, "Depends on the prerequisite", block_dependency(50), next_step="Ship it."
    )
    in_flight_unlabelled = claimable(51, "In-flight, unlabelled")
    open_pull_request = forge_records.PullRequest(200, "Fixes #51", "", "branch")
    serve_board(
        monkeypatch,
        (blocker, dependent, in_flight_unlabelled),
        dependencies=dependent_blockers,
        pull_requests=(open_pull_request,),
    )

    status = start(monkeypatch, scope=CLAIMED_SCOPE, issue=51)

    assert status == 2
    err = capsys.readouterr().err
    assert "ERROR: higher-priority actionable item #50" in err
    assert claimed_issues(standpoint) == []


@pytest.mark.parametrize(
    ("flags", "status", "stream"),
    [
        pytest.param((), 2, "err", id="refusal"),
        pytest.param(("--out-of-order", OUT_OF_ORDER_REASON), 0, "out", id="warning"),
    ],
)
def test_claim_shows_the_higher_priority_title_with_its_display_controls_escaped(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    flags: tuple[str, ...],
    status: int,
    stream: str,
) -> None:
    """CLM-34: the refusal and its downgraded warning print the higher-ranked title with each
    display control escaped."""
    stand_in(at_main=True)
    serve_board(
        monkeypatch,
        (claimable(10, "Lower work"), top_item("Top\x1b[2Jwork")),
    )

    exit_status = start(monkeypatch, *flags, scope=CLAIMED_SCOPE, issue=10)

    printed = getattr(capsys.readouterr(), stream)
    assert exit_status == status
    assert "Top\\x1b[2Jwork" in printed
    assert "\x1b" not in printed


def test_claim_allows_an_open_dependency_with_out_of_order(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-10, CLM-09."""
    standpoint = stand_in(at_main=True)
    blocker = board_issue(9, "Blocker 9", complete_contract("Claim #9."))
    blocked = board_issue(
        10,
        "Work",
        complete_contract("Claim #10.", scope=list(CLAIMED_SCOPE)),
        labels=("security",),
        blocked_by_count=1,
    )
    serve_board(monkeypatch, (blocked, blocker), dependencies={10: (block_dependency(9),)})
    reason = "Blocker #9 is stuck on review; unblocking manually."

    status = start(monkeypatch, "--out-of-order", reason, scope=CLAIMED_SCOPE, issue=10)

    assert status == 0
    assert "WARNING: #10 is blocked by #9 (open)" in capsys.readouterr().out
    assert claimed_issues(standpoint) == [protocol.IssueIdentity(10)]


def alike_items_numbered_ten_and_eleven() -> tuple[forge_records.Issue, ...]:
    return (claimable(10, "Earlier number"), claimable(11, "Later number"))


def standalone_item_behind_an_open_container() -> tuple[
    tuple[forge_records.Issue, ...], dict[int, forge_records.ChildList]
]:
    """Container #5 with open children #6 and #7 and its child list, and the standalone #8."""
    container, children = container_with_children(
        5, closed=0, open_children=(6, 7), body=complete_contract("Cut the children.")
    )
    issues = (
        container,
        claimable(6, "First child"),
        claimable(7, "Second child"),
        claimable(8, "Standalone"),
    )
    return issues, {5: children}


@pytest.mark.parametrize(
    "reason",
    [
        pytest.param(None, id="without-a-reason"),
        pytest.param(OUT_OF_ORDER_REASON, id="with-a-reason"),
    ],
)
@pytest.mark.parametrize(
    ("issues", "children", "claimed"),
    [
        pytest.param(alike_items_numbered_ten_and_eleven(), {}, 11, id="ahead-only-by-number"),
        pytest.param(
            *standalone_item_behind_an_open_container(),
            8,
            id="ahead-only-by-container",
        ),
    ],
)
def test_claim_neither_refuses_nor_warns_for_an_item_ahead_only_by_container_or_number(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    issues: tuple[forge_records.Issue, ...],
    children: dict[int, forge_records.ChildList],
    claimed: int,
    reason: str | None,
) -> None:
    """Spec: CLM-39, CLM-40."""
    standpoint = stand_in(at_main=True)
    serve_board(monkeypatch, issues).children.update(children)
    flags = () if reason is None else ("--out-of-order", reason)

    status = start(monkeypatch, *flags, scope=CLAIMED_SCOPE, issue=claimed)

    captured = capsys.readouterr()
    assert status == 0
    assert "higher-priority" not in captured.out + captured.err
    assert "WARNING" not in captured.out + captured.err
    assert claimed_issues(standpoint) == [protocol.IssueIdentity(claimed)]


@pytest.mark.parametrize(
    ("reason", "hinted"),
    [
        pytest.param(None, False, id="without-a-reason-prints-no-hint"),
        pytest.param(OUT_OF_ORDER_REASON, True, id="with-a-reason-prints-the-hint"),
    ],
)
@pytest.mark.parametrize(
    ("issues", "children", "claimed"),
    [
        pytest.param(alike_items_numbered_ten_and_eleven(), {}, 11, id="ahead-only-by-number"),
        pytest.param(
            *standalone_item_behind_an_open_container(),
            8,
            id="ahead-only-by-container",
        ),
    ],
)
def test_claim_hints_that_the_reason_was_needless_only_when_a_reason_was_given(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    issues: tuple[forge_records.Issue, ...],
    children: dict[int, forge_records.ChildList],
    claimed: int,
    reason: str | None,
    hinted: bool,
) -> None:
    """Spec: CLM-41."""
    stand_in(at_main=True)
    serve_board(monkeypatch, issues).children.update(children)
    flags = () if reason is None else ("--out-of-order", reason)

    start(monkeypatch, *flags, scope=CLAIMED_SCOPE, issue=claimed)

    assert (needless_hint(claimed) in capsys.readouterr().out.splitlines()) is hinted


@pytest.mark.parametrize(
    ("issues", "score"),
    [
        pytest.param(
            (
                board_issue(
                    10,
                    "Two-line next",
                    complete_contract("First.\nSecond.", scope=list(CLAIMED_SCOPE)),
                ),
                board_issue(
                    11,
                    "Top work",
                    complete_contract("Only one.", scope=TOP_SCOPE),
                ),
            ),
            -10,
            id="score",
        ),
        pytest.param(
            (
                board_issue(
                    10,
                    "Labelled ci",
                    complete_contract("Claim #10.", scope=list(CLAIMED_SCOPE)),
                    labels=("ci",),
                ),
                board_issue(
                    11,
                    "Top work",
                    complete_contract("Claim #11.", scope=TOP_SCOPE),
                    labels=("security",),
                ),
            ),
            -10,
            id="critical-label",
        ),
    ],
)
def test_claim_refuses_for_an_item_ahead_by_score_or_critical_label(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    issues: tuple[forge_records.Issue, ...],
    score: int,
) -> None:
    """Spec: CLM-08, CLM-39."""
    standpoint = stand_in(at_main=True)
    serve_board(monkeypatch, issues)

    status = start(monkeypatch, scope=CLAIMED_SCOPE, issue=10)

    assert status == 2
    assert f"{HIGHER_PRIORITY} (score {score})" in capsys.readouterr().err
    assert claimed_issues(standpoint) == []


def test_claim_does_not_require_out_of_order_for_the_top_ranked_item(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-08."""
    standpoint = stand_in(at_main=True)
    serve_board(monkeypatch, (claimable(10, "Top work"), top_item("Lower work", open_dependents=0)))

    status = start(monkeypatch, scope=CLAIMED_SCOPE, issue=10)

    assert status == 0
    assert "WARNING: higher-priority actionable item" not in capsys.readouterr().out
    assert claimed_issues(standpoint) == [protocol.IssueIdentity(10)]


def test_claim_hints_that_out_of_order_was_not_needed_for_the_top_ranked_item(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-41."""
    stand_in(at_main=True)
    serve_board(monkeypatch, (claimable(10, "Top work"), top_item("Lower work", open_dependents=0)))

    status = start(
        monkeypatch, "--out-of-order", OUT_OF_ORDER_REASON, scope=CLAIMED_SCOPE, issue=10
    )

    assert status == 0
    assert needless_hint(10) in capsys.readouterr().out.splitlines()


@pytest.mark.parametrize(
    ("issues", "dependencies", "claimed"),
    [
        pytest.param(
            issues_behind_a_top_item(),
            dependency_of_the_dependent(),
            10,
            id="downgraded-higher-priority",
        ),
        pytest.param(
            (
                board_issue(
                    10,
                    "Work",
                    complete_contract("Claim #10.", scope=list(CLAIMED_SCOPE)),
                    blocked_by_count=1,
                ),
                board_issue(9, "Blocker 9", complete_contract("Claim #9.")),
            ),
            {10: (block_dependency(9),)},
            10,
            id="downgraded-blocked",
        ),
    ],
)
def test_claim_does_not_hint_when_out_of_order_downgraded_a_check(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    issues: tuple[forge_records.Issue, ...],
    dependencies: dict[int, tuple[forge_records.IssueDependency, ...]],
    claimed: int,
) -> None:
    """Spec: CLM-41, CLM-09."""
    stand_in(at_main=True)
    serve_board(monkeypatch, issues, dependencies=dependencies)

    status = start(
        monkeypatch, "--out-of-order", OUT_OF_ORDER_REASON, scope=CLAIMED_SCOPE, issue=claimed
    )

    captured = capsys.readouterr()
    assert status == 0
    assert "WARNING" in captured.out
    assert "hint:" not in captured.out + captured.err


def test_claim_does_not_require_out_of_order_past_a_higher_ranked_labelled_idea(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-08."""
    standpoint = stand_in(at_main=True)
    idea = board_issue(
        11,
        "Higher-ranked idea",
        complete_contract("Build it.", scope=["src/idea.py"]),
        labels=("idea", "security"),
    )
    serve_board(monkeypatch, (claimable(10, "Regular work"), idea))

    status = start(monkeypatch, scope=CLAIMED_SCOPE, issue=10)

    assert status == 0
    assert "higher-priority actionable item" not in capsys.readouterr().err
    assert claimed_issues(standpoint) == [protocol.IssueIdentity(10)]


@pytest.mark.parametrize(
    "higher",
    [
        pytest.param(
            board_issue(
                11,
                "Highest scored",
                complete_contract("Claim #11.", scope=TOP_SCOPE, wait=TRIGGER_WAIT),
                labels=("security",),
            ),
            id="frozen",
        ),
        pytest.param(
            board_issue(
                11,
                "Highest scored",
                complete_contract(
                    "wait for session with the operator", scope=TOP_SCOPE, **HELD_FOR_THE_OPERATOR
                ),
                labels=("security",),
            ),
            id="waiting_on_the_operator",
        ),
        pytest.param(
            board_issue(
                11, "Highest scored", complete_contract("Claim #11."), labels=("security",)
            ),
            id="naming_no_scope",
        ),
    ],
)
def test_claim_does_not_warn_about_a_higher_scored_item_no_agent_can_pull(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    higher: forge_records.Issue,
) -> None:
    """Spec: CLM-08, CLM-23, CLM-35."""
    standpoint = stand_in(at_main=True)
    serve_board(monkeypatch, (higher, claimable(10, "Lower work")))

    status = start(monkeypatch, scope=CLAIMED_SCOPE, issue=10)

    assert status == 0
    assert "WARNING" not in capsys.readouterr().out
    assert claimed_issues(standpoint) == [protocol.IssueIdentity(10)]


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param((), id="without-out-of-order"),
        pytest.param(("--out-of-order", OUT_OF_ORDER_REASON), id="with-out-of-order"),
    ],
)
def test_a_container_is_refused_whether_or_not_it_is_out_of_order(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    flags: tuple[str, ...],
) -> None:
    """Spec: CLM-11."""
    standpoint = stand_in(at_main=True)
    container, children = container_with_children(
        5, closed=0, open_children=(6,), body=complete_contract("Cut the child.")
    )
    serve_board(monkeypatch, (container, claimable(6, "Only child"))).children[5] = children

    status = start(monkeypatch, *flags, scope=CLAIMED_SCOPE, issue=5)

    captured = capsys.readouterr()
    assert (status, captured.out) == (2, "")
    assert "ERROR: #5 is a container; claim a child" in captured.err
    assert claimed_issues(standpoint) == []


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param((), id="without-out-of-order"),
        pytest.param(("--out-of-order", OUT_OF_ORDER_REASON), id="with-out-of-order"),
    ],
)
@pytest.mark.parametrize(
    ("issues", "dependencies"),
    [
        pytest.param(issues_behind_a_top_item(), dependency_of_the_dependent(), id="now-outranked"),
        pytest.param(
            (
                board_issue(
                    10,
                    "Lower work",
                    complete_contract("Claim #10.", scope=list(CLAIMED_SCOPE)),
                    blocked_by_count=1,
                ),
                board_issue(9, "Blocker 9", complete_contract("Claim #9.")),
            ),
            {10: (block_dependency(9),)},
            id="now-blocked",
        ),
    ],
)
def test_a_resumed_claim_on_an_item_now_outranked_or_blocked_reprints_and_hints_nothing(
    monkeypatch: pytest.MonkeyPatch,
    stand_in: StandIn,
    capsys: pytest.CaptureFixture[str],
    issues: tuple[forge_records.Issue, ...],
    dependencies: dict[int, tuple[forge_records.IssueDependency, ...]],
    flags: tuple[str, ...],
) -> None:
    """Spec: CLM-42, START-06."""
    standpoint = stand_in(at_main=True)
    served = serve_board(monkeypatch, (claimable(10, "Lower work"),))
    assert start(monkeypatch, scope=CLAIMED_SCOPE, issue=10) == 0
    first = capsys.readouterr().out
    served.board_issues = issues
    served.board_dependencies = dependencies

    status = start(monkeypatch, *flags, scope=CLAIMED_SCOPE, issue=10)

    captured = capsys.readouterr()
    assert (status, captured.out, captured.err) == (0, first, "")
    assert claimed_issues(standpoint) == [protocol.IssueIdentity(10)]


def test_a_downgraded_check_prints_after_the_branch_line_and_ahead_of_claimed(
    monkeypatch: pytest.MonkeyPatch, stand_in: StandIn, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: CLM-16, CLM-09."""
    stand_in(at_main=True)
    serve_board(monkeypatch, issues_behind_a_top_item(), dependencies=dependency_of_the_dependent())

    status = start(
        monkeypatch, "--out-of-order", OUT_OF_ORDER_REASON, scope=CLAIMED_SCOPE, issue=10
    )

    lines = capsys.readouterr().out.splitlines()
    assert status == 0
    assert [line.split(" ")[0] for line in lines[:4]] == [
        "worktree:",
        "branch:",
        "WARNING:",
        "CLAIMED",
    ]
