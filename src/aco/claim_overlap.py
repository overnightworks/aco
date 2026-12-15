"""What a live claim holds, and where that meets other claims.

A claim's held paths are its stored scope plus the paths its branch changed
outside it, derived from the branch at each read and never stored. Claim,
start, adopt and status judge overlap over the held paths; `brief` reads the
same tip and changed paths through `lane_change`. `status` and `brief` name the lane-shared
allowance the same way, through `lane_shared_line` and `lane_shared_json`."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from . import body, checkout, claim_names, protocol, refusal_text
from .session import (
    LaneSharedReading,
    LaneSharedUnavailable,
    RunContext,
    trunk_lane_shared_reading,
    uncovered_paths,
)


@dataclass(frozen=True)
class LaneChange:
    """A branch's tip, `None` when it resolves neither locally nor as
    `origin/<branch>`, and the paths it changed since its merge base with the
    trunk (none without a tip)."""

    tip: str | None
    paths: tuple[str, ...]


def lane_change(branch: str, *, trunk: str, directory: Path) -> LaneChange:
    """`branch`'s tip -- local first, then `origin/` -- and its changed paths in
    `directory`. A git failure that keeps either read from answering raises
    `ClaimError` with git's detail instead of reading as an absent branch."""
    for ref in (branch, f"origin/{branch}"):
        tip = checkout.resolved_commit(ref, directory=directory)
        if tip is not None:
            return LaneChange(
                tip, checkout.lane_changed_paths(tip, trunk=trunk, directory=directory)
            )
    return LaneChange(None, ())


@dataclass(frozen=True)
class HeldClaims:
    """Each live claim's held paths by claim id, and the git detail of every
    claim whose branch could not be read, which holds its scope alone."""

    paths: Mapping[str, tuple[str, ...]]
    unread: Mapping[str, str]

    @classmethod
    def of_scopes(cls, claims: tuple[protocol.ActiveClaim, ...]) -> HeldClaims:
        return cls({claim.claim_id: claim.scope for claim in claims}, {})

    def widen(self, claim: protocol.ActiveClaim) -> protocol.ActiveClaim:
        """`claim` with its held paths as its scope, for the overlap deciders."""
        return replace(claim, scope=self.paths.get(claim.claim_id, claim.scope))

    def widened(self, claims: tuple[protocol.ActiveClaim, ...]) -> tuple[protocol.ActiveClaim, ...]:
        return tuple(self.widen(claim) for claim in claims)


def held_claims(
    claims: tuple[protocol.ActiveClaim, ...],
    *,
    trunk: str,
    directory: Path,
    lane_shared: Callable[[], LaneSharedReading],
) -> HeldClaims:
    """Every claim's held paths: its stored scope plus the changed paths the
    claim and the trunk's lane-shared entries leave uncovered (LAND-88). The
    `lane_shared` reader runs at most once, and only for a changed path outside
    its own claim's scope."""
    reading = cache(lane_shared)
    paths: dict[str, tuple[str, ...]] = {}
    unread: dict[str, str] = {}
    for claim in claims:
        try:
            changed = lane_change(claim.branch, trunk=trunk, directory=directory).paths
        except protocol.ClaimError as error:
            unread[claim.claim_id] = str(error)
            paths[claim.claim_id] = claim.scope
            continue
        outside = uncovered_paths(claim.scope, changed, reading)
        paths[claim.claim_id] = tuple(sorted({*claim.scope, *outside}))
    return HeldClaims(paths, unread)


def unread_branch_warning(claim: protocol.ActiveClaim, detail: str, storage: body.Storage) -> str:
    return (
        f"WARNING: {claim_names.claim_subject(claim, storage)}'s branch is unread, "
        f"so it overlaps on its scope alone: {protocol.terminal_text(detail)}"
    )


def _unread_trunk_warning(detail: str) -> str:
    return (
        "WARNING: the trunk is unread, so every claim overlaps on its scope alone: "
        f"{protocol.terminal_text(detail)}"
    )


@dataclass(frozen=True)
class ClaimOverlap:
    """The report-time overlap of one claim: the `WARNING:` lines to print, the
    stored records of the peers meeting its held paths, and every claim's
    held paths for naming where they meet."""

    warnings: tuple[str, ...]
    touches: tuple[protocol.ActiveClaim, ...]
    own_held: tuple[str, ...]
    held: HeldClaims


def overlap_with(
    claimed: protocol.ActiveClaim,
    live: tuple[protocol.ActiveClaim, ...],
    context: RunContext,
    lane_shared: Callable[[], LaneSharedReading],
) -> ClaimOverlap:
    """The overlap of `claimed` with the `live` claims over the trunk's
    `lane_shared` entries. It never raises: a trunk or lane-shared configuration
    that cannot be read leaves every claim on its scope alone beside one warning."""
    storage = context.config.storage
    try:
        held = held_claims(
            live, trunk=context.trunk_ref, directory=context.toplevel, lane_shared=lane_shared
        )
        warnings = tuple(
            unread_branch_warning(claim, held.unread[claim.claim_id], storage)
            for claim in live
            if claim.claim_id in held.unread
        )
    except protocol.ClaimError as error:
        held = HeldClaims.of_scopes(live)
        warnings = (_unread_trunk_warning(str(error)),)
    meeting = {
        peer.claim_id
        for peer in protocol.conflicting_claims(held.widened(live), held.widen(claimed))
    }
    return ClaimOverlap(
        warnings,
        tuple(claim for claim in live if claim.claim_id in meeting),
        held.widen(claimed).scope,
        held,
    )


def claim_overlap(
    claimed: protocol.ActiveClaim, live: tuple[protocol.ActiveClaim, ...], context: RunContext
) -> ClaimOverlap:
    """The overlap `claim`, `start` and `adopt` report after their write."""
    return overlap_with(
        claimed,
        live,
        context,
        lambda: trunk_lane_shared_reading(context.configured_canonical_remote, context.toplevel),
    )


def named_paths(paths: Iterable[str]) -> str:
    """`paths` as the first three names and a count of the rest, each name escaped
    and cut to 40 characters (LAND-77, CLAIM-34)."""
    return protocol.named_with_overflow_count(
        tuple(refusal_text.truncated_display_name(protocol.terminal_text(path)) for path in paths)
    )


def _touch_line(overlap: ClaimOverlap, claim: protocol.ActiveClaim, storage: body.Storage) -> str:
    """One overlapping claim, named with the paths where its held paths meet
    the claimant's -- the fact a claimant needs to know they hold both at once,
    not only the other item's name. Each path is escaped but never cut."""
    paths = protocol.named_with_overflow_count(
        tuple(
            protocol.terminal_text(path)
            for path in protocol.scope_overlap_paths(
                overlap.own_held, overlap.held.paths[claim.claim_id]
            )
        )
    )
    return f"{claim_names.claim_subject(claim, storage)} on {paths}"


def _overlap_summary(overlap: ClaimOverlap, storage: body.Storage) -> str:
    touches = ", ".join(_touch_line(overlap, claim, storage) for claim in overlap.touches)
    return f"overlaps {touches}" if touches else "overlaps no other open claims"


def claim_cost_line(
    covered_file_count: int,
    versioned_file_count: int,
    overlap: ClaimOverlap,
    storage: body.Storage,
) -> str:
    percent = (
        0 if versioned_file_count == 0 else round(100 * covered_file_count / versioned_file_count)
    )
    summary = _overlap_summary(overlap, storage)
    return f"{covered_file_count} of {versioned_file_count} versioned files ({percent}%); {summary}"


def landing_notes(
    claimed: protocol.ActiveClaim,
    uncovered: tuple[str, ...],
    peers: tuple[protocol.ActiveClaim, ...],
    context: RunContext,
    lane_shared: Callable[[], LaneSharedReading],
) -> tuple[str, ...]:
    """The lines a landing prints beside its acceptance: the `uncovered` paths,
    then the `WARNING:` lines of a trunk or branch that could not be read, then
    the `peers` whose held paths meet `claimed`'s scope, which holds the paths
    the landing counts (LAND-87, LAND-98..100). With no peer no branch or trunk
    is read."""
    lines = [f"uncovered: {named_paths(uncovered)}"] if uncovered else []
    if peers:
        overlap = overlap_with(claimed, peers, context, lane_shared)
        lines.extend(overlap.warnings)
        if overlap.touches:
            lines.append(_overlap_summary(overlap, context.config.storage))
    return tuple(lines)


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
