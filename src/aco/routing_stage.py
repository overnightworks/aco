"""The routing stages of a lane, the tokens a routing figure may hold and the figures
themselves (`docs/specs/lane-record.spec.md`, "The routing figures")."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class RoutingStage(StrEnum):
    BUILD = "build"
    FIX = "fix"
    REVIEW = "review"
    TEST = "test"
    GATE = "gate"
    LAND = "land"


NO_STAGE = "none"
_STAGES_THAT_MAY_BE_ABSENT = frozenset(
    {RoutingStage.BUILD, RoutingStage.FIX, RoutingStage.TEST, RoutingStage.GATE}
)

_MODEL_AND_EFFORT = re.compile(r"[a-z0-9][a-z0-9.-]*/[a-z0-9-]+")
EXPERIMENT_TAG = re.compile(r"[a-z0-9-]{1,40}")


@dataclass(frozen=True)
class RoutingFigures:
    """The routing figures of one lane. `stages` holds `<model>/<effort>` or `none` for each
    known stage; the two counts and the tag are `None` when unknown."""

    stages: Mapping[RoutingStage, str]
    fix_rounds: int | None
    blocking: int | None
    experiment: str | None


def stage_choice_fits(stage: RoutingStage, choice: str) -> bool:
    """Whether `choice` is what `stage` may name: `<model>/<effort>`, or `none` where a stage
    may be absent."""
    if choice == NO_STAGE:
        return stage in _STAGES_THAT_MAY_BE_ABSENT
    return _MODEL_AND_EFFORT.fullmatch(choice) is not None
