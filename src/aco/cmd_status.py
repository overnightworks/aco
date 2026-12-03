"""The `status` command (`specs/status.spec.md`)."""
# ruff: noqa: T201 - the status command writes its result lines to stdout

import argparse
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from . import (
    board_read,
    body,
    checkout,
    claim_conflicts,
    claim_json,
    claim_overlap,
    protocol,
    report,
    workboard,
)
from .session import (
    LaneSharedReading,
    LaneSharedUnavailable,
    RunContext,
    lane_shared_covers,
    trunk_lane_shared_reading,
)


def _status_claims(
    claims: tuple[protocol.ActiveClaim, ...], held: claim_overlap.HeldClaims, issue: int | None
) -> tuple[tuple[protocol.ActiveClaim, ...], claim_conflicts.ClaimConflictIndex]:
    """The related claims as stored, and the conflict index over their held
    paths."""
    widened = held.widened(claims)
    selected = tuple(
        claim
        for claim in widened
        if issue is None
        or (isinstance(claim.identity, protocol.IssueIdentity) and claim.identity.issue == issue)
    )
    index = claim_conflicts.claim_conflict_index(widened)
    if not selected:
        return (), index
    related_ids = (
        {claim.claim_id for claim in claims}
        if issue is None
        else claim_conflicts.related_claim_ids(index, selected)
    )
    related = tuple(claim for claim in claims if claim.claim_id in related_ids)
    return related, index


def _overlap_subjects(
    claims_by_id: Mapping[str, protocol.ActiveClaim], peer_ids: set[str]
) -> list[dict[str, object]]:
    return [
        {
            **claim_json.identity_json(peer.identity),
            "claim_id": peer.claim_id,
            "agent": peer.agent,
        }
        for claim_id in sorted(peer_ids)
        if (peer := claims_by_id.get(claim_id)) is not None
    ]


def _overlap_note(
    claims_by_id: Mapping[str, protocol.ActiveClaim], peer_ids: set[str], storage: body.Storage
) -> str | None:
    peers = [claims_by_id[claim_id] for claim_id in sorted(peer_ids) if claim_id in claims_by_id]
    if not peers:
        return None
    return "overlaps " + ", ".join(
        f"{workboard.claim_subject(claim, storage)} ({claim.claim_id})" for claim in peers
    )


@dataclass(frozen=True)
class _ClaimReportContext:
    """The facts every claim in one `status` read shares -- bundled so a
    caller never passes PLR0913's five arguments."""

    index: claim_conflicts.ClaimConflictIndex
    storage: body.Storage
    held: claim_overlap.HeldClaims


def _print_claim_status_lines(
    claim: protocol.ActiveClaim,
    claims_by_id: Mapping[str, protocol.ActiveClaim],
    context: _ClaimReportContext,
    opened_at: datetime,
    observed_at: datetime,
) -> None:
    state = "CONFLICT" if claim.claim_id in context.index.conflict_ids else "CLAIMED"
    print(
        f"{state} {workboard.claim_subject(claim, context.storage)}: {claim_holder(claim)} "
        f"base={claim.base} branch={protocol.terminal_text(claim.branch)} claim={claim.claim_id}"
        f"{workboard.claim_age_suffix(opened_at, observed_at)}"
    )
    for path in claim.scope:
        print(f"  {path}")
    if claim.resource is not None:
        print(f"  resource {claim.resource.name}={claim.resource.value}")
    if claim.whole_reason is not None:
        print(f"  whole: {protocol.terminal_text(claim.whole_reason)}")
    if (detail := context.held.unread.get(claim.claim_id)) is not None:
        print(f"  {claim_overlap.unread_branch_warning(claim, detail, context.storage)}")
    note = _overlap_note(
        claims_by_id,
        claim_conflicts.overlap_peer_ids(context.index, context.held.widen(claim)),
        context.storage,
    )
    if note is not None:
        print(f"  {note}")


def _print_related_claims(
    claims: tuple[protocol.ActiveClaim, ...],
    related: tuple[protocol.ActiveClaim, ...],
    context: _ClaimReportContext,
    ages: Mapping[str, datetime],
    observed_at: datetime,
) -> int:
    claims_by_id: dict[str, protocol.ActiveClaim] = {claim.claim_id: claim for claim in claims}
    for claim in related:
        _print_claim_status_lines(claim, claims_by_id, context, ages[claim.claim_id], observed_at)
    return 2 if any(claim.claim_id in context.index.conflict_ids for claim in related) else 0


@dataclass(frozen=True)
class StatusRead:
    """What one `status` read holds: the live claims, their held paths and
    the trunk's lane-shared entries."""

    claims: tuple[protocol.ActiveClaim, ...]
    held: claim_overlap.HeldClaims
    lane_shared: LaneSharedReading


def _status(
    read: StatusRead, issue: int | None, ages: Mapping[str, datetime], storage: body.Storage
) -> int:
    """Every related claim's block, then the lane-shared files once, named only beside a claim that
    may write them."""
    observed_at = datetime.now(UTC)
    related, index = _status_claims(read.claims, read.held, issue)
    if related:
        context = _ClaimReportContext(index, storage, read.held)
        exit_code = _print_related_claims(read.claims, related, context, ages, observed_at)
        shared = lane_shared_line(read.lane_shared)
        if shared is not None:
            print(shared)
        return exit_code
    subject = "repository" if issue is None else f"issue {workboard.item_label(issue, storage)}"
    print(f"UNCLAIMED {subject}")
    return 0


class _StatusReason(StrEnum):
    """`aco status`'s own `--json` `reason` vocabulary
    (`specs/status.spec.md` STAT-03/STAT-05): `claimed`, `unclaimed`, and
    `conflict` are its own three read states. `status` is forge-free
    (STAT-16) and never resolves a repository target, so it names no
    `invalid_usage` of its own -- only `unavailable`, reached when
    `store.fetch_state` refuses a rewritten or malformed state ref."""

    CLAIMED = "claimed"
    UNCLAIMED = "unclaimed"
    CONFLICT = "conflict"
    UNAVAILABLE = "unavailable"


def _status_claim_json(
    claim: protocol.ActiveClaim,
    claims_by_id: Mapping[str, protocol.ActiveClaim],
    context: _ClaimReportContext,
    ages: Mapping[str, datetime],
    observed_at: datetime,
) -> dict[str, object]:
    age, old = workboard.claim_age_fields(ages[claim.claim_id], observed_at)
    return {
        **claim_json.claim_identity_fields(claim),
        **claim_json.resource_fields(claim.resource),
        **({"whole": claim.whole_reason} if claim.whole_reason is not None else {}),
        "overlaps": _overlap_subjects(
            claims_by_id, claim_conflicts.overlap_peer_ids(context.index, context.held.widen(claim))
        ),
        "state": "CONFLICT" if claim.claim_id in context.index.conflict_ids else "CLAIMED",
        "age": age,
        "old": old,
    }


def _status_json(
    read: StatusRead,
    issue: int | None,
    ages: Mapping[str, datetime],
    tip: protocol.ObjectId | None,
    storage: body.Storage,
) -> int:
    observed_at = datetime.now(UTC)
    related, index = _status_claims(read.claims, read.held, issue)
    if not related:
        reason = _StatusReason.UNCLAIMED
    elif any(claim.claim_id in index.conflict_ids for claim in related):
        reason = _StatusReason.CONFLICT
    else:
        reason = _StatusReason.CLAIMED
    claims_by_id: dict[str, protocol.ActiveClaim] = {claim.claim_id: claim for claim in read.claims}
    context = _ClaimReportContext(index, storage, read.held)
    claims_payload = [
        _status_claim_json(claim, claims_by_id, context, ages, observed_at) for claim in related
    ]
    report.emit_json(
        reason is not _StatusReason.CONFLICT,
        reason,
        issue=issue,
        tip=tip,
        claims=claims_payload,
        **lane_shared_json(read.lane_shared),
    )
    return 2 if reason is _StatusReason.CONFLICT else 0


def _status_path(
    claims: tuple[protocol.ActiveClaim, ...],
    path: str,
    storage: body.Storage,
    lane_shared: LaneSharedReading,
) -> None:
    """`path`'s holders; with none, `LANE-SHARED` for a path the trunk's
    `lane_shared` covers, which any claim may write, else
    `UNCLAIMED`. A defective trunk configuration adds its own line."""
    holders = protocol.claims_holding_path(claims, path)
    if holders:
        _print_path_holders(holders, path, storage)
    elif lane_shared_covers(lane_shared, path):
        print(f"LANE-SHARED {path}")
    else:
        print(f"UNCLAIMED {path}")
    if isinstance(lane_shared, LaneSharedUnavailable):
        print(_lane_shared_unavailable_line(lane_shared))


def claim_holder(claim: protocol.ActiveClaim) -> str:
    return f"{protocol.terminal_text(claim.agent)} ({protocol.terminal_text(claim.role)})"


def _print_path_holders(
    holders: tuple[protocol.ActiveClaim, ...], path: str, storage: body.Storage
) -> None:
    for claim in holders:
        print(
            f"CLAIMED {path} {workboard.claim_subject(claim, storage)}: "
            f"{claim_holder(claim)} "
            f"claim={claim.claim_id}"
        )
        if claim.whole_reason is not None:
            print(f"  whole: {protocol.terminal_text(claim.whole_reason)}")
    if len(holders) > 1:
        print(
            "overlap: "
            + ", ".join(
                f"{workboard.claim_subject(claim, storage)} ({claim.claim_id})" for claim in holders
            )
        )


def _lane_shared_unavailable_line(unavailable: LaneSharedUnavailable) -> str:
    return f"lane-shared: unavailable ({unavailable.defect})"


def lane_shared_line(lane_shared: LaneSharedReading) -> str | None:
    """The one line `status` and `brief` name the repository's lane-shared
    entries with, so a builder comparing its changes
    with its claim scope counts them as allowed: an entry naming no path the
    trunk tracks is marked so, never shown as a grant, and a defective trunk
    configuration names its defect; `None` when none is
    configured."""
    if isinstance(lane_shared, LaneSharedUnavailable):
        return _lane_shared_unavailable_line(lane_shared)
    if not lane_shared:
        return None
    return "lane-shared: " + ", ".join(
        entry.path if entry.tracked else f"{entry.path} (names no tracked path)"
        for entry in lane_shared
    )


def lane_shared_json(lane_shared: LaneSharedReading) -> dict[str, object]:
    """`lane_shared` and `lane_shared_unavailable`, the `--json` form of
    `lane_shared_line`: the entries with whether each names a
    trunk-tracked path, or `null` beside the defect that hides them."""
    if isinstance(lane_shared, LaneSharedUnavailable):
        return {"lane_shared": None, "lane_shared_unavailable": lane_shared.defect}
    return {
        "lane_shared": [{"path": entry.path, "tracked": entry.tracked} for entry in lane_shared],
        "lane_shared_unavailable": None,
    }


def _status_path_json(
    claims: tuple[protocol.ActiveClaim, ...], path: str, lane_shared: LaneSharedReading
) -> int:
    holders = protocol.claims_holding_path(claims, path)
    reason = _StatusReason.UNCLAIMED if not holders else _StatusReason.CLAIMED
    claims_payload = [
        {
            **claim_json.claim_identity_fields(claim),
            **claim_json.resource_fields(claim.resource),
            **({"whole": claim.whole_reason} if claim.whole_reason is not None else {}),
            "state": "CLAIMED",
        }
        for claim in holders
    ]
    report.emit_json(
        True, reason, path=path, claims=claims_payload, **lane_shared_json(lane_shared)
    )
    return 0


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """`status` reads live claims from the store directly,
    routed by `cli._COMMANDS` without forge resolution (a cut-over
    repository may have no ledger issue left at all).
    It is forge-free: `--repo` is meaningless here and unused.
    Every `protocol.ClaimError` `_status_read` can raise -- a rewritten or
    malformed state ref -- reports through `report.refuse` as `unavailable`: `status` names no
    `invalid_usage` of its own (see `_StatusReason`).
    """
    try:
        return _status_read(parsed, context)
    except protocol.ClaimError as error:
        return report.refuse(_StatusReason.UNAVAILABLE, error, as_json=parsed.json)


def _held_claims(
    context: RunContext, claims: tuple[protocol.ActiveClaim, ...], lane_shared: LaneSharedReading
) -> claim_overlap.HeldClaims:
    """Each claim's held paths against the trunk; with no trunk resolving
    (STAT-31) every claim holds its scope alone. Any other failure reading
    the trunk refuses."""
    try:
        trunk = context.trunk_ref
    except checkout.TrunkUnknownError:
        return claim_overlap.HeldClaims.of_scopes(claims)
    return claim_overlap.held_claims(
        claims, trunk=trunk, directory=context.toplevel, lane_shared=lambda: lane_shared
    )


def _status_read(parsed: argparse.Namespace, context: RunContext) -> int:
    worktree = context.toplevel
    state = context.observation
    claims = tuple(state.claims.values())
    lane_shared = trunk_lane_shared_reading(context.configured_canonical_remote, context.toplevel)
    if parsed.path is not None:
        # `--path` prints no age, so it never reads a claim's ancestry: a
        # lineage break in one unrelated claim must not stop this answer
        # (README "status --path").
        if parsed.json:
            return _status_path_json(claims, parsed.path, lane_shared)
        _status_path(claims, parsed.path, context.config.storage, lane_shared)
        return 0
    ages = board_read.claim_ages(worktree, state)
    issue = protocol.optional_issue_number(parsed.issue)
    read = StatusRead(claims, _held_claims(context, claims, lane_shared), lane_shared)
    if parsed.json:
        return _status_json(read, issue, ages, state.tip, context.config.storage)
    return _status(read, issue, ages, context.config.storage)
