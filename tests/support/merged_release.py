"""A merged pull request arranged in the order the forge does: a real merge or squash
commit on the bare remote, then the claim on the real state ref (none when `identity` is
None: the state a rerun finds after a completed release)."""

from dataclasses import dataclass
from pathlib import Path

import pytest
from board_fixtures import block_body, write_repository_config
from cli_fixtures import fresh_observation, landed_from_another_clone, push_lane_branch, real_git
from github_fixtures import (
    LANDING_BRANCH,
    WORK_ITEM_ISSUE,
    FakeForge,
    landing_pull_request,
    serve_forge,
)
from landing_world_parts import merge_on_the_forge
from store_fixtures import claim_intent, item_record, publish_claims_from_a_second_clone

from aco import body, items, protocol, store
from aco.board_config import MergeMethod

PULL_REQUEST = 12
LANDING_TITLE = "feat: land the lane (#12)"


@dataclass(frozen=True)
class MergedPullRequest:
    forge: FakeForge
    merge_commit: str
    claim_base: str


def arrange_merged_pull_request(
    monkeypatch: pytest.MonkeyPatch,
    clone: Path,
    remote: Path,
    *,
    identity: protocol.ClaimIdentity | None,
    trailers: tuple[str, ...],
    pull_request_body: str,
    branch: str = LANDING_BRANCH,
    claim_branch: str | None = None,
    method: MergeMethod = MergeMethod.MERGE,
    forge_base: str = "main",
    forge_reports_merged: bool = True,
    forge_merge_commit: str | None = None,
    claim_after_the_merge: tuple[str, ...] | None = None,
    scope: tuple[str, ...] = ("feature.txt",),
) -> MergedPullRequest:
    """`trailers` end the merge commit's message, the authority a release reads;
    `pull_request_body` is the forge's mutable text. The claim is published last on the
    real state ref, on `claim_branch` (the pull request's `branch` by default), its base
    the trunk tip before the merge, or, with `claim_after_the_merge`, the tip after the
    git step it names (an empty step is the merge commit itself). `forge_*` tell what the
    forge reports about the pull request, which a case may contradict with the remote."""
    push_lane_branch(clone, branch)
    claim_base = real_git(clone, "rev-parse", "main").stdout.strip()
    message = "\n\n".join((LANDING_TITLE, *(("\n".join(trailers),) if trailers else ())))
    merge_commit = merge_on_the_forge(remote, "main", branch, message, method)
    if claim_after_the_merge is not None:
        claim_base = (
            landed_from_another_clone(remote.parent, *claim_after_the_merge)
            if claim_after_the_merge
            else merge_commit
        )
    landing = landing_pull_request(
        body=pull_request_body,
        number=PULL_REQUEST,
        base_ref_name=forge_base,
        default_branch="main",
        head_ref_name=branch,
        merged=forge_reports_merged,
        merge_commit=forge_merge_commit or merge_commit,
        title=LANDING_TITLE,
    )
    forge = serve_forge(monkeypatch, FakeForge(landings={PULL_REQUEST: landing}))
    intents = (
        ()
        if identity is None
        else (
            claim_intent(
                identity=identity,
                branch=claim_branch or branch,
                claim_id="landing",
                scope=scope,
                base=protocol.ObjectId(claim_base),
            ),
        )
    )
    publish_claims_from_a_second_clone(clone, remote, intents)
    return MergedPullRequest(forge, merge_commit, claim_base)


def adopt_state_ref_storage(clone: Path, *, lane_branch: str | None) -> None:
    """`clone` on the trunk the merge made, configured for state-ref storage and, with
    `lane_branch`, checked out on the lane's branch, as a lane's own session runs `release`."""
    real_git(clone, "pull", "-q", "--ff-only", "origin", "main")
    write_repository_config(clone, 'storage = "state-ref"\n')
    if lane_branch is not None:
        real_git(clone, "checkout", "-q", lane_branch)


def state_ref_claims(clone: Path, remote: Path) -> dict[str, protocol.ActiveClaim]:
    return dict(store.peek_state(worktree=clone, remote=str(remote)).claims)


def item_text(
    size: body.Size | None,
    *,
    record: dict[str, object] | None = None,
    attempt: dict[str, object] | None = None,
) -> str:
    """The text of a work item that declares `size`, or none; `record` makes it a state-ref one
    and `attempt` an attempt."""
    data: dict[str, object] = {
        "version": 1,
        "now": "Ship it.",
        "next": "none",
        "done_when": "Merged.",
    }
    if size is not None:
        data["size"] = size.value
    if record is not None:
        data["record"] = record
    if attempt is not None:
        data["attempt"] = attempt
    return block_body(body.render_block(data).removesuffix("\n"), before="Prose.\n\n", after="")


def seed_open_item(
    clone: Path,
    remote: Path,
    size: body.Size | None = None,
    *,
    attempt: dict[str, object] | None = None,
    number: int = WORK_ITEM_ISSUE,
    labels: tuple[str, ...] = (),
) -> None:
    """Item `number` (the work item by default) as an open record on the real state ref,
    declaring `size` when given, carrying `attempt` when given and labelled `labels`."""
    content = item_text(
        size,
        record=item_record(title="Item", state="open", kind="task", labels=labels),
        attempt=attempt,
    )
    item_id = items.format_item_id(number)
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
