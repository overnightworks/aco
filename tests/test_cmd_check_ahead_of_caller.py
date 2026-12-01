"""`aco check <pr>` and the list of code built ahead of its caller."""

from dataclasses import replace

import pytest
from board_fixtures import REPOSITORY
from check_pull_request_fixtures import (
    ITEM_WORLD,
    LANE_BRANCH,
    LANE_WORLD,
    README_LISTING,
    Flags,
    PullRequestCase,
    PullRequestCheck,
    PullRequestWorld,
    declares,
    refused,
    rendered,
)
from cli_fixtures import pull_request_listing
from github_fixtures import LANDING_BRANCH, MERGE_COMMIT_SHA
from store_fixtures import claim_intent

from aco import ahead_of_caller, forge, protocol

LIST_PATH = ahead_of_caller.LIST_PATH
WORK_ITEM_BODY = "Work-Item: #72\n\nCloses #72"
LABEL = f"Work-Item: {REPOSITORY}#72"
REFUSAL = f"leaves {LIST_PATH} malformed: {LIST_PATH} has the unknown top-level key 'cod'"
LIST_CHANGE = pull_request_listing(MERGE_COMMIT_SHA, forge.ChangedFile(LIST_PATH, None))
CLAIMED_LIST = (
    claim_intent(identity=protocol.IssueIdentity(72), branch=LANDING_BRANCH, scope=(LIST_PATH,)),
)


def changing_the_list(list_at_head: str | None) -> PullRequestWorld:
    return replace(
        ITEM_WORLD, claims=CLAIMED_LIST, listing=LIST_CHANGE, ahead_of_caller=list_at_head
    )


CASES = {
    "malformed-list-at-head-is-refused": refused(
        WORK_ITEM_BODY, REFUSAL, 6, changing_the_list("[[cod]]\n"), (12,)
    ),
    "malformed-list-in-a-no-item-pull-request-is-refused": refused(
        "No-Item: docs\n\nTidy the README.",
        REFUSAL,
        5,
        replace(
            LANE_WORLD,
            claims=(
                claim_intent(
                    identity=protocol.LaneIdentity(), branch=LANE_BRANCH, scope=(LIST_PATH,)
                ),
            ),
            listing=LIST_CHANGE,
            ahead_of_caller="[[cod]]\n",
        ),
        (12,),
    ),
    "claim-refusal-precedes-the-malformed-list": refused(
        WORK_ITEM_BODY,
        f"changes {LIST_PATH}, which its claim does not cover; rescope the claim or revert them",
        5,
        replace(ITEM_WORLD, listing=LIST_CHANGE, ahead_of_caller="[[cod]]\n"),
        (12,),
    ),
    "well-formed-list-passes": declares(WORK_ITEM_BODY, LABEL, 5, changing_the_list("")),
    "list-removed-at-head-passes": declares(WORK_ITEM_BODY, LABEL, 5, changing_the_list(None)),
    "list-renamed-away-passes": declares(
        WORK_ITEM_BODY,
        LABEL,
        5,
        replace(
            changing_the_list(None),
            claims=(
                claim_intent(
                    identity=protocol.IssueIdentity(72),
                    branch=LANDING_BRANCH,
                    scope=(LIST_PATH, "notes.toml"),
                ),
            ),
            listing=pull_request_listing(
                MERGE_COMMIT_SHA, forge.ChangedFile("notes.toml", LIST_PATH)
            ),
        ),
    ),
    "unchanged-list-is-not-judged": declares(
        WORK_ITEM_BODY,
        LABEL,
        4,
        replace(ITEM_WORLD, listing=README_LISTING, ahead_of_caller="[[cod]]\n"),
    ),
}


@pytest.mark.parametrize(("case", "flags"), rendered(CASES))
def test_a_pull_request_is_judged_by_the_list_only_when_it_changes_it(
    case: PullRequestCase, flags: Flags, check_pull_request: PullRequestCheck
) -> None:
    """Spec: LAND-94, LAND-95, CHECK-01"""
    check_pull_request(case, flags)
