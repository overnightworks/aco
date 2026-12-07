"""How a claim and its age are named in a line a command prints."""

from datetime import UTC, datetime, timedelta

from . import items, protocol
from .body import Storage

CLAIM_OLD_AFTER = timedelta(hours=1)


def _floored_claim_minutes(age: timedelta) -> int:
    return max(0, int(age.total_seconds())) // 60


def format_claim_age(age: timedelta) -> str:
    hours, minutes = divmod(_floored_claim_minutes(age), 60)
    return f"{hours}h {minutes}m"


def claim_is_old(age: timedelta) -> bool:
    return age > CLAIM_OLD_AFTER


def claim_holder_key(claim: protocol.ScopedClaim) -> int | str:
    identity = claim.identity
    return claim.branch if isinstance(identity, protocol.LaneIdentity) else identity.issue


def holder_subject(holder: int | str, storage: Storage) -> str:
    if isinstance(holder, str):
        return f"lane {protocol.terminal_text(holder)}"
    return f"issue {items.item_label(holder, storage)}"


def claim_subject(claim: protocol.ScopedClaim, storage: Storage) -> str:
    return holder_subject(claim_holder_key(claim), storage)


def claim_age_fields(opened_at: datetime, now: datetime) -> tuple[str, bool]:
    """The rendered age and old-ness of a claim opened at `opened_at` (a
    commit's committer date -- not a ledger comment
    timestamp)."""
    age = now.astimezone(UTC) - opened_at.astimezone(UTC)
    return format_claim_age(age), claim_is_old(age)


def claim_age_suffix(opened_at: datetime, now: datetime) -> str:
    rendered, old = claim_age_fields(opened_at, now)
    return f" {rendered} old" if old else f" {rendered}"


def selected_store_claim(
    observed: protocol.ClaimState,
    identity: protocol.ClaimIdentity,
    branch: str | None,
    storage: Storage,
) -> protocol.ActiveClaim:
    """The one live store claim `rescope`/`release` names: at most one claim
    is ever live per identity (the store's own invariant), so this is a
    direct key lookup, never the ledger's filter-then-disambiguate walk.
    A refusal names the
    item in `storage`'s form.
    """
    if isinstance(identity, protocol.LaneIdentity) and not branch:
        raise protocol.ClaimUnavailableError(
            "lane release requires a non-empty current branch; check out the "
            "docs/ or fix/ lane branch, or pass an issue number"
        )
    selected = observed.claims.get(protocol.claim_key(identity, branch or ""))
    if selected is None:
        raise no_active_build_claim(identity, branch or "", storage)
    return selected


def no_active_build_claim(
    identity: protocol.ClaimIdentity, branch: str, storage: Storage
) -> protocol.ClaimUnavailableError:
    """REL-09's refusal, naming the item in `storage`'s form."""
    subject = protocol.identity_summary(identity, branch, items.item_labeller(storage))
    return protocol.ClaimUnavailableError(f"{subject} has no active build claim")


def named_refusal(error: protocol.ClaimError, storage: Storage) -> protocol.ClaimError:
    """`error` as a report prints it: naming its item the way `storage`'s
    board does."""
    return protocol.ClaimError(error.named(items.item_labeller(storage)))
