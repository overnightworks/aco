"""The two shapes a parsed JSON or TOML value is narrowed to.

A parsed table has only string keys, so neither predicate tests the keys; a dict
built in Python with other keys would pass `is_table` unnoticed.
"""

from typing import TypeIs


def is_table(value: object) -> TypeIs[dict[str, object]]:
    return isinstance(value, dict)


def is_array(value: object) -> TypeIs[list[object]]:
    return isinstance(value, list)
