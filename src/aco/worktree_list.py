"""The entries of `git worktree list --porcelain`, parsed."""

from dataclasses import dataclass
from pathlib import Path

_PATH_PREFIX = "worktree "
_HEAD_PREFIX = "HEAD "
_BRANCH_PREFIX = "branch refs/heads/"


@dataclass(frozen=True)
class WorktreeEntry:
    """One worktree git lists: its path, its HEAD (a bare entry has none) and the branch it has
    checked out (a detached one has none)."""

    path: Path
    head: str | None
    branch: str | None


def parse_worktree_list(porcelain: str) -> tuple[WorktreeEntry, ...]:
    """Every entry of `git worktree list --porcelain` output, in git's order: the main checkout
    first."""
    entries: list[WorktreeEntry] = []
    for block in porcelain.split("\n\n"):
        path: Path | None = None
        head: str | None = None
        branch: str | None = None
        for line in block.splitlines():
            if line.startswith(_PATH_PREFIX):
                path = Path(line.removeprefix(_PATH_PREFIX))
            elif line.startswith(_HEAD_PREFIX):
                head = line.removeprefix(_HEAD_PREFIX)
            elif line.startswith(_BRANCH_PREFIX):
                branch = line.removeprefix(_BRANCH_PREFIX)
        if path is not None:
            entries.append(WorktreeEntry(path, head, branch))
    return tuple(entries)
