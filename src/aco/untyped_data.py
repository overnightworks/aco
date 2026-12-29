"""The shapes a parsed JSON or TOML value is narrowed to.

A parsed table has only string keys, so no predicate tests the keys; a dict
built in Python with other keys would pass `is_table` unnoticed.
"""

from typing import TypeIs, cast


def is_table(value: object) -> TypeIs[dict[str, object]]:
    return isinstance(value, dict)


def is_array(value: object) -> TypeIs[list[object]]:
    return isinstance(value, list)


# SonarCloud does not follow `TypeIs`, so each predicate that iterates its value
# narrows it with an `isinstance` SonarCloud can see.
def is_records(value: object) -> TypeIs[list[dict[str, object]]]:
    """Whether `value` is an array of tables."""
    return isinstance(value, list) and all(is_table(item) for item in cast("list[object]", value))


def is_strings(value: object) -> TypeIs[list[str]]:
    """Whether `value` is an array of strings."""
    return isinstance(value, list) and all(
        isinstance(item, str) for item in cast("list[object]", value)
    )
