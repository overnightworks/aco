"""A fake forge for a landing through quality's merge door: the pull request reads as merged, by
the squash the door scripted, once the fake `quality` merged it."""

import re
from dataclasses import dataclass, replace

from fake_quality import FakeQuality
from github_fixtures import FakeForge
from landing_world_parts import merge_on_the_forge

from aco import forge, workboard


@dataclass
class DoorForge(FakeForge):
    """A `FakeForge` over a fake `quality`. A read of the pull request after the door merged it
    finds it merged; `read_back_error` answers every read after the door ran instead."""

    quality_door: FakeQuality | None = None
    read_back_error: forge.ForgeError | None = None

    def landing(self, number: int) -> forge.Landing:
        door = self.quality_door
        if door is not None and door.calls() and self.read_back_error is not None:
            raise self.read_back_error
        if door is not None and door.merged:
            self._merge_by_the_door(number, door.door.message)
        return super().landing(number)

    def _merge_by_the_door(self, number: int, message: str) -> None:
        """The door's squash of the pull request, once, with the message it composed."""
        landing = self.landings[number]
        if landing.merged:
            return
        if self.closes_on_merge:
            self.closed_issues.update(
                int(closed) for closed in re.findall(r"Closes #(\d+)", landing.body)
            )
        sha = self.merge_sha
        if self.merge_remote is not None:
            sha = merge_on_the_forge(
                self.merge_remote,
                self.default_branch_name,
                landing.source_branch,
                f"{landing.title} (#{number})\n\n{message}",
                workboard.MergeMethod.SQUASH,
            )
        self.landings[number] = replace(landing, merged=True, merge_commit=sha)
