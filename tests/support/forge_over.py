"""One fake forge's arrangement, held by a subclass of it."""

from dataclasses import fields

from github_fixtures import FakeForge


def forge_over[Kind: FakeForge](kind: type[Kind], base: FakeForge) -> Kind:
    """A `kind` holding `base`'s arrangement, its collections shared."""
    return kind(**{item.name: getattr(base, item.name) for item in fields(base) if item.init})
