"""The `.aco/board.toml` configuration: its typed record and its one validator."""

import tomllib
from dataclasses import dataclass, fields
from enum import StrEnum
from pathlib import Path

from . import protocol, recurring_audit
from .body import Storage

DEFAULT_CANONICAL_REMOTE = "origin"
CONFIG_PATH = Path(".aco/board.toml")
DEFAULT_IDEA_LABEL = "idea"


class MergeMethod(StrEnum):
    """How GitHub merges a pull request, in its own `merge_method` vocabulary."""

    MERGE = "merge"
    SQUASH = "squash"
    REBASE = "rebase"


# The methods `aco land` merges with, and a `merge_method` pin may name:
# their one landed commit carries the composed trailer. A rebase lands
# every lane commit instead, so `land` never uses it.
LANDING_MERGE_METHODS = frozenset({MergeMethod.MERGE, MergeMethod.SQUASH})


@dataclass(frozen=True)
class BoardConfig:
    idea_label: str = DEFAULT_IDEA_LABEL
    # The remote `refs/aco/state` lives on; every store and
    # import refusal is phrased in its terms. The store takes it from every
    # caller, so this default is its one owner.
    canonical_remote: str = DEFAULT_CANONICAL_REMOTE
    # Which adapter owns this repository's board and item data: the pin's, never
    # guessed from the remote's own host.
    storage: Storage = Storage.GITHUB
    # Repository files, and directories (an entry ending `/`), whose changes never count
    # as outside a lane's claim or as meeting another: registries that follow every code
    # change mechanically -- a dead-code whitelist -- and tests, so no lane can know in
    # advance whether it will need one. Only the trunk's committed copy is read
    # (`session.trunk_lane_shared_reading`).
    lane_shared: tuple[str, ...] = ()
    # The repository's own history convention for `aco land`: a forge may allow several
    # methods while the repository keeps one, so a pin here beats the forge's allowed ones.
    merge_method: MergeMethod | None = None
    dependency_paths: tuple[str, ...] = ()
    production_paths: tuple[str, ...] = ()
    surface_paths: tuple[str, ...] = ()
    audit: tuple[recurring_audit.RecurringAudit, ...] = ()

    def covers_dependency_path(self, path: str) -> bool:
        return any(repository_path_entry_covers(entry, path) for entry in self.dependency_paths)


# Every key `.aco/board.toml` defines; anything else is a typo, and
# `_refuse_unknown_config_keys` names it rather than reading past it.
CONFIG_KEYS = frozenset({setting.name for setting in fields(BoardConfig)})
REPOSITORY_PATH_KEYS = ("lane_shared", "dependency_paths", "production_paths", "surface_paths")


def _validated_idea_label(raw: dict[str, object]) -> str:
    idea_label = raw.get("idea_label", DEFAULT_IDEA_LABEL)
    if not isinstance(idea_label, str) or idea_label.strip() != idea_label or not idea_label:
        raise protocol.ClaimError("board configuration idea_label must be a non-empty label")
    return idea_label


def _validated_canonical_remote(raw: dict[str, object], path: Path) -> str:
    remote = raw.get("canonical_remote", DEFAULT_CANONICAL_REMOTE)
    if isinstance(remote, str) and remote.strip() == remote and remote and remote[0] != "-":
        return remote
    raise protocol.ClaimError(
        f"board configuration {path} canonical_remote must be a non-empty remote name "
        "not starting with '-'"
    )


def _validated_storage(raw: dict[str, object], path: Path) -> Storage:
    storage_raw = raw.get("storage")
    if storage_raw is None:
        return Storage.GITHUB
    if isinstance(storage_raw, str) and storage_raw in set(Storage):
        return Storage(storage_raw)
    raise protocol.ClaimError(
        f"board configuration {path} storage must be "
        f"{Storage.GITHUB.value!r} or {Storage.STATE_REF.value!r}"
    )


def _validated_merge_method(raw: dict[str, object], path: Path) -> MergeMethod | None:
    method_raw = raw.get("merge_method")
    if method_raw is None:
        return None
    if isinstance(method_raw, str) and method_raw in LANDING_MERGE_METHODS:
        return MergeMethod(method_raw)
    raise protocol.ClaimError(
        f"board configuration {path} merge_method must be "
        f"{MergeMethod.MERGE.value!r} or {MergeMethod.SQUASH.value!r}"
    )


def repository_path_entry_covers(entry: str, path: str) -> bool:
    """Whether a validated board path `entry` names
    `path`: a directory entry (one ending `/`) every canonical path below it,
    any other exactly one path. A path that is not a canonical
    repository-relative path is named by no entry."""
    try:
        protocol.valid_scope([path], allow_glob_characters=True)
    except protocol.InvalidClaimMarkerError:
        return False
    return path.startswith(entry) if entry.endswith("/") else path == entry


def _validated_repository_paths(raw: dict[str, object], path: Path, key: str) -> tuple[str, ...]:
    """Keep the canonical form that is compared as text. Judge syntax
    only, without requiring paths to exist; entries are foreign text, so
    refusal messages escape them. A directory entry retains its slash.
    """
    entries = raw.get(key)
    if entries is None:
        return ()
    if (
        not isinstance(entries, list)
        or not all(isinstance(entry, str) for entry in entries)
        or len(set(entries)) != len(entries)
    ):
        raise protocol.ClaimError(
            f"board configuration {path} {key} must be a list of unique repository paths"
        )
    for entry in entries:
        try:
            protocol.valid_scope([entry.removesuffix("/")], allow_glob_characters=True)
        except protocol.InvalidClaimMarkerError as error:
            raise protocol.ClaimError(
                f"board configuration {path} {key} entry '{protocol.terminal_text(entry)}' "
                "is not a canonical path inside the repository"
            ) from error
    return tuple(entries)


def _refuse_unknown_config_keys(raw: dict[str, object], path: Path) -> None:
    """Name a key this file does not define, the way the block parser names
    an unknown top-level key.

    Silence here is expensive: `idea_lable = "..."` would leave the idea
    label at its default, with nothing in any output saying the
    repository's own was never read. A key is foreign text, so it is
    named as `protocol.terminal_text` shows it.
    """
    unknown = sorted(set(raw) - CONFIG_KEYS)
    if unknown:
        named = protocol.terminal_text(", ".join(unknown))
        raise protocol.ClaimError(f"board configuration {path} has unknown top-level key {named}")


def _unreadable_config(path: Path, error: Exception) -> protocol.ClaimError:
    return protocol.ClaimError(f"cannot read board configuration {path}: {error}")


def load_config(path: Path = CONFIG_PATH) -> BoardConfig:
    if not path.exists():
        return BoardConfig()
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise _unreadable_config(path, error) from error
    return parse_config(text, path)


def parse_config(text: str, path: Path) -> BoardConfig:
    """`text` validated as the board configuration at `path` -- the one
    validator both this checkout's own file (`load_config`) and a pull
    request head's copy of it (`aco land`'s LANDCMD-24) pass
    through, so the two can never disagree about what a valid pin is."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise _unreadable_config(path, error) from error
    _refuse_unknown_config_keys(raw, path)
    return BoardConfig(
        idea_label=_validated_idea_label(raw),
        canonical_remote=_validated_canonical_remote(raw, path),
        storage=_validated_storage(raw, path),
        merge_method=_validated_merge_method(raw, path),
        **{key: _validated_repository_paths(raw, path, key) for key in REPOSITORY_PATH_KEYS},
        audit=recurring_audit.parse_entries(raw.get("audit"), path),
    )
