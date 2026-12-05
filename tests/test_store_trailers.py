"""The trailer block of the commit `store.commit_transition` lands for each intent, read from the
real pushed commit on a real bare remote."""

from collections.abc import Callable
from pathlib import Path

import pytest
from cli_fixtures import fresh_observation, real_git
from store_fixtures import claim_intent

from aco import protocol, store

pytestmark = pytest.mark.integration


CLAIM_ID = "a1"
ITEM_ID = "aco-000001"
OPERATION_ID = "op-under-test"


def _rescope(_worktree: Path) -> protocol.ClaimTransitionIntent:
    return protocol.RescopeIntent(
        claim_id=protocol.ClaimId(CLAIM_ID),
        agent="Ada",
        role="builder",
        scope=("README.md",),
        operation_id=OPERATION_ID,
    )


def _handover(_worktree: Path) -> protocol.ClaimTransitionIntent:
    return protocol.HandoverIntent(
        claim_id=protocol.ClaimId(CLAIM_ID),
        previous_agent="Ada",
        agent="Grace",
        operation_id=OPERATION_ID,
    )


def _release(_worktree: Path) -> protocol.ClaimTransitionIntent:
    return protocol.ReleaseIntent(
        claim_id=protocol.ClaimId(CLAIM_ID),
        agent="Ada",
        role="builder",
        outcome=protocol.AbandonedRelease("done"),
        operation_id=OPERATION_ID,
    )


def _item_write(worktree: Path) -> protocol.ClaimTransitionIntent:
    return protocol.ItemWriteIntent(
        item_id=ITEM_ID,
        expected=None,
        new_oid=store.hash_blob(worktree, b"open\n"),
        operation_id=OPERATION_ID,
    )


def _lane_record(worktree: Path) -> protocol.ClaimTransitionIntent:
    return protocol.RunsWriteIntent(
        claim_id=protocol.ClaimId(CLAIM_ID),
        agent="Ada",
        expected=None,
        new_oid=store.hash_blob(worktree, b'{"version": 1, "runs": []}\n'),
        operation_id=OPERATION_ID,
        holder_refusal=lambda holder: f"only the holder may write ({holder})",
        stale_refusal="the runs were written since they were read",
    )


@pytest.mark.parametrize(
    ("build_intent", "trailers"),
    [
        pytest.param(
            _rescope,
            f"operation_id: {OPERATION_ID}\nclaim_id: {CLAIM_ID}\nintent: rescope\n",
            id="rescope-names-the-claim",
        ),
        pytest.param(
            _handover,
            f"operation_id: {OPERATION_ID}\nclaim_id: {CLAIM_ID}\nintent: handover\n",
            id="handover-names-the-claim",
        ),
        pytest.param(
            _release,
            f"operation_id: {OPERATION_ID}\nclaim_id: {CLAIM_ID}\nintent: release\n",
            id="release-names-the-claim",
        ),
        pytest.param(
            _item_write,
            f"operation_id: {OPERATION_ID}\nitem_id: {ITEM_ID}\nintent: item_write\n",
            id="item-write-names-the-item-instead-of-a-claim",
        ),
        pytest.param(
            _lane_record,
            f"operation_id: {OPERATION_ID}\nclaim_id: {CLAIM_ID}\nintent: lane_record\n",
            id="lane-record-names-the-claim",
        ),
    ],
)
def test_a_landed_transition_commit_carries_its_operation_id_intent_and_subject_id(
    bare_remote: Path,
    worktree: Path,
    build_intent: Callable[[Path], protocol.ClaimTransitionIntent],
    trailers: str,
) -> None:
    """Spec: CAS-06 -- every intent but a claim and a landing."""
    store.bootstrap(worktree=worktree, remote=str(bare_remote))
    store.commit_transition(
        observed=fresh_observation(worktree, bare_remote),
        subject=store.TransitionSubject("claim issue 42"),
        intent=claim_intent(claim_id=CLAIM_ID),
    )

    landed = store.commit_transition(
        observed=fresh_observation(worktree, bare_remote),
        subject=store.TransitionSubject("the transition"),
        intent=build_intent(worktree),
    )

    assert landed.tip is not None
    message = real_git(bare_remote, "cat-file", "-p", str(landed.tip)).stdout.split("\n\n", 1)[1]
    assert message == f"the transition\n\n{trailers}"
