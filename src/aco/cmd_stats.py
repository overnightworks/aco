"""The `stats` command (`docs/specs/stats.spec.md`)."""
# ruff: noqa: T201 - the stats command writes its result lines to stdout

import argparse
from collections.abc import Mapping
from enum import StrEnum

from . import lane_measure, lane_record, protocol, report, store, usage
from .lane_measure import ChoiceFigures, Figure, RiskBlock, SideStats, StageChoices, StageTotal
from .lane_record import FindingStage, LaneOutcome
from .routing_line import RoutingStage
from .session import RunContext

_DESCRIPTION = (
    "Compare two groups of lanes by the records their releases left on refs/aco/state, "
    "read-only. A group is FROM..TO (YYYY-MM-DD days, both inclusive, a day being a UTC "
    "calendar day of the release commit's date) or tag:NAME (the lane's experiment tag)."
)
_REPO_MESSAGE = "aco stats reads this checkout's own state ref; --repo does not apply to it"
_SIDE_NAMES = ("A", "B")
_UNKNOWN = "unknown"
_NO_RISK = "(none)"
_STAGE_INDENT = "  "
_RISK_INDENT = "    "
_NO_FIGURE = "—"
_LANE_JUDGED = tuple(
    stage for stage, rule in lane_measure.CHOICE_RULES.items() if rule.finder is None
)
"""The routed stages whose choice every finding stage judges: `build` and `fix`."""
_ROUTED_FINDERS = {
    rule.finder: stage
    for stage, rule in lane_measure.CHOICE_RULES.items()
    if rule.finder is not None
}
"""The routed stage whose choice a finding stage runs on."""


class _StatsReason(StrEnum):
    """`aco stats`' own `--json` `reason` vocabulary (`docs/specs/stats.spec.md`): `compared` the
    only success, `invalid_usage` `--repo`, `unavailable` a state ref git cannot read. A group
    that is neither a range nor a tag is refused by the parser as `invalid_usage`."""

    COMPARED = "compared"
    INVALID_USAGE = "invalid_usage"
    UNAVAILABLE = "unavailable"


def _figure_json(figure: Figure) -> dict[str, object]:
    return {"median": figure.median, "n": figure.n, "unknown": figure.unknown}


def _stage_json(choices: StageChoices) -> dict[str, object]:
    return {"choices": dict(choices.counts), "unknown": choices.unknown}


def _outcomes_json(outcomes: Mapping[LaneOutcome, int]) -> dict[str, int]:
    return {outcome.value: count for outcome, count in outcomes.items()}


def _total_json(total: StageTotal) -> dict[str, object]:
    return {"total": total.total, "n": total.n, "unknown": total.unknown}


def _optional_total_json(total: StageTotal | None) -> dict[str, object] | None:
    return None if total is None else _total_json(total)


def _choice_json(figures: ChoiceFigures) -> dict[str, object]:
    return {
        "lanes": figures.lanes,
        "fix_rounds": _total_json(figures.fix_rounds),
        "misses": _total_json(figures.misses),
        "lanes_with_miss": _optional_total_json(figures.lanes_with_miss),
        "lanes_with_miss_not_ci": _optional_total_json(figures.lanes_with_miss_not_ci),
        "blocking": _total_json(figures.blocking),
        "leak": _optional_total_json(figures.leak),
    }


def _choices_json(block: RiskBlock, routed: RoutingStage) -> dict[str, object]:
    return {choice: _choice_json(chosen) for choice, chosen in block.by_choice[routed].items()}


def _stage_figures_json(block: RiskBlock, stage: FindingStage) -> dict[str, object]:
    figures = block.stages[stage]
    routed = _ROUTED_FINDERS.get(stage)
    return {
        "fix_rounds": _total_json(figures.fix_rounds),
        "misses": _total_json(figures.misses),
        "by_choice": None if routed is None else _choices_json(block, routed),
    }


def _risk_json(block: RiskBlock) -> dict[str, object]:
    return {
        "risk": block.risk,
        "lanes": block.lanes,
        "outcomes": _outcomes_json(block.outcomes),
        "by_choice": {stage.value: _choices_json(block, stage) for stage in _LANE_JUDGED},
        "stages": {stage.value: _stage_figures_json(block, stage) for stage in block.stages},
        "lanes_with_miss": _total_json(block.lanes_with_miss),
        "lanes_with_miss_not_ci": _total_json(block.lanes_with_miss_not_ci),
        "sample": _stage_json(block.sample),
        "leak": None if block.leak is None else _total_json(block.leak),
        "recuts": _total_json(block.recuts),
    }


def _side_json(side: SideStats) -> dict[str, object]:
    return {
        "group": str(side.group),
        "lanes": side.lanes,
        "outcomes": _outcomes_json(side.outcomes),
        "figures": {name.value: _figure_json(figure) for name, figure in side.figures.items()},
        "stages": {stage.value: _stage_json(choices) for stage, choices in side.stages.items()},
        "risks": [_risk_json(block) for block in side.risks],
    }


def _figure_text(name: str, figure: Figure) -> str:
    median = _UNKNOWN if figure.median is None else figure.median
    return f"{_STAGE_INDENT}{name}: median {median}, n {figure.n}, unknown {figure.unknown}"


def _ranked(counts: Mapping[str, int]) -> list[tuple[str, int]]:
    """The choices by their lane count, most first, ties by name."""
    return sorted(counts.items(), key=lambda choice: (-choice[1], choice[0]))


def _stage_text(name: str, choices: StageChoices, indent: str) -> str:
    counted = [f"{choice} {count}" for choice, count in _ranked(choices.counts)]
    return f"{indent}{name}: {', '.join([*counted, f'{_UNKNOWN} {choices.unknown}'])}"


def _lanes_text(lanes: int, outcomes: Mapping[LaneOutcome, int]) -> str:
    counted = ", ".join(f"{outcome.value} {count}" for outcome, count in outcomes.items())
    return f"lanes {lanes} ({counted})"


def _total_text(name: str, total: StageTotal | None) -> str:
    if total is None:
        return f"{_RISK_INDENT}{name}: {_NO_FIGURE}"
    shown = _UNKNOWN if total.total is None else total.total
    return f"{_RISK_INDENT}{name}: total {shown}, n {total.n}, unknown {total.unknown}"


def _choices_text(block: RiskBlock, stage: RoutingStage) -> list[str]:
    chosen = block.by_choice[stage]
    lanes = StageChoices(
        {choice: figures.lanes for choice, figures in chosen.items()},
        block.lanes - sum(figures.lanes for figures in chosen.values()),
    )
    lines = [_stage_text(f"lanes_{stage.value}", lanes, _RISK_INDENT)]
    for choice, _ in _ranked(lanes.counts):
        figures = chosen[choice]
        for name, total in (
            ("fix_rounds", figures.fix_rounds),
            ("misses", figures.misses),
            ("lanes_with_miss", figures.lanes_with_miss),
            ("lanes_with_miss_not_ci", figures.lanes_with_miss_not_ci),
            ("blocking", figures.blocking),
            ("leak", figures.leak),
        ):
            lines.append(_total_text(f"{name}_{stage.value} {choice}", total))
    return lines


def _risk_text(block: RiskBlock) -> list[str]:
    lines = [
        f"{_STAGE_INDENT}risk {_NO_RISK if block.risk is None else block.risk}: "
        f"{_lanes_text(block.lanes, block.outcomes)}"
    ]
    for routed in _LANE_JUDGED:
        lines.extend(_choices_text(block, routed))
    for stage, figures in block.stages.items():
        lines.extend(
            (
                _total_text(f"fix_rounds_{stage.value}", figures.fix_rounds),
                _total_text(f"misses_{stage.value}", figures.misses),
            )
        )
        if stage in _ROUTED_FINDERS:
            lines.extend(_choices_text(block, _ROUTED_FINDERS[stage]))
    lines.extend(
        (
            _total_text("lanes_with_miss", block.lanes_with_miss),
            _total_text("lanes_with_miss_not_ci", block.lanes_with_miss_not_ci),
            _stage_text("sample", block.sample, _RISK_INDENT),
            _total_text("leak", block.leak),
            _total_text("recuts", block.recuts),
        )
    )
    return lines


def _side_text(name: str, side: SideStats) -> list[str]:
    return [
        f"{name} {side.group}: {_lanes_text(side.lanes, side.outcomes)}",
        *(_figure_text(figure.value, side.figures[figure]) for figure in side.figures),
        *(
            _stage_text(stage.value, choices, _STAGE_INDENT)
            for stage, choices in side.stages.items()
        ),
        *(line for block in side.risks for line in _risk_text(block)),
    ]


def add_parser(commands: usage.Subcommands, name: str) -> None:
    stats = commands.add_parser(name, help=_DESCRIPTION, description=_DESCRIPTION)
    for side in _SIDE_NAMES:
        stats.add_argument(
            side,
            type=lane_measure.parse_group,
            metavar=f"{side}_GROUP",
            help=(
                "FROM..TO as YYYY-MM-DD days, both inclusive, each a UTC calendar day, "
                f"or tag:NAME where NAME is {lane_measure.TAG_GRAMMAR}"
            ),
        )
    report.add_json_flag(stats)


def run(parsed: argparse.Namespace, context: RunContext) -> int:
    as_json = parsed.json
    if parsed.repo is not None:
        return report.refuse(_StatsReason.INVALID_USAGE, _REPO_MESSAGE, as_json=as_json)
    try:
        observed = store.peek_state(
            worktree=context.toplevel, remote=context.configured_canonical_remote
        )
        lanes = lane_record.recorded_lanes(context.toplevel, observed.tip)
    except protocol.ClaimError as error:
        return report.refuse(_StatsReason.UNAVAILABLE, error, as_json=as_json)
    sides = [lane_measure.measure(getattr(parsed, name), lanes) for name in _SIDE_NAMES]
    if as_json:
        report.emit_json(
            True,
            _StatsReason.COMPARED,
            **{
                name.lower(): _side_json(side)
                for name, side in zip(_SIDE_NAMES, sides, strict=True)
            },
        )
        return 0
    for name, side in zip(_SIDE_NAMES, sides, strict=True):
        print("\n".join(_side_text(name, side)))
    return 0
