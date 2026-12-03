"""One claim's views that `claim`, `status`, `rescope`, `release`, `brief` and `next` share."""

from .protocol import (
    ActiveClaim,
    ClaimIdentity,
    LaneIdentity,
    ScopedClaim,
    terminal_text,
)


def touch_json(claim: ScopedClaim) -> dict[str, object]:
    return {
        **identity_json(claim.identity),
        "claim_id": claim.claim_id,
        "agent": claim.agent,
        "scope": list(claim.scope),
    }


def identity_json(identity: ClaimIdentity) -> dict[str, object]:
    """`issue`/`lane` pair for one claim's discriminated identity, for JSON output.

    A lane claim's name lives in the sibling `branch` field of the same JSON
    object, so `lane` stays a bare marker instead of duplicating it.
    """
    if isinstance(identity, LaneIdentity):
        return {"issue": None, "lane": True}
    return {"issue": identity.issue, "lane": None}


def claim_identity_fields(claim: ActiveClaim) -> dict[str, object]:
    """The one claim-identity dict every `--json` view of a live claim
    shares -- `status`, `claim`, and `rescope` each spread this instead of typing the same seven
    fields out by hand with their own drifting order. A view still projects its own remaining
    fields explicitly beside it: `whole` (`status` alone) and whatever else is that view's own
    (`overlaps`/`age`/`old` for `status`, `versioned_files`/`touches`/`checks` for `claim`)."""
    return {
        **identity_json(claim.identity),
        "claim_id": claim.claim_id,
        "agent": claim.agent,
        "role": claim.role,
        "base": claim.base,
        "branch": claim.branch,
        "scope": list(claim.scope),
    }


def claim_holder(claim: ActiveClaim) -> str:
    return f"{terminal_text(claim.agent)} ({terminal_text(claim.role)})"
