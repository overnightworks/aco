"""The record a released lane leaves on its release commit (`docs/specs/lane-record.spec.md`).

The record is computed once, before the release commit is pushed. A figure that cannot be read
is unknown and has no trailer: no failure here refuses or delays a release."""

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import cast

from . import board_config, body, checkout, protocol
from .routing_line import (
    EXPERIMENT_TAG,
    RoutingLine,
    RoutingStage,
    parse_routing_line,
    stage_choice_fits,
)
from .session import LaneSharedReading, LaneSharedUnavailable, uncovered_paths

# The reader of the lane-shared entries a commit's board configuration names.
LaneSharedAt = Callable[[str], LaneSharedReading]


class LaneOutcome(StrEnum):
    LANDED = "landed"
    ABANDONED = "abandoned"


class LaneTrailerKey(StrEnum):
    OUTCOME = "lane_outcome"
    MERGE = "lane_merge"
    WALL_SECONDS = "lane_wall_seconds"
    FILES = "lane_files"
    ADDED = "lane_added"
    DELETED = "lane_deleted"
    UNCOVERED = "lane_uncovered"
    SIZE = "lane_size"
    BUILD = "lane_build"
    FIX = "lane_fix"
    REVIEW = "lane_review"
    TEST = "lane_test"
    GATE = "lane_gate"
    LAND = "lane_land"
    FIX_ROUNDS = "lane_fix_rounds"
    BLOCKING = "lane_blocking"
    EXPERIMENT = "lane_experiment"
    RISK = "lane_risk"
    FIX_ROUNDS_REVIEW = "lane_fix_rounds_review"
    FIX_ROUNDS_GATE = "lane_fix_rounds_gate"
    FIX_ROUNDS_CI = "lane_fix_rounds_ci"
    FIX_ROUNDS_TEST = "lane_fix_rounds_test"
    BLOCKING_REVIEW = "lane_blocking_review"
    BLOCKING_GATE = "lane_blocking_gate"
    BLOCKING_CI = "lane_blocking_ci"
    BLOCKING_TEST = "lane_blocking_test"
    MISSES_REVIEW = "lane_misses_review"
    MISSES_GATE = "lane_misses_gate"
    MISSES_CI = "lane_misses_ci"
    MISSES_TEST = "lane_misses_test"
    SAMPLE = "lane_sample"
    RECUT = "lane_recut"


class FindingStage(StrEnum):
    """The stages a blocking finding is counted under; a stand-in for the gate counts as `gate`."""

    REVIEW = "review"
    GATE = "gate"
    CI = "ci"
    TEST = "test"


class VerdictStage(StrEnum):
    REVIEW = "review"
    GATE = "gate"


class Verdict(StrEnum):
    APPROVE = "approve"
    REVISE = "revise"


class RiskClass(StrEnum):
    """The lane's risk class, the two values the contract names."""

    MATERIAL = "material"
    NORMAL = "normal"


class Sample(StrEnum):
    """Whether the lane's final gate ran as the sample: `taken` for the sample or the re-check an
    earlier run owed, `skipped` when the sampled look gave no verdict, `none` when none was due."""

    TAKEN = "taken"
    SKIPPED = "skipped"
    NONE = "none"


_RECUT_WORDS = MappingProxyType({True: "yes", False: "no"})


def _stage_key(stage: RoutingStage) -> LaneTrailerKey:
    return LaneTrailerKey(f"lane_{stage}")


_FIX_ROUNDS_KEYS = MappingProxyType(
    {
        FindingStage.REVIEW: LaneTrailerKey.FIX_ROUNDS_REVIEW,
        FindingStage.GATE: LaneTrailerKey.FIX_ROUNDS_GATE,
        FindingStage.CI: LaneTrailerKey.FIX_ROUNDS_CI,
        FindingStage.TEST: LaneTrailerKey.FIX_ROUNDS_TEST,
    }
)
_BLOCKING_KEYS = MappingProxyType(
    {
        FindingStage.REVIEW: LaneTrailerKey.BLOCKING_REVIEW,
        FindingStage.GATE: LaneTrailerKey.BLOCKING_GATE,
        FindingStage.CI: LaneTrailerKey.BLOCKING_CI,
        FindingStage.TEST: LaneTrailerKey.BLOCKING_TEST,
    }
)
_MISSES_KEYS = MappingProxyType(
    {
        FindingStage.REVIEW: LaneTrailerKey.MISSES_REVIEW,
        FindingStage.GATE: LaneTrailerKey.MISSES_GATE,
        FindingStage.CI: LaneTrailerKey.MISSES_CI,
        FindingStage.TEST: LaneTrailerKey.MISSES_TEST,
    }
)


@dataclass(frozen=True)
class StageCounts:
    """The fix rounds, blocking findings and misses of one finding stage; `None` is unknown."""

    fix_rounds: int | None
    blocking: int | None
    misses: int | None = None


@dataclass(frozen=True)
class JudgedVerdict:
    stage: VerdictStage
    verdict: Verdict
    sha: str


@dataclass(frozen=True)
class LaneFigures:
    """The figures of a whole lane, stated by a record file or computed from its stored runs by
    `lane_runs.lane_figures`: `None` is unknown, never zero; `stages` holds every routing stage."""

    stages: Mapping[RoutingStage, str | None]
    risk: RiskClass | None
    experiment: str | None
    counts: Mapping[FindingStage, StageCounts]
    verdicts: tuple[JudgedVerdict, ...]
    sample: Sample | None
    recut: bool | None

    def routing_line(self) -> RoutingLine:
        """The routing figures a release writes: the stage lines that are known, and the totals
        of the four per-stage counts, each unknown where a per-stage count is."""
        return RoutingLine(
            stages={stage: choice for stage, choice in self.stages.items() if choice is not None},
            fix_rounds=_summed(counts.fix_rounds for counts in self.counts.values()),
            blocking=_summed(counts.blocking for counts in self.counts.values()),
            experiment=self.experiment,
        )


UNKNOWN_FIGURES = LaneFigures(
    stages=MappingProxyType(dict.fromkeys(RoutingStage)),
    risk=None,
    experiment=None,
    counts=MappingProxyType(dict.fromkeys(FindingStage, StageCounts(None, None, None))),
    verdicts=(),
    sample=None,
    recut=None,
)


def _summed(counts: Iterable[int | None]) -> int | None:
    stated = list(counts)
    return None if None in stated else sum(cast(list[int], stated))


@dataclass(frozen=True)
class ProductionSize:
    files: int
    added: int
    deleted: int


@dataclass(frozen=True)
class LaneRecord:
    """What is known of one released lane; `None` is unknown, never zero."""

    outcome: LaneOutcome
    merge_commit: str | None = None
    wall_seconds: int | None = None
    size: ProductionSize | None = None
    item_size: body.Size | None = None
    routing: RoutingLine | None = None
    risk: str | None = None
    counts: Mapping[FindingStage, StageCounts] = MappingProxyType({})
    sample: Sample | None = None
    recut: bool | None = None
    uncovered: int | None = None

    def trailers(self) -> tuple[str, ...]:
        """The `key: value` lines of every known figure, in the spec's order."""
        figures: list[tuple[LaneTrailerKey, str | int | None]] = [
            (LaneTrailerKey.OUTCOME, self.outcome),
            (LaneTrailerKey.MERGE, self.merge_commit),
            (LaneTrailerKey.WALL_SECONDS, self.wall_seconds),
        ]
        if self.size is not None:
            figures += [
                (LaneTrailerKey.FILES, self.size.files),
                (LaneTrailerKey.ADDED, self.size.added),
                (LaneTrailerKey.DELETED, self.size.deleted),
            ]
        figures.append((LaneTrailerKey.UNCOVERED, self.uncovered))
        figures.append((LaneTrailerKey.SIZE, self.item_size))
        if self.routing is not None:
            figures += [
                (_stage_key(stage), self.routing.stages[stage])
                for stage in RoutingStage
                if stage in self.routing.stages
            ]
            figures += [
                (LaneTrailerKey.FIX_ROUNDS, self.routing.fix_rounds),
                (LaneTrailerKey.BLOCKING, self.routing.blocking),
                (LaneTrailerKey.EXPERIMENT, self.routing.experiment),
            ]
        figures.append((LaneTrailerKey.RISK, self.risk))
        figures += [
            (_FIX_ROUNDS_KEYS[stage], counts.fix_rounds) for stage, counts in self.counts.items()
        ]
        figures += [
            (_BLOCKING_KEYS[stage], counts.blocking) for stage, counts in self.counts.items()
        ]
        figures += [(_MISSES_KEYS[stage], counts.misses) for stage, counts in self.counts.items()]
        figures.append((LaneTrailerKey.SAMPLE, self.sample))
        figures.append(
            (LaneTrailerKey.RECUT, None if self.recut is None else _RECUT_WORDS[self.recut])
        )
        return tuple(f"{key}: {value}" for key, value in figures if value is not None)


@dataclass(frozen=True)
class ReleasedLane:
    """The release being recorded: `released_at` is Unix seconds, `merge_commit` the sha the
    forge or the trunk walk named for a landed lane, `state_tip` the state-ref tip the claim
    was read from, `item_size` the size class its work item declares, `figures` the routing
    figures the release states in place of a routing line: a record file's, or those computed
    from the lane's stored runs."""

    claim: protocol.ActiveClaim
    outcome: protocol.ReleaseOutcome
    merge_commit: str | None
    released_at: int
    state_tip: str | None
    item_size: body.Size | None = None
    figures: LaneFigures | None = None


def compute_record(
    toplevel: Path,
    config: board_config.BoardConfig,
    released: ReleasedLane,
    lane_shared: LaneSharedAt,
) -> LaneRecord:
    """The record of `released`, every figure read from the repository at `toplevel`; the routing
    figures come from the figures the release states, and from a routing line without them.
    `lane_shared` reads the entries a commit's board configuration names, for the paths the
    claim leaves uncovered."""
    measured = _measured_record(toplevel, config, released, lane_shared)
    stated = released.figures
    if stated is None:
        return measured
    return LaneRecord(
        measured.outcome,
        merge_commit=measured.merge_commit,
        wall_seconds=measured.wall_seconds,
        size=measured.size,
        item_size=measured.item_size,
        routing=stated.routing_line(),
        risk=stated.risk,
        counts=stated.counts,
        sample=stated.sample,
        recut=stated.recut,
        uncovered=measured.uncovered,
    )


def _measured_record(
    toplevel: Path,
    config: board_config.BoardConfig,
    released: ReleasedLane,
    lane_shared: LaneSharedAt,
) -> LaneRecord:
    opened = _unknown_if_unreadable(lambda: _claim_commit(toplevel, released))
    outcome, merge_commit = released.outcome, released.merge_commit
    if isinstance(outcome, protocol.AbandonedRelease):
        return LaneRecord(
            LaneOutcome.ABANDONED,
            wall_seconds=_seconds_between(opened, released.released_at),
            routing=_routing_in(outcome.explanation, released),
        )
    if merge_commit is None or protocol.COMMIT_PATTERN.fullmatch(merge_commit) is None:
        return LaneRecord(LaneOutcome.LANDED, item_size=released.item_size)
    merge = merge_commit
    landed = _unknown_if_unreadable(lambda: _read_commit(toplevel, merge))
    changes = _unknown_if_unreadable(lambda: _merge_changes(toplevel, merge))
    return LaneRecord(
        LaneOutcome.LANDED,
        merge_commit=merge,
        wall_seconds=None if landed is None else _seconds_between(opened, landed.timestamp),
        size=None if changes is None else _production_size(config, changes),
        item_size=released.item_size,
        routing=None if landed is None else _routing_in(landed.message, released),
        uncovered=None
        if changes is None
        else _unknown_if_unreadable(
            lambda: _uncovered_count(released.claim.scope, changes, lane_shared, f"{merge}^1")
        ),
    )


def _routing_in(text: str, released: ReleasedLane) -> RoutingLine | None:
    return parse_routing_line(text) if released.figures is None else None


def _unknown_if_unreadable[Figure](read: Callable[[], Figure]) -> Figure | None:
    try:
        return read()
    except protocol.ClaimError:
        return None


@dataclass(frozen=True)
class _Commit:
    timestamp: int
    message: str


def _read_commit(toplevel: Path, sha: str) -> _Commit:
    raw = checkout.git_output(
        ["log", "-1", "--format=%ct%n%B", sha, "--"], directory=toplevel, lossy=True
    )
    timestamp, _, message = raw.partition("\n")
    return _Commit(int(timestamp), message)


def _claim_commit(toplevel: Path, released: ReleasedLane) -> _Commit | None:
    """The state-ref commit that added the claim: the first one after its `opened_commit`, which
    is the tip that preceded it, so the idle time before the claim never counts."""
    if released.state_tip is None:
        return None
    since_opened = checkout.git_output(
        [
            "rev-list",
            "--first-parent",
            "--reverse",
            released.state_tip,
            f"^{released.claim.opened_commit}",
        ],
        directory=toplevel,
    )
    claim_commit = since_opened.partition("\n")[0]
    return _read_commit(toplevel, claim_commit) if claim_commit else None


def _seconds_between(start: _Commit | None, end: int) -> int | None:
    if start is None or end < start.timestamp:
        return None
    return end - start.timestamp


@dataclass(frozen=True)
class _Change:
    """One file of a merge's diff against its first parent; a renamed file names its old path."""

    added: str
    deleted: str
    path: str
    previous_path: str | None = None


def _merge_changes(toplevel: Path, merge: str) -> tuple[_Change, ...]:
    raw = checkout.git_output(
        ["diff", "--numstat", "--find-renames", "-z", f"{merge}^1", merge, "--"],
        directory=toplevel,
        lossy=True,
    )
    return tuple(_numstat_changes(raw))


def _production_size(
    config: board_config.BoardConfig, changes: tuple[_Change, ...]
) -> ProductionSize | None:
    if not config.production_paths:
        return None
    counted = [change for change in changes if _is_production(config, change.path)]
    return ProductionSize(
        files=len(counted),
        added=sum(_line_count(change.added) for change in counted),
        deleted=sum(_line_count(change.deleted) for change in counted),
    )


def _uncovered_count(
    scope: tuple[str, ...],
    changes: tuple[_Change, ...],
    lane_shared: LaneSharedAt,
    first_parent: str,
) -> int:
    """How many of the paths `changes` touch, a rename's two apart, the claim's `scope` and the
    lane-shared entries of `first_parent` leave uncovered (LANREC-112). A defective
    configuration raises, so the count is unknown (LANREC-113)."""

    def entries() -> LaneSharedReading:
        reading = lane_shared(first_parent)
        if isinstance(reading, LaneSharedUnavailable):
            raise protocol.ClaimError(reading.defect)
        return reading

    paths = {
        path
        for change in changes
        for path in (change.path, change.previous_path)
        if path is not None
    }
    return len(uncovered_paths(scope, paths, entries))


def _numstat_changes(raw: str) -> Iterator[_Change]:
    """Each file in `git diff --numstat -z`. A renamed file is one change, sized by its new
    path: git leaves its record's path empty and names the old and the new path in the two
    records that follow."""
    records = iter(raw.split("\0"))
    for record in records:
        if not record:
            continue
        added, deleted, path = record.split("\t", 2)
        if path:
            yield _Change(added, deleted, path)
        else:
            previous_path = next(records)
            yield _Change(added, deleted, next(records), previous_path)


def _is_production(config: board_config.BoardConfig, path: str) -> bool:
    return not config.covers_dependency_path(path) and any(
        board_config.repository_path_entry_covers(entry, path) for entry in config.production_paths
    )


def _line_count(numstat_field: str) -> int:
    """A binary file counts `-` lines in `git diff --numstat`: no lines measured."""
    return 0 if numstat_field == "-" else int(numstat_field)


@dataclass(frozen=True)
class RecordedLane:
    """One released lane as its release commit records it; `released_at` is the commit's
    committer date in Unix seconds, `issue` the work item its subject names, `None` for a lane
    released without one."""

    released_at: int
    record: LaneRecord
    issue: int | None = None


_WHOLE_NUMBER = re.compile(r"\d+", re.ASCII)
_RELEASE_SUBJECT = re.compile(r"release issue (?P<issue>[1-9]\d*)", re.ASCII)


def released_issue(subject: str) -> int | None:
    """The issue number a release transition's subject (`store.transition_subject`) names;
    `None` for a lane release and for any other transition."""
    named = _RELEASE_SUBJECT.fullmatch(subject)
    return None if named is None else int(named["issue"])


def recorded_lanes(toplevel: Path, state_tip: str | None) -> tuple[RecordedLane, ...]:
    """Every lane recorded on the first-parent history of `state_tip`, newest first. The keys are
    read by name from the commit messages: underscore keys are not git trailer tokens, so no
    git trailer tooling reads them."""
    if state_tip is None:
        return ()
    raw = checkout.git_output(
        ["log", "--first-parent", "-z", "--format=%ct%n%B", state_tip, "--"],
        directory=toplevel,
        lossy=True,
    )
    lanes: list[RecordedLane] = []
    for entry in filter(None, raw.split("\0")):
        committed_at, _, message = entry.partition("\n")
        record = parse_record(message)
        if record is not None:
            subject = message.partition("\n")[0]
            lanes.append(RecordedLane(int(committed_at), record, released_issue(subject)))
    return tuple(lanes)


def parse_record(message: str) -> LaneRecord | None:
    """The record `message` carries, or `None` when it carries no valid `lane_outcome`. A figure
    whose line is missing, repeated or malformed is unknown."""
    values = _trailer_values(message)
    outcome = values.get(LaneTrailerKey.OUTCOME, "")
    if outcome not in LaneOutcome:
        return None
    item_size = values.get(LaneTrailerKey.SIZE, "")
    return LaneRecord(
        outcome=LaneOutcome(outcome),
        merge_commit=values.get(LaneTrailerKey.MERGE),
        wall_seconds=_whole_number(values.get(LaneTrailerKey.WALL_SECONDS)),
        size=_recorded_size(values),
        item_size=body.Size(item_size) if item_size in body.Size else None,
        routing=_recorded_routing(values),
        risk=_recorded_risk(values),
        counts=_recorded_counts(values),
        sample=_recorded_sample(values),
        recut=_recorded_recut(values),
        uncovered=_whole_number(values.get(LaneTrailerKey.UNCOVERED)),
    )


def _trailer_values(message: str) -> Mapping[LaneTrailerKey, str]:
    """The value of each lane key that `message` states exactly once and well formed: a repeat
    makes the key ambiguous even when its separator or value is malformed."""
    stated: dict[LaneTrailerKey, list[str | None]] = {}
    for line in message.splitlines():
        key, colon, rest = line.partition(":")
        if colon and key in LaneTrailerKey:
            stated.setdefault(LaneTrailerKey(key), []).append(
                rest.removeprefix(" ") if rest.startswith(" ") else None
            )
    return {
        key: values[0]
        for key, values in stated.items()
        if len(values) == 1 and values[0] is not None
    }


def _whole_number(text: str | None) -> int | None:
    return int(text) if text is not None and _WHOLE_NUMBER.fullmatch(text) else None


def _recorded_size(values: Mapping[LaneTrailerKey, str]) -> ProductionSize | None:
    files, added, deleted = (
        _whole_number(values.get(key))
        for key in (LaneTrailerKey.FILES, LaneTrailerKey.ADDED, LaneTrailerKey.DELETED)
    )
    if files is None or added is None or deleted is None:
        return None
    return ProductionSize(files, added, deleted)


def _recorded_routing(values: Mapping[LaneTrailerKey, str]) -> RoutingLine:
    stages = {
        stage: values[_stage_key(stage)]
        for stage in RoutingStage
        if stage_choice_fits(stage, values.get(_stage_key(stage), ""))
    }
    return RoutingLine(
        stages=MappingProxyType(stages),
        fix_rounds=_whole_number(values.get(LaneTrailerKey.FIX_ROUNDS)),
        blocking=_whole_number(values.get(LaneTrailerKey.BLOCKING)),
        experiment=values.get(LaneTrailerKey.EXPERIMENT),
    )


def _recorded_risk(values: Mapping[LaneTrailerKey, str]) -> str | None:
    risk = values.get(LaneTrailerKey.RISK, "")
    return risk if EXPERIMENT_TAG.fullmatch(risk) else None


def _recorded_sample(values: Mapping[LaneTrailerKey, str]) -> Sample | None:
    sample = values.get(LaneTrailerKey.SAMPLE, "")
    return Sample(sample) if sample in Sample else None


def _recorded_recut(values: Mapping[LaneTrailerKey, str]) -> bool | None:
    word = values.get(LaneTrailerKey.RECUT)
    return next((stated for stated, text in _RECUT_WORDS.items() if text == word), None)


def _stage_count(text: str | None) -> int | None:
    count = _whole_number(text)
    return count if count is not None and count <= MAXIMUM_COUNT else None


def _recorded_counts(values: Mapping[LaneTrailerKey, str]) -> dict[FindingStage, StageCounts]:
    return {
        stage: StageCounts(
            _stage_count(values.get(_FIX_ROUNDS_KEYS[stage])),
            _stage_count(values.get(_BLOCKING_KEYS[stage])),
            _stage_count(values.get(_MISSES_KEYS[stage])),
        )
        for stage in FindingStage
    }


MAXIMUM_COUNT = 999


def require_landable_risk(risk: RiskClass | None) -> None:
    """Refuse a landing whose lane record, the file or the stored runs, states no risk class."""
    if risk is None:
        raise protocol.ClaimUnavailableError(
            f"the lane record states no risk class; record risk as {' or '.join(RiskClass)}"
        )


def require_landable_verdicts(verdicts: tuple[JudgedVerdict, ...], reviewed: str) -> None:
    """Refuse a landing whose last verdict, in run order, judged another commit than `reviewed`
    or is not an approval, or that has no verdict at all: the verdicts of a record file and of
    stored runs are judged alike."""
    if not verdicts:
        raise protocol.ClaimUnavailableError(
            "the lane record states no review or gate verdict, so it judged no head to land"
        )
    last = verdicts[-1]
    if last.sha != reviewed:
        raise protocol.ClaimUnavailableError(
            f"the lane record's last verdict judged {last.sha}, not the reviewed {reviewed}"
        )
    if last.verdict is not Verdict.APPROVE:
        raise protocol.ClaimUnavailableError(
            f"the lane record's last verdict is {last.verdict} at {last.stage}, "
            f"not {Verdict.APPROVE}"
        )
