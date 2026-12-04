"""`aco release --merged <commit>` rerun from the default branch under
`storage = "state-ref"`, on real temporary git worktrees and the real state
ref. The forge is the only fake."""

import json
from pathlib import Path

import pytest
from board_fixtures import block_body
from cli_fixtures import fresh_observation, real_git, run_cli
from github_fixtures import LANDING_BRANCH, WORK_ITEM_ISSUE
from merged_release import (
    MergedPullRequest,
    adopt_state_ref_storage,
    arrange_merged_pull_request,
)
from store_fixtures import item_record, state_ref_tip

from aco import body, items, protocol, store


def seed_open_item(clone: Path, remote: Path) -> None:
    """The work item as an open record on the real state ref."""
    data = {
        "version": 1,
        "now": "Ship it.",
        "next": "none",
        "done_when": "Merged.",
        "record": item_record(title="Item", state="open", kind="task"),
    }
    content = block_body(body.render_block(data).removesuffix("\n"), before="Prose.\n\n", after="")
    item_id = items.format_item_id(WORK_ITEM_ISSUE)
    store.commit_transition(
        observed=fresh_observation(clone, remote),
        subject=store.TransitionSubject(f"seed item {item_id}"),
        intent=protocol.ItemWriteIntent(
            item_id=item_id,
            expected=None,
            new_oid=store.hash_blob(clone, content.encode()),
            operation_id="seed-item",
        ),
    )


def arrange_state_ref_landing(
    monkeypatch: pytest.MonkeyPatch,
    clone: Path,
    remote: Path,
    *,
    identity: protocol.ClaimIdentity | None,
    lane_branch: str | None,
) -> MergedPullRequest:
    """A merged pull request, the open item and state-ref storage on the real state ref."""
    landing = arrange_merged_pull_request(
        monkeypatch,
        clone,
        remote,
        identity=identity,
        trailers=(f"Work-Item: #{WORK_ITEM_ISSUE}",),
        pull_request_body="",
    )
    seed_open_item(clone, remote)
    adopt_state_ref_storage(clone, lane_branch=lane_branch)
    return landing


@pytest.mark.parametrize(
    "branch_flags", [(), ("--branch", "main")], ids=["no-branch", "trunk-branch"]
)
@pytest.mark.parametrize(
    ("output_flags", "expected_output"),
    [
        ((), "LANDED commit {merge_commit} already; nothing left to release\n"),
        (("--json",), {"branch": None, "worktree": None}),
    ],
    ids=["text", "json"],
)
def test_a_merged_rerun_from_the_trunk_reports_no_lane_branch_and_removes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    github_clone: Path,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
    output_flags: tuple[str, ...],
    expected_output: str | dict[str, None],
    branch_flags: tuple[str, ...],
) -> None:
    """Spec: LANREC-02, REL-47, REL-50, REL-65, REL-66. A rerun with no claim, run from the
    default branch with or without `--branch` naming it, has no lane branch: it
    prints no `worktree:` line and `--json` `branch` `null`, and removes nothing, the
    lane's worktree and branch included."""
    landing = arrange_state_ref_landing(
        monkeypatch, github_clone, bare_remote, identity=None, lane_branch=None
    )
    lane_worktree = tmp_path / "lane"
    real_git(github_clone, "worktree", "add", "-q", str(lane_worktree), LANDING_BRANCH)
    monkeypatch.chdir(github_clone)
    tip_before = state_ref_tip(bare_remote)

    result = run_cli(
        [
            "release",
            str(WORK_ITEM_ISSUE),
            "--agent",
            "Ada",
            "--merged",
            landing.merge_commit,
            *branch_flags,
            *output_flags,
        ],
        capsys,
    )

    assert (result.status, result.stderr) == (0, "")
    printed = (
        {field: json.loads(result.stdout)[field] for field in ("branch", "worktree")}
        if output_flags
        else result.stdout
    )
    expected = (
        expected_output.format(merge_commit=landing.merge_commit)
        if isinstance(expected_output, str)
        else expected_output
    )
    assert printed == expected
    assert state_ref_tip(bare_remote) == tip_before
    assert lane_worktree.is_dir()
    assert real_git(github_clone, "branch", "--list", LANDING_BRANCH).stdout.strip()


def test_a_state_ref_merged_release_names_the_landed_commit_in_its_json_outcome(
    monkeypatch: pytest.MonkeyPatch,
    github_clone: Path,
    bare_remote: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: REL-36. The `outcome` of a state-ref `--merged <commit>` release reads
    `landed <commit>` while its `reason` stays `merged`."""
    landing = arrange_state_ref_landing(
        monkeypatch,
        github_clone,
        bare_remote,
        identity=protocol.IssueIdentity(WORK_ITEM_ISSUE),
        lane_branch=LANDING_BRANCH,
    )

    result = run_cli(
        [
            "release",
            str(WORK_ITEM_ISSUE),
            "--agent",
            "Ada",
            "--merged",
            landing.merge_commit,
            "--json",
        ],
        capsys,
    )

    payload = json.loads(result.stdout)
    assert (result.status, payload["outcome"], payload["reason"]) == (
        0,
        f"landed {landing.merge_commit}",
        "merged",
    )
