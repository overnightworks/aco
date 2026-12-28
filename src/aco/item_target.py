"""The name of one work item, in this repository or in another one, and the parser of the
forms it takes."""

from dataclasses import dataclass

from . import forge, github, items, protocol


@dataclass(frozen=True)
class ItemTarget:
    """A named item: a number in this repository (`repository` is `None`) or in another one."""

    repository: forge.RepositoryId | None
    number: int


def parse_item_target(item: str) -> ItemTarget:
    repository_text, separator, number_text = item.rpartition("#")
    if "/" not in repository_text:
        return ItemTarget(None, items.parse_item_reference(item))
    number = protocol.decimal_number_or_none(number_text)
    if not separator or number is None:
        raise protocol.ClaimError(f"{item!r} is not OWNER/REPO#n")
    return ItemTarget(github.repository_id(repository_text), number)
