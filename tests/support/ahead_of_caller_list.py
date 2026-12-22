"""The list of code built ahead of its caller as a test puts it on a trunk."""

from pathlib import Path

from cli_fixtures import real_git

from aco import ahead_of_caller


def code(path: str, item: str, reason: str = "kept for later") -> str:
    return f'[[code]]\npath = "{path}"\nitem = "{item}"\nreason = "{reason}"\n'


def write_list(clone: Path, text: str | bytes) -> None:
    target = clone / ahead_of_caller.LIST_PATH
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(text if isinstance(text, bytes) else text.encode())


def commit_list(clone: Path, text: str | bytes) -> None:
    """Writes the list and pushes it to the trunk."""
    write_list(clone, text)
    real_git(clone, "add", "-f", ahead_of_caller.LIST_PATH)
    real_git(clone, "commit", "-q", "-m", "list code built ahead of its caller")
    real_git(clone, "push", "-q", "origin", "main")
