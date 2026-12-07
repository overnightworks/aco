"""The `brief` command (`docs/specs/brief.spec.md`)."""

import argparse
import tomllib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import cast

from . import (
    board_config,
    checkout,
    claim_json,
    claim_overlap,
    cmd_status,
    expectations,
    forge,
    protocol,
    report,
    state_history,
    terminal,
    workboard,
)
from .body import Storage
from .session import (
    LaneSharedReading,
    RepoMeaninglessUnderStateRefError,
    RunContext,
    trunk_lane_shared_reading,
)

# The repository-owned rules a lane step's dispatch brief prints:
# a repository would otherwise carry these ~25 lines by hand in every
# dispatch, pasted fresh each time. `.aco/brief.toml` gives it one
# tracked owner instead, read only when `aco brief --step` asks for it.
BRIEF_CONFIG_PATH = Path(".aco/brief.toml")


class BriefStep(StrEnum):
    """The four lane steps a dispatch brief can print rules and checks for --
    `aco brief --step`'s own choices, and `.aco/brief.toml`'s four section names."""

    BUILD = "build"
    REVIEW = "review"
    FIX = "fix"
    LAND = "land"


@dataclass(frozen=True)
class BriefStepRules:
    """One `.aco/brief.toml` section's own content: the repository's
    conduct sentences for this step (`rules`) and the exact commands that
    verify it (`checks`). Either list is empty, never absent, when the
    section names none -- a step no repository has opinions about yet is not
    a parse defect."""

    rules: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()


@dataclass(frozen=True)
class BriefConfig:
    """`.aco/brief.toml`'s own four sections, one `BriefStepRules`
    each -- the file `load_brief_config` reads and `for_step` indexes by the
    same `BriefStep` `aco brief --step` accepts."""

    build: BriefStepRules = field(default_factory=BriefStepRules)
    review: BriefStepRules = field(default_factory=BriefStepRules)
    fix: BriefStepRules = field(default_factory=BriefStepRules)
    land: BriefStepRules = field(default_factory=BriefStepRules)

    def for_step(self, step: BriefStep) -> BriefStepRules:
        return {
            BriefStep.BUILD: self.build,
            BriefStep.REVIEW: self.review,
            BriefStep.FIX: self.fix,
            BriefStep.LAND: self.land,
        }[step]


# Every top-level section `.aco/brief.toml` defines; anything else is
# a typo, refused by name the same way `_refuse_unknown_config_keys` refuses
# one in `board.toml`.
BRIEF_CONFIG_STEPS = frozenset(step.value for step in BriefStep)
# The only two keys a `[build]`/`[review]`/`[fix]`/`[land]` table may carry.
BRIEF_STEP_KEYS = frozenset({"rules", "checks"})


def _validated_brief_string_list(
    raw: dict[str, object], path: Path, section: str, key: str
) -> tuple[str, ...]:
    values = raw.get(key)
    if values is None:
        return ()
    if not isinstance(values, list) or not all(
        isinstance(value, str) and value.strip() == value and value for value in values
    ):
        raise protocol.ClaimError(
            f"brief configuration {path} [{section}] {key} must be a list of non-empty strings"
        )
    return tuple(values)


def _validated_brief_step_rules(
    raw: dict[str, object], path: Path, step: BriefStep
) -> BriefStepRules:
    section = step.value
    section_raw = raw.get(section)
    if section_raw is None:
        return BriefStepRules()
    if not isinstance(section_raw, dict):
        raise protocol.ClaimError(f"brief configuration {path} [{section}] must be a table")
    unknown = sorted(set(section_raw) - BRIEF_STEP_KEYS)
    if unknown:
        named = protocol.terminal_text(", ".join(unknown))
        raise protocol.ClaimError(f"brief configuration {path} [{section}] has unknown key {named}")
    return BriefStepRules(
        rules=_validated_brief_string_list(section_raw, path, section, "rules"),
        checks=_validated_brief_string_list(section_raw, path, section, "checks"),
    )


def _refuse_unknown_brief_config_keys(raw: dict[str, object], path: Path) -> None:
    unknown = sorted(set(raw) - BRIEF_CONFIG_STEPS)
    if unknown:
        named = protocol.terminal_text(", ".join(unknown))
        raise protocol.ClaimError(f"brief configuration {path} has unknown top-level key {named}")


def load_brief_config(path: Path = BRIEF_CONFIG_PATH) -> BriefConfig | None:
    """The repository's own `.aco/brief.toml`, or `None`
    when it does not exist at `path` at all. Unlike `load_config`, absence
    is not a default to fall back on: `aco brief --step` refuses on it, so
    an agent asking for rules that were never written learns that instead
    of silently seeing none. Plain `aco brief` never calls this at all."""
    if not path.exists():
        return None
    try:
        with path.open("rb") as stream:
            raw = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise protocol.ClaimError(f"cannot read brief configuration {path}: {error}") from error
    _refuse_unknown_brief_config_keys(raw, path)
    return BriefConfig(
        build=_validated_brief_step_rules(raw, path, BriefStep.BUILD),
        review=_validated_brief_step_rules(raw, path, BriefStep.REVIEW),
        fix=_validated_brief_step_rules(raw, path, BriefStep.FIX),
        land=_validated_brief_step_rules(raw, path, BriefStep.LAND),
    )


def _brief_claim(
    claims: tuple[protocol.ActiveClaim, ...], item: int
) -> protocol.ActiveClaim | None:
    """This item's own live claim -- one exclusive build claim per issue
    before the first edit (README), so at most one is ever live; the first
    match is it. `None` when the item carries no live claim at all."""
    for claim in claims:
        if isinstance(claim.identity, protocol.IssueIdentity) and claim.identity.issue == item:
            return claim
    return None


@dataclass(frozen=True)
class _BriefClaim:
    """`brief`'s own live-claim reading: the claim paired with the one age it
    needs -- never every live claim's age like `board_read.claim_ages`, so a lineage
    break in an unrelated claim can never stop this item's brief."""

    claim: protocol.ActiveClaim
    opened_at: datetime


def _brief_live_claim(worktree: Path, state: protocol.ClaimState, item: int) -> _BriefClaim | None:
    claim = _brief_claim(tuple(state.claims.values()), item)
    if claim is None:
        return None
    # A live claim cannot exist without the ref it was read from.
    tip = cast(protocol.ObjectId, state.tip)
    opened_at = state_history.claim_ages(worktree=worktree, tip=tip, claims=(claim,))[
        claim.claim_id
    ]
    return _BriefClaim(claim, opened_at)


def _print_brief_claim(
    claim: protocol.ActiveClaim,
    opened_at: datetime,
    observed_at: datetime,
    lane_shared: LaneSharedReading,
) -> None:
    terminal.say(
        f"{claim_json.claim_holder(claim)} branch={protocol.terminal_text(claim.branch)} "
        f"base={claim.base}"
        f"{workboard.claim_age_suffix(opened_at, observed_at)}"
    )
    for path in claim.scope:
        terminal.say(f"  {path}")
    if claim.whole_reason is not None:
        terminal.say(f"  whole: {protocol.terminal_text(claim.whole_reason)}")
    shared = cmd_status.lane_shared_line(lane_shared)
    if shared is not None:
        terminal.say(f"  {shared}")


def _print_brief_step_rules(step_rules: BriefStepRules) -> None:
    """`RULES` and `CHECKS`: two more sections after the four
    `_print_brief` always prints, only under `--step` -- the repository's own
    `.aco/brief.toml` entries for that lane step, one per line,
    each as `protocol.terminal_text` shows it so no entry can break into a forged
    line or section."""
    terminal.say()
    terminal.say("RULES")
    for rule in step_rules.rules:
        terminal.say(protocol.terminal_text(rule))
    terminal.say()
    terminal.say("CHECKS")
    for check in step_rules.checks:
        terminal.say(protocol.terminal_text(check))


@dataclass(frozen=True)
class _BriefComposition:
    """One `aco brief`'s full composed reads: the four sections
    `_print_brief` always prints, plus, only under `--step`, the repository's
    own rules and checks -- gathered once so the text and `--json` renderers
    print the same reads with no chance to drift apart."""

    body: str
    live: _BriefClaim | None
    observed_at: datetime
    tip: str | None
    touched: tuple[str, ...]
    touched_surfaces: tuple[str, ...]
    step_rules: BriefStepRules | None
    lane_shared: LaneSharedReading


def _print_brief(composition: _BriefComposition, storage: Storage) -> None:
    terminal.say(
        protocol.terminal_block(expectations.briefed_body(composition.body, storage=storage))
    )
    terminal.say()
    terminal.say("CLAIM")
    if composition.live is None:
        terminal.say("no active claim")
    else:
        _print_brief_claim(
            composition.live.claim,
            composition.live.opened_at,
            composition.observed_at,
            composition.lane_shared,
        )
    terminal.say()
    terminal.say("TIP")
    if composition.live is not None:
        terminal.say(composition.tip if composition.tip is not None else "branch not found")
    terminal.say()
    terminal.say("TOUCHED")
    for path in composition.touched:
        terminal.say(path)
    if composition.step_rules is not None:
        _print_brief_step_rules(composition.step_rules)


class _BriefReason(StrEnum):
    """`aco brief`'s own `--json` `reason` vocabulary (`docs/specs/brief.spec.md`):
    `composed` the only success. `invalid_item` names no
    reachable refusal today -- brief never refuses for an item nothing
    carries (BRIEF-08's own Never clause) -- so it stays out until a future
    slice gives it a caller."""

    COMPOSED = "composed"
    INVALID_USAGE = "invalid_usage"
    UNAVAILABLE = "unavailable"


def _brief_claim_json(
    live: _BriefClaim, observed_at: datetime, lane_shared: LaneSharedReading
) -> dict[str, object]:
    claim = live.claim
    return {
        "agent": claim.agent,
        "role": claim.role,
        "branch": claim.branch,
        "base": claim.base,
        "scope": list(claim.scope),
        "whole": claim.whole_reason,
        "age": workboard.claim_age_fields(live.opened_at, observed_at)[0],
        **cmd_status.lane_shared_json(lane_shared),
    }


def _touched_surfaces(touched: tuple[str, ...], surface_paths: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        path
        for path in touched
        if any(board_config.repository_path_entry_covers(entry, path) for entry in surface_paths)
    )


def _brief_json(composition: _BriefComposition) -> int:
    live = composition.live
    payload: dict[str, object] = {
        "body": composition.body,
        "claim": None
        if live is None
        else _brief_claim_json(live, composition.observed_at, composition.lane_shared),
        "tip": composition.tip,
        "touched": list(composition.touched),
        "touched_surfaces": list(composition.touched_surfaces),
    }
    step_rules = composition.step_rules
    if step_rules is not None:
        payload["rules"] = list(step_rules.rules)
        payload["checks"] = list(step_rules.checks)
    report.emit_json(True, _BriefReason.COMPOSED, **payload)
    return 0


def _brief_config(toplevel: Path) -> BriefConfig | None:
    """`.aco/brief.toml`'s own content, read only when the file is
    actually tracked by git -- the same tracked-file
    requirement `session.board_config` enforces for `board.toml`'s storage pin, so
    an ignored or not-yet-added file never quietly answers for the
    repository. `None` either when it is untracked or when `load_brief_config`
    finds no such file at all."""
    if not checkout.path_is_tracked(BRIEF_CONFIG_PATH.as_posix(), directory=toplevel):
        return None
    return load_brief_config(toplevel / BRIEF_CONFIG_PATH)


def _brief_step_rules_or_refusal(step: str | None, context: RunContext) -> BriefStepRules | None:
    """`--step`'s own rules and checks, or `None` when the brief carries no
    `--step` at all -- the one branch that must stay untouched by
    `.aco/brief.toml`'s presence or content (BRIEF-16)."""
    if step is None:
        return None
    config = _brief_config(context.toplevel)
    if config is None:
        raise protocol.ClaimError(f"no {BRIEF_CONFIG_PATH} in the repository")
    return config.for_step(BriefStep(step))


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    """Compose one item's own reads into the one dispatch brief a lane step's
    body otherwise gets assembled from by hand (AGENTS.md "the next brief
    names the body, the lane tip ... and the commands"): the item's body from
    the forge, its live claim from the store, the claim branch's current tip,
    and the files the lane itself changes since its merge base with trunk.
    Never a new data source, and never a write. Every refusal on this path --
    BRIEF-07, BRIEF-09's PIN-04/PIN-05, BRIEF-15, BRIEF-18's lane-tip read and
    trunk diff, BRIEF-20's trunk read, and the item read itself, which is a
    forge call like any other -- reports through `report.refuse` under
    this command's own vocabulary, except a forge it could not reach, which
    carries the shared `unreachable` (`docs/specs/output.spec.md`)."""
    as_json = parsed.json
    try:
        return _brief_report(parsed, context)
    except RepoMeaninglessUnderStateRefError as error:
        return report.refuse(_BriefReason.INVALID_USAGE, error, as_json=as_json)
    except forge.ForgeTransientError as error:
        return report.refuse(report.ForgeReachReason.UNREACHABLE, error, as_json=as_json)
    except protocol.ClaimError as error:
        return report.refuse(_BriefReason.UNAVAILABLE, error, as_json=as_json)


def _brief_report(parsed: argparse.Namespace, context: RunContext) -> int:
    """`brief`'s own composition and printing, every refusal raised by name
    for `run` to report."""
    step_rules = _brief_step_rules_or_refusal(parsed.step, context)
    item = int(parsed.item)
    client = context.forge
    item_body = client.item_reference(item).body or ""
    live = _brief_live_claim(context.toplevel, context.observation, item)
    if live is None:
        tip: str | None = None
        touched: tuple[str, ...] = ()
    else:
        change = claim_overlap.lane_change(
            live.claim.branch, trunk=context.trunk_ref, directory=context.toplevel
        )
        tip, touched = change.tip, change.paths
    observed_at = datetime.now(UTC)
    composition = _BriefComposition(
        item_body,
        live,
        observed_at,
        tip,
        touched,
        _touched_surfaces(touched, context.config.surface_paths),
        step_rules,
        trunk_lane_shared_reading(context.configured_canonical_remote, context.toplevel),
    )
    if parsed.json:
        return _brief_json(composition)
    _print_brief(composition, context.config.storage)
    return 0
