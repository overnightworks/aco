"""Parts a landing world is assembled from: the forge's file listing, its own merge, the merge
observer and the land command with a lane record."""

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from board_fixtures import REPOSITORY
from cli_fixtures import pull_request_listing, real_git
from lane_record_fixtures import land_arguments_with_record
from store_fixtures import lineage_observation

from aco import forge
from aco.board_config import MergeMethod

if TYPE_CHECKING:
    from github_fixtures import FakeForge


def landing_listing(head: str, *paths: str) -> forge.PullRequestChanges:
    """What the forge lists for a landing that changes `paths` at `head`."""
    return pull_request_listing(head, *(forge.ChangedFile(path, None) for path in paths))


def land_command_with_record(directory: Path, head: str) -> list[str]:
    """`aco land` of pull request 12 at `head`, with a lane record file in `directory` approving
    it, for a lane whose claim stores no run."""
    return ["--repo", REPOSITORY, "land", *land_arguments_with_record(directory, head, 12)]


def observe_merge_entry(
    monkeypatch: pytest.MonkeyPatch, client: FakeForge, clone: Path
) -> list[tuple[object, object]]:
    """The claim-state lineage `clone` shows at each merge `client` is asked for."""
    entry: list[tuple[object, object]] = []
    merge = client.merge_landing

    def observe_entry(
        number: int, *, head_sha: str, method: MergeMethod, title: str, body: str
    ) -> str:
        entry.append(lineage_observation(clone))
        return merge(number, head_sha=head_sha, method=method, title=title, body=body)

    monkeypatch.setattr(client, "merge_landing", observe_entry)
    return entry


def merge_on_the_forge(
    remote: Path,
    default_branch: str,
    source_branch: str,
    message: str,
    method: MergeMethod,
) -> str:
    """The commit a forge's own merge of `source_branch` into `default_branch` with `method`
    pushes to the bare `remote` -- a merge commit, or one squashed single-parent commit -- built
    in a clone of it beside `remote` so no landing checkout moves with it."""
    clone = remote.parent / "forge-merge"
    real_git(remote.parent, "clone", "-q", "-b", default_branch, str(remote), str(clone))
    # `merge` and `commit` start detached maintenance that may still write
    # into `.git/objects` while `rmtree` removes the clone.
    real_git(clone, "config", "maintenance.auto", "false")
    real_git(clone, "config", "user.name", "Forge")
    real_git(clone, "config", "user.email", "forge@example.com")
    real_git(clone, "config", "commit.gpgsign", "false")
    if method is MergeMethod.SQUASH:
        real_git(clone, "merge", "-q", "--squash", f"origin/{source_branch}")
        real_git(clone, "commit", "-q", "-m", message)
    else:
        real_git(clone, "merge", "-q", "--no-ff", "-m", message, f"origin/{source_branch}")
    real_git(clone, "push", "-q", "origin", f"HEAD:{default_branch}")
    merge = real_git(clone, "rev-parse", "HEAD").stdout.strip()
    shutil.rmtree(clone)
    return merge
