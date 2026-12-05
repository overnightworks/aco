"""Narrows a value a library types as optional but its own contract always supplies."""


def present[Value](value: Value | None) -> Value:
    """`value` itself; `None` is an impossible state of a library type and fails loud."""
    if value is None:
        raise ValueError("a value the library's contract supplies is missing")
    return value
