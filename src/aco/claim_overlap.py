"""What a live claim holds, and where that meets other claims.

A claim's held paths are its stored scope plus the paths its branch changed
outside it, derived from the branch at each read and never stored. Claim,
start, adopt and status judge overlap over the held paths; `brief` reads the
same tip and changed paths through `lane_change`."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from . import body, checkout, protocol, workboard
from .session import (
    LaneSharedReading,
    RunContext,
    paths_outside_claim,
    trunk_lane_shared_reading,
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
        outside = paths_outside_claim(claim.scope, (), changed)
        if outside:
            outside = paths_outside_claim(claim.scope, reading(), outside)
        paths[claim.claim_id] = tuple(sorted({*claim.scope, *outside}))
    return HeldClaims(paths, unread)


def unread_branch_warning(claim: protocol.ActiveClaim, detail: str, storage: body.Storage) -> str:
    return (
        f"WARNING: {workboard.claim_subject(claim, storage)}'s branch is unread, "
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


def claim_overlap(
    claimed: protocol.ActiveClaim, live: tuple[protocol.ActiveClaim, ...], context: RunContext
) -> ClaimOverlap:
    """The overlap `claim`, `start` and `adopt` report after their write. It
    never raises: a trunk or lane-shared configuration that cannot be read
    leaves every claim on its scope alone beside one warning."""
    storage = context.config.storage
    try:
        held = held_claims(
            live,
            trunk=context.trunk_ref,
            directory=context.toplevel,
            lane_shared=lambda: trunk_lane_shared_reading(
                context.configured_canonical_remote, context.toplevel
            ),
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


def _touch_line(overlap: ClaimOverlap, claim: protocol.ActiveClaim, storage: body.Storage) -> str:
    """One overlapping claim, named with the paths where its held paths meet
    the claimant's -- the fact a claimant needs to know they hold both at once,
    not only the other item's name."""
    paths = protocol.named_with_overflow_count(
        protocol.scope_overlap_paths(overlap.own_held, overlap.held.paths[claim.claim_id])
    )
    return f"{workboard.claim_subject(claim, storage)} on {paths}"


def claim_cost_line(
    covered_file_count: int,
    versioned_file_count: int,
    overlap: ClaimOverlap,
    storage: body.Storage,
) -> str:
    percent = (
        0 if versioned_file_count == 0 else round(100 * covered_file_count / versioned_file_count)
    )
    touches = ", ".join(_touch_line(overlap, claim, storage) for claim in overlap.touches)
    summary = f"overlaps {touches}" if touches else "overlaps no other open claims"
    return f"{covered_file_count} of {versioned_file_count} versioned files ({percent}%); {summary}"
