"""Stand-ins for a function that ignore their arguments: each gives one fixed
answer or raises one fixed error."""

from dataclasses import dataclass
from typing import NoReturn


@dataclass(frozen=True)
class FixedAnswer[Answer]:
    """Gives back `answer`, whatever it is called with."""

    answer: Answer

    def __call__(self, *_arguments: object, **_options: object) -> Answer:
        return self.answer


@dataclass(frozen=True)
class FixedError:
    """Raises `error`, whatever it is called with."""

    error: Exception

    def __call__(self, *_arguments: object, **_options: object) -> NoReturn:
        raise self.error
