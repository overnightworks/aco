"""The GitHub adapter notices a canonical remote that still names a renamed
repository: GitHub answers a reference with its canonical name, and a pull
request's answer also names what GitHub calls the run's repository. Before any
such answer the adapter asks once, only when an answer names another. The
GitHub CLI is the only fake."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import REPOSITORY, board_issue, complete_contract
from cli_fixtures import real_git, set_agent_identity_env
from github_fixtures import FakeForge, serve_forge
from github_pages import (
    api_head,
    api_issue_url,
    api_pull_request,
    filtered_issue_row,
    listing_answer,
    relation_connection,
    relation_node,
    relations_answer,
)
from store_fixtures import publish_claims_from_a_second_clone, state_ref_tip

from aco import agent_identity, board_read, forge, forge_records, github
from aco import cli as issue_claim
from aco.github import GitHubForge

pytestmark = pytest.mark.integration


STALE = "overnightworks/agent-providers"
CURRENT = "overnightworks/agent-runtime"
OTHER = "overnightworks/other-repo"
ANOTHER = "overnightworks/another-repo"
RENAMED_SENTENCE = f"GitHub renamed {STALE} to {CURRENT}; point the canonical remote at {CURRENT}"


@dataclass(frozen=True)
class Site:
    """One adapter entry point that turns a GitHub answer into a repository name."""

    reply: Callable[[str], str]
    read: Callable[[GitHubForge], object]
    lookups: int = 1


def _child_row_reply(repository: str) -> str:
    """The issue read as the adapter's own filter selects it, whose parent is issue 79 of
    `repository`; the same answer serves the read of the parent."""
    return json.dumps(filtered_issue_row(title="", parent=api_issue_url(repository, 79)))


def _pull_request_reply(repository: str, own_name: str | None = None) -> str:
    """A pull request whose head is a branch of `repository` and whose base repository GitHub
    calls `own_name`, `repository` when none is given."""
    owner, _, name = repository.partition("/")
    head = api_head(ref="claude/issue-72-land", repo={"name": name, "owner": {"login": owner}})
    base = {"ref": "main", "repo": {"default_branch": "main", "full_name": own_name or repository}}
    return json.dumps(api_pull_request(title="Land it", head=head, base=base, merged_at=None))


def _blockers_reply(*blockers: dict[str, object]) -> str:
    return relations_answer(blocked_by=relation_connection(*blockers))


def _children_reply(*children: dict[str, object]) -> str:
    return relations_answer(sub_issues=relation_connection(*children))


SITES = {
    "sub-issue": Site(
        lambda repository: _children_reply(relation_node(repository, 72)),
        lambda client: client.board_relations([79]),
    ),
    "parent": Site(
        _child_row_reply,
        lambda client: client.parent_issue(72),
    ),
    "blocker": Site(
        lambda repository: _blockers_reply(relation_node(repository, 7)),
        lambda client: client.board_relations([72]),
    ),
    "pull-request": Site(_pull_request_reply, lambda client: client.landing(12), lookups=0),
    "pull-request-base": Site(
        lambda repository: _pull_request_reply(STALE, own_name=repository),
        lambda client: client.landing(12),
        lookups=0,
    ),
}


@dataclass
class ScriptedGitHub:
    """A `gh` that answers every data call with `reply` and the repository
    lookup with `canonical`, recording each lookup."""

    canonical: str
    reply: str
    lookups: int = 0

    def __call__(self, arguments: list[str], *, input_data: bytes | None = None) -> str:
        if arguments[-2:] == ["--jq", ".full_name"]:
            self.lookups += 1
            return self.canonical
        return listing_answer(arguments, self.reply)


def _stale_client(site: Site, canonical: str = CURRENT) -> tuple[GitHubForge, ScriptedGitHub]:
    gh = ScriptedGitHub(canonical, site.reply(CURRENT))
    return GitHubForge(github.repository_id(STALE), run=gh), gh


@pytest.mark.parametrize("site", SITES.values(), ids=SITES.keys())
def test_a_reference_to_the_renamed_repository_refuses_naming_cause_and_fix(site: Site) -> None:
    client, gh = _stale_client(site)

    with pytest.raises(forge.ForgeRepositoryRenamedError) as refusal:
        site.read(client)

    assert (str(refusal.value), gh.lookups) == (RENAMED_SENTENCE, site.lookups)


@pytest.mark.parametrize("site", SITES.values(), ids=SITES.keys())
def test_a_run_with_only_its_own_references_asks_github_nothing_extra(site: Site) -> None:
    gh = ScriptedGitHub(STALE, site.reply(STALE))
    client = GitHubForge(github.repository_id(STALE), run=gh)

    site.read(client)

    assert gh.lookups == 0


def test_a_case_only_difference_refuses_the_same_way() -> None:
    gh = ScriptedGitHub("overnightworks/aco", SITES["parent"].reply("overnightworks/aco"))
    client = GitHubForge(github.repository_id("Overnightworks/Aco"), run=gh)

    with pytest.raises(forge.ForgeRepositoryRenamedError) as refusal:
        client.parent_issue(72)

    assert str(refusal.value) == (
        "GitHub renamed Overnightworks/Aco to overnightworks/aco; "
        "point the canonical remote at overnightworks/aco"
    )


def test_two_differing_references_cost_one_lookup() -> None:
    reply = _blockers_reply(relation_node(OTHER, 7), relation_node(ANOTHER, 8))
    gh = ScriptedGitHub(STALE, reply)
    client = GitHubForge(github.repository_id(STALE), run=gh)

    dependencies = client.board_relations([72])[72].blockers()

    assert (len(dependencies), gh.lookups) == (2, 1)


def test_a_foreign_blocker_is_returned_as_foreign_after_one_agreeing_lookup() -> None:
    gh = ScriptedGitHub(STALE, _blockers_reply(relation_node(OTHER, 7)))
    client = GitHubForge(github.repository_id(STALE), run=gh)

    dependencies = client.board_relations([150])[150].blockers()

    assert (dependencies[0].reference, gh.lookups) == (forge_records.IssueReference(OTHER, 7), 1)


def test_a_fork_branch_is_read_as_its_own_repository_without_a_lookup() -> None:
    gh = ScriptedGitHub(STALE, _pull_request_reply("fork/agent-providers", own_name=STALE))
    client = GitHubForge(github.repository_id(STALE), run=gh)

    source_repository = client.landing(12).source_repository

    assert (source_repository, gh.lookups) == (github.repository_id("fork/agent-providers"), 0)


def test_after_a_pull_request_read_a_foreign_blocker_costs_no_lookup() -> None:
    gh = ScriptedGitHub(STALE, _pull_request_reply(STALE))
    client = GitHubForge(github.repository_id(STALE), run=gh)
    client.landing(12)
    gh.reply = _blockers_reply(relation_node(OTHER, 7))

    dependencies = client.board_relations([150])[150].blockers()

    assert (dependencies[0].reference, gh.lookups) == (forge_records.IssueReference(OTHER, 7), 0)


def test_a_foreign_sub_issue_is_returned_as_foreign_after_one_agreeing_lookup() -> None:
    gh = ScriptedGitHub(STALE, SITES["sub-issue"].reply(OTHER))
    client = GitHubForge(github.repository_id(STALE), run=gh)

    children = client.board_relations([79])[79].children

    foreign = [child for child in children if isinstance(child, forge_records.ForeignChild)]
    assert ([str(child.reference) for child in foreign], gh.lookups) == ([f"{OTHER}#72"], 1)


def test_a_lookup_answer_that_names_no_repository_becomes_the_board_read_hint() -> None:
    client, _gh = _stale_client(SITES["parent"], canonical="overnightworks")

    outcome = board_read.board_read_after_write(lambda: client.parent_issue(72))

    assert isinstance(outcome, str)
    assert outcome.startswith(
        "hint: could not read the board to report what this write freed "
        "(GitHub returned a malformed repository name)"
    )


def test_a_lookup_answer_that_names_no_repository_is_a_malformed_forge_response() -> None:
    client, _gh = _stale_client(SITES["parent"], canonical="overnightworks")

    with pytest.raises(forge.ForgeMalformedResponseError, match="malformed repository name"):
        client.parent_issue(72)


@dataclass(kw_only=True)
class _ForgeWhoseParentsAreGitHubs(FakeForge):
    """`start`'s fake forge, its parent read answered by the real adapter over `gh`."""

    parents_over_gh: GitHubForge

    def parent_issue(self, number: int) -> forge_records.ParentIssue | None:
        return self.parents_over_gh.parent_issue(number)


def test_start_on_a_sub_issue_of_a_stale_clone_refuses_and_builds_nothing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    github_clone: Path,
    bare_remote: Path,
) -> None:
    """Spec: PIN-52 (E-PIN-42)."""
    run_repository = github.repository_id(REPOSITORY)
    title = "Port the thing (#434 slice 13)"
    site = SITES["parent"]
    over_gh = GitHubForge(run_repository, run=ScriptedGitHub(CURRENT, site.reply(CURRENT)))
    fake = _ForgeWhoseParentsAreGitHubs(
        board_issues=(board_issue(437, title, complete_contract("Build it.", scope=["base.txt"])),),
        issue_references={437: forge.ItemReference(forge.ItemState.OPEN, title, "")},
        parents_over_gh=over_gh,
    )
    serve_forge(monkeypatch, fake)
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Ada"})
    monkeypatch.chdir(github_clone)
    publish_claims_from_a_second_clone(github_clone, bare_remote, ())
    tip_before = state_ref_tip(bare_remote)

    status = issue_claim.main(["--repo", REPOSITORY, "start", "437"])

    captured = capsys.readouterr()
    assert (status, captured.out, captured.err) == (
        2,
        "",
        f"ERROR: GitHub renamed {REPOSITORY} to {CURRENT}; "
        f"point the canonical remote at {CURRENT}\n",
    )
    assert state_ref_tip(bare_remote) == tip_before
    assert not (github_clone.parent / f"{github_clone.name}-worktrees").exists()
    assert real_git(github_clone, "worktree", "list").stdout.count("\n") == 1
