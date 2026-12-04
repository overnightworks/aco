"""The claim key codec: how an identity and a branch become a state-ref entry name and back."""

import subprocess
from pathlib import Path

import pytest

from aco import protocol


def test_claim_key_round_trips_an_issue_identity() -> None:
    """Spec: CLAIM-02."""
    key = protocol.claim_key(protocol.IssueIdentity(42), "claude/issue-42-cut")

    assert key == "issue-42"
    assert protocol.parse_claim_key(key) == protocol.IssueIdentity(42)


def test_claim_key_round_trips_a_lane_branch_with_slash_and_percent() -> None:
    branch = "docs/rename-100%-done"

    key = protocol.claim_key(protocol.LaneIdentity(), branch)

    assert key == "lane-docs%2Frename-100%25-done"
    assert protocol.parse_claim_key(key) == protocol.LaneIdentity()


def test_claim_key_round_trips_a_255_character_lane_branch(empty_checkout: Path) -> None:
    branch = "docs/" + "a" * 248 + "/z"
    assert len(branch) == 255

    key = protocol.claim_key(protocol.LaneIdentity(), branch)

    assert "/" not in key
    assert protocol.parse_claim_key(key) == protocol.LaneIdentity()
    # One tree-entry segment for `hash-object`/`mktree`/`ls-tree`; `--missing`: no blob needed.
    entries = subprocess.run(
        ["git", "mktree", "--missing"],
        input=f"100644 blob {'0' * 40}\t{key}\n".encode(),
        check=False,
        cwd=empty_checkout,
        capture_output=True,
    )
    assert entries.returncode == 0


def test_claim_key_issue_and_lane_prefixes_never_collide() -> None:
    """Spec: CLAIM-04."""
    issue_key = protocol.claim_key(protocol.IssueIdentity(1), "irrelevant")
    lane_key = protocol.claim_key(protocol.LaneIdentity(), "issue-1")

    assert (issue_key, lane_key) == ("issue-1", "lane-issue-1")
    assert protocol.parse_claim_key(issue_key) == protocol.IssueIdentity(1)
    assert protocol.parse_claim_key(lane_key) == protocol.LaneIdentity()


@pytest.mark.parametrize(
    ("key", "match"),
    [
        pytest.param("resource-display", "neither the issue nor lane prefix", id="unknown-prefix"),
        pytest.param("issue-0", "malformed issue number", id="issue-zero"),
        pytest.param("issue-01", "malformed issue number", id="issue-leading-zero"),
        pytest.param("issue-abc", "malformed issue number", id="issue-not-a-number"),
        pytest.param("issue-²", "malformed issue number", id="issue-superscript-digit"),
        pytest.param("issue-٧٢", "malformed issue number", id="issue-non-ascii-digits"),
        pytest.param("issue-" + "7" * 19, "malformed issue number", id="issue-past-the-bound"),
        pytest.param("issue-" + "7" * 5000, "malformed issue number", id="issue-past-int-limit"),
        pytest.param("lane-%2", "malformed percent-escape", id="lane-incomplete-escape"),
        pytest.param("lane-%zz", "malformed percent-escape", id="lane-invalid-escape"),
        # `_percent_encode_branch` never emits a
        # literal byte outside `_LANE_KEY_UNRESERVED` -- these two hand-
        # corrupted blobs carry one anyway, a shape `claim_key` itself would
        # never produce, so `parse_claim_key` must refuse them rather than
        # silently decoding a key `serialize_claim_toml`'s writer never
        # wrote.
        pytest.param(
            "lane-feature/branch", "unescaped reserved character", id="lane-unescaped-slash"
        ),
        pytest.param("lane-café", "unescaped reserved character", id="lane-unescaped-unicode"),
    ],
)
def test_parse_claim_key_rejects_a_malformed_key(key: str, match: str) -> None:
    """Spec: CLAIM-09, CLAIM-64, CLAIM-65, CLAIM-66."""
    with pytest.raises(protocol.MalformedStateTreeError, match=match):
        protocol.parse_claim_key(key)


def test_parse_claim_key_accepts_an_issue_number_at_the_digit_bound() -> None:
    """Spec: CLAIM-64."""
    digits = "7" * protocol.MAXIMUM_ISSUE_NUMBER_DIGITS

    assert protocol.parse_claim_key(f"issue-{digits}") == protocol.IssueIdentity(int(digits))


def test_claim_id_rejects_a_value_that_is_not_a_valid_claim_id() -> None:
    with pytest.raises(protocol.ClaimError, match="not a valid claim id"):
        protocol.ClaimId("not a claim id")


def test_parse_claim_key_rejects_a_lane_key_whose_escape_does_not_decode_as_utf8() -> None:
    """Spec: CLAIM-56."""
    # `%FF` is a valid two-hex-digit escape but not a valid standalone UTF-8
    # byte, so the codec's decode step (not its hex-digit syntax check) fails.
    with pytest.raises(protocol.MalformedStateTreeError, match="does not decode as utf-8"):
        protocol.parse_claim_key("lane-%FF")
