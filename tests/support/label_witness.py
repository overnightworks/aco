"""A fake forge that keeps the body an item held at each label call, so a test can state
that the label follows the write."""

from dataclasses import dataclass, field

from github_fixtures import FakeForge


@dataclass
class LabelWitnessForge(FakeForge):
    bodies_at_label: list[str | None] = field(default_factory=list[str | None])

    def add_label(self, number: int, label: str) -> None:
        self.bodies_at_label.append(self.item_bodies.get(number))
        super().add_label(number, label)
