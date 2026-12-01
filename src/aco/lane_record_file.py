"""The lane record file a lane's agents state and `aco` reads (`specs/lane-record.spec.md`)."""

import codecs
import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import cast

from . import protocol
from .lane_record import (
    MAXIMUM_COUNT,
    FindingStage,
    JudgedVerdict,
    LaneFigures,
    RiskClass,
    Sample,
    StageCounts,
    Verdict,
    VerdictStage,
    require_landable_risk,
    require_landable_verdicts,
)
from .routing_line import (
    EXPERIMENT_TAG,
    NO_STAGE,
    RoutingStage,
    stage_choice_fits,
)


@dataclass(frozen=True)
class LaneRecordFile:
    """What a lane record file states (`specs/lane-record.spec.md`, LANREC-30..LANREC-37 and
    LANREC-48), read once: the file is never stored."""

    stages: Mapping[RoutingStage, str]
    fix_rounds: Mapping[FindingStage, int]
    blocking: Mapping[FindingStage, int]
    misses: Mapping[FindingStage, int] | None
    verdicts: tuple[JudgedVerdict, ...]
    risk: RiskClass | None
    experiment: str | None
    sample: Sample | None
    recut: bool | None

    def figures(self) -> LaneFigures:
        """The figures the file states, as those of a lane computed from stored runs are."""
        return LaneFigures(
            stages=self.stages,
            risk=self.risk,
            experiment=self.experiment,
            counts=self.stage_counts(),
            verdicts=self.verdicts,
            sample=self.sample,
            recut=self.recut,
        )

    def stage_counts(self) -> Mapping[FindingStage, StageCounts]:
        """The counts the file states for each finding stage; misses only when it states them."""
        return {
            stage: StageCounts(
                self.fix_rounds[stage],
                self.blocking[stage],
                None if self.misses is None else self.misses[stage],
            )
            for stage in FindingStage
        }


def require_misses_within_blocking(counts: Mapping[FindingStage, StageCounts]) -> None:
    """Refuse a whole run whose known misses at a stage exceed its known blocking findings."""
    for stage, stage_counts in counts.items():
        if (
            stage_counts.misses is not None
            and stage_counts.blocking is not None
            and stage_counts.misses > stage_counts.blocking
        ):
            raise RecordFileError(f"misses.{stage} exceeds blocking.{stage}")


RECORD_FILE_VERSION = 1
_RECORD_FIELDS = ("version", "stages", "fix_rounds", "blocking", "verdicts")
_OPTIONAL_RECORD_FIELDS = ("risk", "misses", "experiment", "sample", "recut")
_VERDICT_FIELDS = ("stage", "verdict", "sha")


class RecordFileError(Exception):
    """The first thing wrong with a lane record file, as a phrase that follows its name. A value
    the file states stands apart as `stated`, so the caller can cut it alone and keep the words."""

    def __init__(self, before: str, stated: str = "") -> None:
        super().__init__(before + stated)
        self.before = before
        self.stated = stated


# A valid file is a few hundred bytes of counts and tags plus one short entry per verdict; a file
# past this is never one, and a reader that holds it whole would run out of memory on a special
# file such as /dev/zero.
RECORD_FILE_BYTES_LIMIT = 1024 * 1024


def parse_record_file(content: bytes) -> LaneRecordFile:
    """The lane record file whose bytes are `content`, validated whole: one that is not exactly
    what the spec states raises `RecordFileError`."""
    if content.startswith(codecs.BOM_UTF8):
        raise RecordFileError("begins with a UTF-8 byte order mark; save it without one")
    repeated_key_seen = False

    def note_repeated_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
        nonlocal repeated_key_seen
        repeated_key_seen = repeated_key_seen or len({key for key, _ in pairs}) != len(pairs)
        return dict(pairs)

    try:
        raw = json.loads(
            content, object_pairs_hook=note_repeated_keys, parse_int=_bounded_whole_number
        )
    except (ValueError, RecursionError) as error:
        raise RecordFileError("not valid JSON") from error
    # `version` is judged before any other defect, a key stated twice included.
    _require_known_version(raw)
    if repeated_key_seen:
        raise RecordFileError("a key stated twice")
    return _record_file(raw)


# A whole number a record states is a count or a version, never this long; a longer one stays out
# of `int`, which refuses a digit string past the parser's own limit as if the file were not JSON.
_WHOLE_NUMBER_LENGTH_LIMIT = 20
_OVERLONG_WHOLE_NUMBER = object()


def _bounded_whole_number(text: str) -> object:
    return int(text) if len(text) <= _WHOLE_NUMBER_LENGTH_LIMIT else _OVERLONG_WHOLE_NUMBER


def _record_file(raw: object) -> LaneRecordFile:
    fields = _members(raw, "the record", _RECORD_FIELDS, _OPTIONAL_RECORD_FIELDS)
    fix_rounds = _counts_by_stage(fields["fix_rounds"], "fix_rounds")
    blocking = _counts_by_stage(fields["blocking"], "blocking")
    misses = _misses(fields)
    return LaneRecordFile(
        stages=_stage_choices(fields["stages"]),
        fix_rounds=fix_rounds,
        blocking=blocking,
        misses=misses,
        verdicts=_verdicts(fields["verdicts"]),
        risk=_optional_risk(fields),
        experiment=_optional_tag(fields, "experiment"),
        sample=_optional_sample(fields),
        recut=_optional_recut(fields),
    )


def _require_known_version(raw: object) -> None:
    """A record that states `version` is judged by it before any other key, so a record of a
    version this aco does not read is refused for that, not for keys it may have renamed."""
    if not isinstance(raw, dict) or "version" not in raw:
        return
    version = cast(dict[str, object], raw)["version"]
    if type(version) is not int:
        raise RecordFileError(f"version must be the whole number {RECORD_FILE_VERSION}")
    if version != RECORD_FILE_VERSION:
        raise RecordFileError(
            f"version {version} is unknown; this aco reads version {RECORD_FILE_VERSION}"
        )


def _members(
    value: object, where: str, required: Collection[str], optional: Collection[str] = ()
) -> dict[str, object]:
    if not isinstance(value, dict):
        raise RecordFileError(f"{where} must be an object")
    members = cast(dict[str, object], value)
    for name in members:
        if name not in required and name not in optional:
            raise RecordFileError(f"{where} has an unknown key ", repr(name))
    for name in map(str, required):
        if name not in members:
            raise RecordFileError(f"{where} lacks {name!r}")
    return members


def _stage_choices(value: object) -> dict[RoutingStage, str]:
    members = _members(value, "stages", tuple(RoutingStage))
    choices: dict[RoutingStage, str] = {}
    for stage in RoutingStage:
        choice = members[stage]
        if not isinstance(choice, str) or not stage_choice_fits(stage, choice):
            allowed = "<model>/<effort>"
            if stage_choice_fits(stage, NO_STAGE):
                allowed += f" or {NO_STAGE}"
            raise RecordFileError(f"stage {stage} must be {allowed}")
        choices[stage] = choice
    return choices


def _counts_by_stage(value: object, where: str) -> dict[FindingStage, int]:
    members = _members(value, where, tuple(FindingStage))
    counts: dict[FindingStage, int] = {}
    for stage in FindingStage:
        count = members[stage]
        if type(count) is not int or not 0 <= count <= MAXIMUM_COUNT:
            raise RecordFileError(
                f"{where}.{stage} must be a whole number from 0 to {MAXIMUM_COUNT}"
            )
        counts[stage] = count
    return counts


def _misses(fields: Mapping[str, object]) -> dict[FindingStage, int] | None:
    if "misses" not in fields:
        return None
    return _counts_by_stage(fields["misses"], "misses")


def _verdicts(value: object) -> tuple[JudgedVerdict, ...]:
    if not isinstance(value, list):
        raise RecordFileError("verdicts must be a list")
    return tuple(
        _verdict(item, f"verdicts[{position}]")
        for position, item in enumerate(cast(list[object], value))
    )


def _verdict(value: object, where: str) -> JudgedVerdict:
    members = _members(value, where, _VERDICT_FIELDS)
    stage, verdict, sha = (members[name] for name in _VERDICT_FIELDS)
    if not isinstance(stage, str) or stage not in VerdictStage:
        raise RecordFileError(f"{where}.stage must be one of {', '.join(VerdictStage)}")
    if not isinstance(verdict, str) or verdict not in Verdict:
        raise RecordFileError(f"{where}.verdict must be one of {', '.join(Verdict)}")
    if not isinstance(sha, str) or protocol.COMMIT_PATTERN.fullmatch(sha) is None:
        raise RecordFileError(f"{where}.sha must be a full 40-digit commit sha")
    return JudgedVerdict(VerdictStage(stage), Verdict(verdict), sha)


def _optional_tag(fields: Mapping[str, object], name: str) -> str | None:
    if name not in fields:
        return None
    tag = fields[name]
    if not isinstance(tag, str) or EXPERIMENT_TAG.fullmatch(tag) is None:
        raise RecordFileError(f"{name} must be 1 to 40 lowercase letters, digits and `-`")
    return tag


def _optional_risk(fields: Mapping[str, object]) -> RiskClass | None:
    if "risk" not in fields:
        return None
    risk = fields["risk"]
    if not isinstance(risk, str) or risk not in RiskClass:
        raise RecordFileError(f"risk must be {' or '.join(RiskClass)}")
    return RiskClass(risk)


def _optional_sample(fields: Mapping[str, object]) -> Sample | None:
    if "sample" not in fields:
        return None
    sample = fields["sample"]
    if not isinstance(sample, str) or sample not in Sample:
        *leading, last = Sample
        raise RecordFileError(f"sample must be {', '.join(leading)} or {last}")
    return Sample(sample)


def _optional_recut(fields: Mapping[str, object]) -> bool | None:
    if "recut" not in fields:
        return None
    recut = fields["recut"]
    if not isinstance(recut, bool):
        raise RecordFileError("recut must be true or false")
    return recut


def require_abandoned_release(record: LaneRecordFile | None, abandoned: str | None) -> None:
    """Refuse a `release` given a lane record file for a landing: `aco land` takes it there."""
    if record is not None and abandoned is None:
        raise protocol.ClaimUnavailableError("--record applies to --abandoned only")


def require_landable_record(record: LaneRecordFile | None, reviewed: str) -> None:
    """Refuse a landing whose lane record file judged another commit than `reviewed`, whose
    last verdict is not an approval, or that states no risk
    class: nothing is merged or written for it. A landing without a record file has nothing to
    compare."""
    if record is not None:
        require_landable_verdicts(record.verdicts, reviewed)
        require_landable_risk(record.risk)
