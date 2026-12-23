"""`aco next --digest` through the CLI on real git under `github`: each live claim with its
worktree, pull request and stored runs, the worktrees no claim names, the untyped items and a
red trunk, then what plain `aco next` prints (`docs/specs/next.spec.md`, NEXT-89..NEXT-110). The
forge is the only fake."""

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

import pytest
from board_fixtures import board_issue, complete_contract, typed_body, typed_container
from claim_worktrees import ISSUE, LANE_BRANCH, Standing, held_by_ada, make_stand_in
from cli_fixtures import CliRun, freeze_cli_now, real_git, set_agent_identity_env
from git_on_path import git_on_path
from github_fixtures import FakeForge, serve_forge
from lane_record_fixtures import lane_record_object, write_lane_record_file
from lane_record_runs_world import (
    HELD_SCOPE,
    SECOND_RUN,
    TRUNK_FILES,
    World,
    add_arguments,
    begin_arguments,
    github_runs_world,
)

from aco import agent_identity, board_config, forge, forge_records, protocol, store
from aco.routing_stage import RoutingStage

pytestmark = pytest.mark.integration


FIRST_RUN = "run-1"
MERGED_AT = "2026-08-20T00:00:00Z"
TRUNK_CHECK = "quality / verdict"
FREE_ITEM = 10
FREE_ITEM_SCOPE = ["README.md"]
OPEN_PULL_REQUEST = 57
BUILD_AND_REVIEW = (RoutingStage.BUILD, RoutingStage.REVIEW)


def verdict(stage: str, outcome: str, sha: str) -> dict[str, str]:
    return {"stage": stage, "verdict": outcome, "sha": sha}


def sha7(sha: str) -> str:
    return sha[:7]


class DigestWorld:
    """The claimed item `ISSUE` under `github`, its forge and the runs a scenario stores."""

    def __init__(self, world: World, served: FakeForge) -> None:
        self.world = world
        self.served = served

    @property
    def head(self) -> str:
        return real_git(self.world.directory, "rev-parse", "HEAD").stdout.strip()

    @property
    def trunk_tip(self) -> str:
        return real_git(self.world.directory, "rev-parse", "origin/main").stdout.strip()

    def next(self, capsys: pytest.CaptureFixture[str], *flags: str) -> CliRun:
        return self.world.run(capsys, "next", *flags)

    def digest(self, capsys: pytest.CaptureFixture[str], *flags: str) -> CliRun:
        return self.next(capsys, "--digest", *flags)

    def store_run(
        self,
        capsys: pytest.CaptureFixture[str],
        run: str,
        *,
        verdicts: list[dict[str, str]] | None = None,
        also_ran: tuple[RoutingStage, ...] = (),
        added: bool = True,
    ) -> None:
        began = self.world.run(capsys, *begin_arguments(self.world, run))
        assert began.status == 0, began.stderr
        if not added:
            return
        changes: dict[str, object] = {} if verdicts is None else {"verdicts": verdicts}
        if RoutingStage.GATE in also_ran:
            changes["stages"] = {
                **cast(dict[str, str], lane_record_object()["stages"]),
                "gate": "opus-5.5/high",
            }
        file = write_lane_record_file(self.world.scratch, lane_record_object(**changes))
        stages = (*BUILD_AND_REVIEW, *also_ran)
        stored = self.world.run(
            capsys, *add_arguments(self.world, run, file=file, end_tip=self.head, stages=stages)
        )
        assert stored.status == 0, stored.stderr

    def add_worktree(self, name: str, *flags: str) -> Path:
        path = self.world.directory.parent / name
        real_git(self.world.directory, "worktree", "add", "-q", *flags, str(path))
        return path


@pytest.fixture
def make_digest_world(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github_world: Path, bare_remote: Path
) -> Callable[..., DigestWorld]:
    """Builds the world of a scenario: Ada's session, item `ISSUE` and a free item on the board,
    the claims `standing` names (Ada's claim on `ISSUE` by default)."""
    freeze_cli_now(monkeypatch)
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Ada"})

    def build(standing: tuple[Standing, ...] | None = None) -> DigestWorld:
        stand_in = make_stand_in(monkeypatch, tmp_path, github_world, bare_remote, TRUNK_FILES)
        scratch = tmp_path / "scratch"
        scratch.mkdir()
        world = github_runs_world(stand_in, bare_remote, scratch, standing)
        served = serve_forge(
            monkeypatch,
            FakeForge(
                board_issues=(
                    board_issue(
                        FREE_ITEM,
                        "Work",
                        complete_contract(
                            "Ship.", scope=FREE_ITEM_SCOPE, caller={"kind": "incident"}
                        ),
                    ),
                )
            ),
        )
        return DigestWorld(world, served)

    return build


@pytest.fixture
def digest_world(make_digest_world: Callable[..., DigestWorld]) -> DigestWorld:
    return make_digest_world()


def listed_worktrees(calls: list[list[str]]) -> list[list[str]]:
    return [call for call in calls if call[-3:] == ["worktree", "list", "--porcelain"]]


def blocks_of(stdout: str) -> str:
    """What `--digest` prints before its blank line."""
    return stdout.split("\n\n", 1)[0]


def digest_lines(stdout: str) -> list[str]:
    return blocks_of(stdout).splitlines()


def plain_part(stdout: str) -> str:
    return stdout.split("\n\n", 1)[1]


def claim_line(branch: str = LANE_BRANCH, *, this_session: bool = True) -> str:
    session = ", this session" if this_session else ""
    return f"claim issue #{ISSUE}: Ada (builder){session}, branch {branch}"


def test_the_digest_lists_claims_worktrees_and_a_red_trunk_before_plain_next(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-89, NEXT-108, NEXT-90, NEXT-91, NEXT-92, NEXT-93, NEXT-94, NEXT-95, NEXT-96,
    NEXT-97 -- E-NEXT-28."""
    served = digest_world.served
    served.board_open_pull_requests = (
        forge_records.PullRequest(OPEN_PULL_REQUEST, "Work", "", LANE_BRANCH),
    )
    head = digest_world.head
    digest_world.store_run(
        capsys, FIRST_RUN, verdicts=[verdict("review", "approve", head)], added=True
    )
    unclaimed = digest_world.add_worktree("old", "-b", "claude/issue-7-old")
    add_items_naming_and_leaving_out_a_caller_kind(digest_world)
    served.commit_checks_by_sha[digest_world.trunk_tip] = (
        forge.CheckRun(TRUNK_CHECK, "success"),
        forge.CheckRun(TRUNK_CHECK, "failure"),
    )
    plain = digest_world.next(capsys)

    printed = digest_world.digest(capsys)

    assert printed.status == plain.status == 0
    assert printed.stdout == (
        f"{claim_line()}\n"
        f"  worktree {digest_world.world.directory} at {sha7(head)}\n"
        f"  pull request #{OPEN_PULL_REQUEST}\n"
        f"  runs: 1 stored, complete, newest ended at {sha7(head)} after build review, "
        f"risk normal\n"
        f"  verdicts: review approve at {sha7(head)}\n"
        f"unclaimed worktree {unclaimed} on claude/issue-7-old\n"
        "untyped: 4 open work item(s) name no caller kind: #20, #30, #60, #61\n"
        f"trunk: red at {sha7(digest_world.trunk_tip)}: {TRUNK_CHECK} (failure)\n"
        f"\n{plain.stdout}"
    )


def test_two_live_claims_print_in_claim_id_order(
    make_digest_world: Callable[..., DigestWorld], capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-90."""
    world = make_digest_world(
        (
            Standing(HELD_SCOPE, branch="fix/first", agent="Bea"),
            *held_by_ada(("src/other.py",)),
        )
    )

    lines = digest_lines(world.digest(capsys).stdout)

    assert [line for line in lines if line.startswith("claim ")] == [
        "claim lane fix/first: Bea (builder)",
        claim_line(),
    ]


@pytest.mark.parametrize(
    "session",
    [
        pytest.param({agent_identity.ACO_AGENT_ENV: "Bea"}, id="another-agent"),
        pytest.param({}, id="no-identity"),
        pytest.param({agent_identity.ACO_AGENT_ENV: "A" * 500}, id="unusable-identity"),
    ],
)
def test_no_block_names_this_session_when_the_environment_names_another_or_no_usable_agent(
    digest_world: DigestWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    session: dict[str, str],
) -> None:
    """Spec: NEXT-91."""
    monkeypatch.delenv(agent_identity.ACO_AGENT_ENV)
    set_agent_identity_env(monkeypatch, session)

    printed = digest_world.digest(capsys)

    assert printed.status == 0, printed.stderr
    assert digest_lines(printed.stdout)[0] == claim_line(this_session=False)
    assert plain_part(printed.stdout).startswith(f"#{FREE_ITEM} score")


def test_a_claim_without_worktree_pull_request_or_runs_says_so(
    make_digest_world: Callable[..., DigestWorld], capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-92, NEXT-93, NEXT-94."""
    world = make_digest_world((Standing(HELD_SCOPE, issue=ISSUE, branch="claude/issue-72-gone"),))

    lines = digest_lines(world.digest(capsys).stdout)

    assert lines[:4] == [
        claim_line("claude/issue-72-gone"),
        "  worktree: none",
        "  pull request: none",
        "  runs: none stored",
    ]


def test_a_run_begun_and_not_added_reads_incomplete_with_no_record(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-94."""
    digest_world.store_run(capsys, FIRST_RUN, added=False)

    lines = digest_lines(digest_world.digest(capsys).stdout)

    assert "  runs: 1 stored, incomplete, newest has no record" in lines


def test_each_stage_names_its_last_verdict_review_then_gate_then_test(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-95."""
    first = digest_world.head
    digest_world.store_run(
        capsys,
        FIRST_RUN,
        verdicts=[verdict("review", "revise", first), verdict("test", "approve", first)],
        also_ran=(RoutingStage.TEST,),
    )
    second = digest_world.head
    digest_world.store_run(
        capsys,
        SECOND_RUN,
        verdicts=[
            verdict("test", "revise", second),
            verdict("gate", "approve", second),
            verdict("review", "approve", second),
        ],
        also_ran=(RoutingStage.TEST, RoutingStage.GATE),
    )

    lines = digest_lines(digest_world.digest(capsys).stdout)

    named = (
        f"review approve at {sha7(second)}, gate approve at {sha7(second)}, "
        f"test revise at {sha7(second)}"
    )
    assert f"  verdicts: {named}" in lines


@pytest.mark.parametrize("flags", [(), ("--json",)], ids=["text", "json"])
def test_a_detached_worktree_is_unclaimed(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str], flags: tuple[str, ...]
) -> None:
    """Spec: NEXT-96, NEXT-106."""
    detached = digest_world.add_worktree("detached", "--detach")

    printed = digest_world.digest(capsys, *flags)

    if flags:
        assert json.loads(printed.stdout)["unclaimed_worktrees"] == [
            {"path": str(detached), "head": digest_world.head, "branch": None}
        ]
    else:
        assert f"unclaimed worktree {detached} detached" in digest_lines(printed.stdout)


@pytest.mark.parametrize(
    "conclusion",
    [None, "skipped", "neutral", "success"],
    ids=["running", "skipped", "neutral", "ok"],
)
def test_a_check_that_is_not_a_failure_prints_no_trunk_line(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str], conclusion: str | None
) -> None:
    """Spec: NEXT-97."""
    digest_world.served.commit_checks_by_sha[digest_world.trunk_tip] = (
        forge.CheckRun(TRUNK_CHECK, conclusion),
    )

    printed = digest_world.digest(capsys)

    assert not [line for line in digest_lines(printed.stdout) if line.startswith("trunk:")]


@pytest.mark.parametrize("flags", [(), ("--json",)], ids=["text", "json"])
def test_an_unreadable_trunk_names_the_error(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str], flags: tuple[str, ...]
) -> None:
    """Spec: NEXT-98, NEXT-106."""
    tip = digest_world.trunk_tip
    digest_world.served.commit_checks_by_sha[tip] = forge.ForgeError("gh is down")

    printed = digest_world.digest(capsys, *flags)

    assert printed.status == 0, printed.stderr
    if flags:
        assert json.loads(printed.stdout)["trunk"] == {
            "sha": tip,
            "state": "unreadable",
            "check": None,
            "conclusion": None,
            "error": "gh is down",
        }
    else:
        assert f"trunk: unreadable at {sha7(tip)}: gh is down" in digest_lines(printed.stdout)


@pytest.mark.parametrize("flags", [(), ("--json",)], ids=["text", "json"])
@pytest.mark.parametrize(
    ("standing", "label", "claim_line_text"),
    [
        (None, f"#{ISSUE}", None),
        (
            (Standing(HELD_SCOPE, branch="fix/first", agent="Ada"),),
            "lane fix/first",
            "claim lane fix/first: Ada (builder), this session",
        ),
    ],
    ids=["issue claim", "lane claim"],
)
def test_stored_runs_that_cannot_be_used_print_their_sentence_and_change_nothing_else(
    make_digest_world: Callable[..., DigestWorld],
    capsys: pytest.CaptureFixture[str],
    flags: tuple[str, ...],
    standing: tuple[Standing, ...] | None,
    label: str,
    claim_line_text: str | None,
) -> None:
    """Spec: NEXT-99, NEXT-105."""
    digest_world = make_digest_world(standing)
    claim = digest_world.world.claim()
    digest_world.world.commit_state(
        protocol.RunsWriteIntent(
            claim_id=claim.claim_id,
            agent="Ada",
            expected=None,
            new_oid=store.hash_blob(digest_world.world.directory, b"not json"),
            operation_id="op-malformed",
            holder_refusal="{}".format,
            stale_refusal="never reached",
        )
    )
    sentence = f"the stored runs of {label} cannot be used: not valid JSON"

    printed = digest_world.digest(capsys, *flags)

    assert printed.status == 0, printed.stderr
    if flags:
        [entry] = json.loads(printed.stdout)["claims"]
        assert (entry["stored"], entry["stored_unavailable"]) == (None, sentence)
    else:
        lines = digest_lines(printed.stdout)
        assert f"  runs: unavailable ({sentence})" in lines
        assert lines[0] == (claim_line() if claim_line_text is None else claim_line_text)
        assert plain_part(printed.stdout).startswith(f"#{FREE_ITEM} score")


@pytest.mark.parametrize(
    ("untyped_numbers", "digest_prefix"),
    [
        pytest.param((), "", id="nothing-to-digest"),
        pytest.param(
            (30,),
            "untyped: 1 open work item(s) name no caller kind: #30\n\n",
            id="untyped-only-digest",
        ),
    ],
)
def test_a_digest_without_claims_or_worktrees_is_plain_next_behind_its_untyped_line(
    make_digest_world: Callable[..., DigestWorld],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    github_clone: Path,
    untyped_numbers: tuple[int, ...],
    digest_prefix: str,
) -> None:
    """Spec: NEXT-100, NEXT-108 -- no claim, no linked worktree, a trunk that is not red."""
    world = make_digest_world(())
    world.served.board_issues += tuple(
        board_issue(number, "Untyped", typed_body("Ship.", None)) for number in untyped_numbers
    )
    monkeypatch.chdir(github_clone)
    real_git(github_clone, "worktree", "remove", "--force", str(world.world.directory))
    plain = world.next(capsys)

    printed = world.digest(capsys)

    assert printed.stdout == f"{digest_prefix}{plain.stdout}"
    assert printed.status == plain.status == 0


def test_a_landed_but_open_item_is_named_after_the_claim_block(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LAND-53, NEXT-89, CLAIM-52 (RECOVERY lists an open landed item)."""
    landed = 90
    digest_world.served.board_issues += (
        board_issue(landed, "Landed but open", complete_contract("Close it.")),
    )
    digest_world.served.board_merged_pull_requests = (
        forge_records.PullRequest(
            140, "Lands it", f"Work-Item: #{landed}\n\nCloses #{landed}", "branch", MERGED_AT
        ),
    )

    stdout = digest_world.digest(capsys).stdout

    assert plain_part(stdout).startswith(f"RECOVERY\n#{landed}: ")
    assert stdout.startswith("claim ")


@pytest.mark.parametrize("flags", [(), ("--json",)], ids=["text", "json"])
def test_a_failing_worktree_list_refuses_the_digest_before_anything_prints(
    digest_world: DigestWorld,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    flags: tuple[str, ...],
) -> None:
    """Spec: NEXT-101, NEXT-24."""
    reads = git_on_path(
        monkeypatch, tmp_path, failing=["worktree", "list", "--porcelain"], stderr="fatal: no list"
    )
    assert digest_world.next(capsys).status == 0
    assert not listed_worktrees(reads())

    refused = digest_world.digest(capsys, *flags)

    assert refused.status == 2
    if flags:
        assert json.loads(refused.stdout)["reason"] == "unavailable"
    else:
        assert refused.stdout == ""
    assert "fatal: no list" in refused.stderr + refused.stdout
    assert listed_worktrees(reads())


@dataclass(frozen=True)
class JsonScenario:
    """Plain and digest `--json` of a world with a claim, runs, a pull request, an unclaimed
    worktree and a red trunk."""

    world: DigestWorld
    plain: dict[str, Any]
    digest: dict[str, Any]
    head: str
    unclaimed: Path
    trunk_tip: str


@pytest.fixture
def json_scenario(digest_world: DigestWorld, capsys: pytest.CaptureFixture[str]) -> JsonScenario:
    served = digest_world.served
    served.board_open_pull_requests = (
        forge_records.PullRequest(OPEN_PULL_REQUEST, "Work", "", LANE_BRANCH),
    )
    head = digest_world.head
    digest_world.store_run(capsys, FIRST_RUN, verdicts=[verdict("review", "approve", head)])
    unclaimed = digest_world.add_worktree("old", "-b", "claude/issue-7-old")
    tip = digest_world.trunk_tip
    served.commit_checks_by_sha[tip] = (forge.CheckRun(TRUNK_CHECK, "failure"),)
    return JsonScenario(
        digest_world,
        json.loads(digest_world.next(capsys, "--json").stdout),
        json.loads(digest_world.digest(capsys, "--json").stdout),
        head,
        unclaimed,
        tip,
    )


def test_the_digest_keys_follow_audits_and_plain_json_has_none(
    json_scenario: JsonScenario,
) -> None:
    """Spec: NEXT-102."""
    keys = list(json_scenario.digest)

    assert {"claims", "unclaimed_worktrees", "trunk", "untyped"}.isdisjoint(json_scenario.plain)
    assert keys[keys.index("audits") + 1 :][:4] == [
        "claims",
        "unclaimed_worktrees",
        "trunk",
        "untyped",
    ]


def test_a_claim_entry_holds_its_identity_then_the_digest_fields(
    json_scenario: JsonScenario,
) -> None:
    """Spec: NEXT-103, NEXT-104 -- E-NEXT-29."""
    [claim] = json_scenario.digest["claims"]

    assert list(claim) == [
        "issue",
        "lane",
        "claim_id",
        "agent",
        "role",
        "base",
        "branch",
        "scope",
        "this_session",
        "worktree",
        "head",
        "pull_request",
        "stored",
        "stored_unavailable",
    ]
    assert (claim["issue"], claim["agent"], claim["branch"]) == (ISSUE, "Ada", LANE_BRANCH)
    assert (claim["this_session"], claim["worktree"], claim["head"]) == (
        True,
        str(json_scenario.world.world.directory),
        json_scenario.head,
    )
    assert (claim["pull_request"], claim["stored_unavailable"]) == (OPEN_PULL_REQUEST, None)
    assert list(claim["stored"]) == ["runs", "complete", "lane"]
    assert [run["run"] for run in claim["stored"]["runs"]] == [FIRST_RUN]
    assert (claim["stored"]["complete"], claim["stored"]["lane"]["risk"]) == (True, "normal")


def test_the_unclaimed_worktrees_and_the_trunk_hold_their_fields(
    json_scenario: JsonScenario,
) -> None:
    """Spec: NEXT-106."""
    assert json_scenario.digest["unclaimed_worktrees"] == [
        {
            "path": str(json_scenario.unclaimed),
            "head": json_scenario.world.head,
            "branch": "claude/issue-7-old",
        }
    ]
    assert json_scenario.digest["trunk"] == {
        "sha": json_scenario.trunk_tip,
        "state": "red",
        "check": TRUNK_CHECK,
        "conclusion": "failure",
        "error": None,
    }


def test_a_claim_without_worktree_has_null_worktree_head_and_runs_none_stored(
    make_digest_world: Callable[..., DigestWorld], capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-104."""
    world = make_digest_world((Standing(HELD_SCOPE, issue=ISSUE, branch="claude/issue-72-gone"),))

    [claim] = json.loads(world.digest(capsys, "--json").stdout)["claims"]

    assert (claim["worktree"], claim["head"], claim["pull_request"]) == (None, None, None)
    assert claim["stored"] == {"runs": [], "complete": None, "lane": None}


def test_display_controls_are_escaped_in_text_and_read_as_stored_in_json(
    make_digest_world: Callable[..., DigestWorld], capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-107."""
    agent = "Bea\x1b[2J"
    check = "ci\x1b[2J"
    world = make_digest_world(
        (Standing(HELD_SCOPE, issue=ISSUE, branch="fix/\x1b[2Jx", agent=agent),)
    )
    world.served.commit_checks_by_sha[world.trunk_tip] = (forge.CheckRun(check, "failure"),)
    controlled = world.add_worktree("tw\x1b[2Jo", "--detach")

    text = world.digest(capsys)
    data = json.loads(world.digest(capsys, "--json").stdout)

    assert "\x1b" not in text.stdout
    lines = digest_lines(text.stdout)
    assert lines[0] == f"claim issue #{ISSUE}: Bea\\x1b[2J (builder), branch fix/\\x1b[2Jx"
    assert (
        f"unclaimed worktree {str(controlled).replace(chr(27), chr(92) + 'x1b')} detached" in lines
    )
    assert any(line.startswith("trunk: red") and "ci\\x1b[2J" in line for line in lines)
    assert data["claims"][0]["agent"] == agent
    assert data["claims"][0]["branch"] == "fix/\x1b[2Jx"
    assert data["trunk"]["check"] == check
    assert str(controlled) in [entry["path"] for entry in data["unclaimed_worktrees"]]


UNTYPED_NUMBERS = [20, 30, 60, 61]


def add_items_naming_and_leaving_out_a_caller_kind(digest_world: DigestWorld) -> None:
    """Items 30 and 20 (listed apart) and untyped container 60 with child 61 name no kind; item 40
    names its own, container 50 types its child 51, and idea 70 is left out."""
    typed_container_50, children_50 = typed_container(50, (51,), "operator")
    typed_container_50 = replace(typed_container_50, author_is_member=True)
    untyped_container_60, children_60 = typed_container(60, (61,), None)
    untyped_container_60 = replace(untyped_container_60, author_is_member=True)
    served = digest_world.served
    served.board_issues += (
        board_issue(30, "Untyped", typed_body("Ship.", None)),
        board_issue(20, "Untyped too", typed_body("Ship.", None)),
        board_issue(40, "Typed", typed_body("Ship.", "incident")),
        typed_container_50,
        board_issue(51, "Child", typed_body("Ship.", None)),
        untyped_container_60,
        board_issue(61, "Child", typed_body("Ship.", None)),
        board_issue(
            70, "Wish", typed_body("Ship.", None), labels=(board_config.DEFAULT_IDEA_LABEL,)
        ),
    )
    served.children = {50: children_50, 60: children_60}


def test_the_digest_names_untyped_open_items_between_the_worktrees_and_the_trunk_line(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-108, NEXT-109, NEXT-110 -- E-NEXT-31."""
    add_items_naming_and_leaving_out_a_caller_kind(digest_world)
    unclaimed = digest_world.add_worktree("old", "-b", "claude/issue-7-old")
    digest_world.served.commit_checks_by_sha[digest_world.trunk_tip] = (
        forge.CheckRun(TRUNK_CHECK, "failure"),
    )

    lines = digest_lines(digest_world.digest(capsys).stdout)

    assert lines[1:] == [
        line for line in lines[1:] if line.startswith(("  ", "unclaimed", "untyped", "trunk"))
    ]
    untyped_at = next(index for index, line in enumerate(lines) if line.startswith("untyped"))
    assert lines[untyped_at] == (
        "untyped: 4 open work item(s) name no caller kind: #20, #30, #60, #61"
    )
    assert lines[untyped_at - 1] == f"unclaimed worktree {unclaimed} on claude/issue-7-old"
    assert lines[untyped_at + 1].startswith("trunk: red")


@pytest.mark.parametrize("surface", ["text", "json"])
def test_no_untyped_item_is_named_when_every_item_names_a_kind_or_is_an_idea(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str], surface: str
) -> None:
    """Spec: NEXT-108, NEXT-109."""
    digest_world.served.board_issues += (
        board_issue(
            70, "Wish", typed_body("Ship.", None), labels=(board_config.DEFAULT_IDEA_LABEL,)
        ),
    )

    if surface == "json":
        assert json.loads(digest_world.digest(capsys, "--json").stdout)["untyped"] == []
    else:
        assert "untyped:" not in digest_world.digest(capsys).stdout


def test_plain_next_prints_no_untyped_line(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-110."""
    add_items_naming_and_leaving_out_a_caller_kind(digest_world)

    assert "untyped:" not in digest_world.next(capsys).stdout


def test_the_digest_json_lists_the_untyped_numbers_in_ascending_order_and_plain_json_has_none(
    digest_world: DigestWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: NEXT-109, NEXT-110 -- E-NEXT-32."""
    add_items_naming_and_leaving_out_a_caller_kind(digest_world)

    plain = json.loads(digest_world.next(capsys, "--json").stdout)
    printed = json.loads(digest_world.digest(capsys, "--json").stdout)

    assert printed["untyped"] == UNTYPED_NUMBERS
    assert "untyped" not in plain
