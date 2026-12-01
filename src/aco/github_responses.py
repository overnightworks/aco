"""The response store (`specs/github-responses.spec.md`): the answer of every plain GitHub REST
read an aco process makes, kept on this machine under its ETag. The next read of that path asks
GitHub again with the ETag; GitHub's 304 costs no primary quota and the kept answer stands in for
the body it did not send. The store never answers without asking GitHub, so deleting it changes no
result."""
# ruff: noqa: T201 - the one owner of the one-time warnings that the response store failed

import hashlib
import json
import os
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import ClassVar

from . import forge, github_failure, github_paging, whole_file

STORE_DIRECTORY = "github"
PRUNE_MARKER = ".pruned"
ENTRY_SUFFIX = ".json"
FORMAT_VERSION = 1
UNREAD_ENTRY_SECONDS = 7 * 24 * 3600
STALE_TEMPORARY_SECONDS = 3600
PRUNE_INTERVAL_SECONDS = 24 * 3600
_API_COMMAND = "api"
_HEAD_OPTION = "-i"
_HEADER_OPTION = "-H"
_JQ_OPTION = "--jq"
_CONDITION_HEADER = "If-None-Match"


@dataclass(frozen=True)
class _Shape:
    """A call the store keeps: `gh api <path>`, perhaps with `-i`, a `--jq` filter and the
    paging walker's `Cache-Control: no-cache` header, which asks for a read without a condition
    whose 200 replaces the kept answer."""

    path: str
    jq: str | None
    asks_head: bool
    unconditional: bool

    @property
    def key(self) -> str:
        return f"{self.path}\n{self.jq or ''}"


@dataclass(frozen=True)
class _Entry:
    etag: str
    output: str


def _shape(command: list[str]) -> _Shape | None:
    """The shape of `command` when it is exactly `gh api` with one path, `-i`, `--jq <filter>` and
    the uncached header in any order and nothing else, and spends REST's core quota; any other
    call is not kept."""
    if command[1:2] != [_API_COMMAND] or github_failure.quota_of(command) is not (
        github_failure.Quota.CORE
    ):
        return None
    path: str | None = None
    jq: str | None = None
    asks_head = False
    unconditional = False
    arguments = iter(command[2:])
    for argument in arguments:
        if argument == _HEAD_OPTION and not asks_head:
            asks_head = True
        elif argument == _JQ_OPTION and jq is None and (jq := next(arguments, None)) is not None:
            continue
        elif (
            argument == _HEADER_OPTION
            and not unconditional
            and next(arguments, None) == github_paging.UNCACHED_HEADER
        ):
            unconditional = True
        elif path is None and not argument.startswith("-"):
            path = argument
        else:
            return None
    return None if path is None else _Shape(path, jq, asks_head, unconditional)


def _digest(key: str, etag: str, output: str) -> str:
    return hashlib.sha256(json.dumps([key, etag, output]).encode()).hexdigest()


def _entry_text(key: str, entry: _Entry) -> bytes:
    return json.dumps(
        {
            "version": FORMAT_VERSION,
            "key": key,
            "etag": entry.etag,
            "output": entry.output,
            "digest": _digest(key, entry.etag, entry.output),
        }
    ).encode()


def _parsed_entry(raw: bytes, key: str) -> _Entry | None:
    """The entry `raw` holds for `key`, `None` when it is damaged, foreign or of another
    format version."""
    try:
        fields = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(fields, dict):
        return None
    etag, output = fields.get("etag"), fields.get("output")
    if (
        fields.get("version") != FORMAT_VERSION
        or fields.get("key") != key
        or not isinstance(etag, str)
        or not isinstance(output, str)
        or fields.get("digest") != _digest(key, etag, output)
    ):
        return None
    return _Entry(etag, output)


class _Store:
    """The entries of one directory: reads, replaces and renews them, prunes the old ones once a
    day, and warns once when it cannot be used. An unusable store keeps nothing and answers
    nothing for the rest of the process."""

    active: ClassVar[_Store | None] = None

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._lock = threading.Lock()
        self._prepared = False
        self.usable = True
        self._warned: set[str] = set()

    def _warn_once(self, message: str) -> None:
        with self._lock:
            if message in self._warned:
                return
            self._warned.add(message)
        print(f"warning: {message}", file=sys.stderr)

    def _disable(self, error: OSError) -> None:
        self.usable = False
        self._warn_once(f"GitHub answers not kept: {error.strerror or error}")

    def _path(self, key: str) -> Path:
        return self._directory / (hashlib.sha256(key.encode()).hexdigest() + ENTRY_SUFFIX)

    def _prune_if_due(self) -> None:
        marker = self._directory / PRUNE_MARKER
        now = time.time()
        try:
            if now - marker.stat().st_mtime < PRUNE_INTERVAL_SECONDS:
                return
        except FileNotFoundError:
            pass
        self._directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._directory.mkdir(mode=0o700, exist_ok=True)
        marker.touch(mode=0o600)
        for path in self._directory.iterdir():
            limit = (
                STALE_TEMPORARY_SECONDS
                if path.name.startswith(whole_file.TEMPORARY_PREFIX)
                else UNREAD_ENTRY_SECONDS
            )
            # A file a concurrent prune removed meanwhile needs no removal.
            with suppress(FileNotFoundError):
                if path.name != PRUNE_MARKER and now - path.stat().st_mtime > limit:
                    path.unlink()

    def _prepare(self) -> None:
        with self._lock:
            if self._prepared:
                return
            self._prepared = True
        try:
            self._prune_if_due()
        except OSError as error:
            self._disable(error)

    def read(self, key: str) -> _Entry | None:
        """The kept entry for `key`; `None` when there is none, or when it is damaged, which
        warns once and leaves it to the next 200 to replace."""
        self._prepare()
        if not self.usable:
            return None
        try:
            raw = self._path(key).read_bytes()
        except FileNotFoundError:
            return None
        except OSError as error:
            self._disable(error)
            return None
        entry = _parsed_entry(raw, key)
        if entry is None:
            self._warn_once("a kept GitHub answer is damaged and is read again")
        return entry

    def keep(self, key: str, entry: _Entry) -> None:
        try:
            whole_file.write(self._directory, self._path(key).name, _entry_text(key, entry))
        except OSError as error:
            self._disable(error)

    def renew(self, key: str) -> None:
        """Marks the entry read now. One a concurrent prune removed meanwhile is gone, which
        leaves the next read cold."""
        try:
            os.utime(self._path(key))
        except FileNotFoundError:
            return
        except OSError as error:
            self._disable(error)


@contextmanager
def keeping(directory: Path) -> Iterator[None]:
    """Keeps the answers of the plain REST reads made inside the block in `directory`, which is
    created on the first read."""
    _Store.active = _Store(directory / STORE_DIRECTORY)
    try:
        yield
    finally:
        _Store.active = None


@dataclass(frozen=True)
class Exchange:
    """One `gh api` call: the command to start, which always asks for the response head, and the
    end the caller sees. A refused call keeps its head, which names the limit's reset; a call
    that ended well gives a caller that did not ask for `-i` the body alone."""

    command: list[str]
    asks_head: bool

    def _answer(self, text: str) -> bytes:
        return (text if self.asks_head else github_paging.without_head(text)).encode()

    def finish(self, exit_status: int, output: bytes) -> tuple[int, bytes]:
        if exit_status != 0:
            return exit_status, output
        try:
            return exit_status, self._answer(output.decode("utf-8"))
        except UnicodeDecodeError:
            return exit_status, output


@dataclass(frozen=True)
class _KeptExchange(Exchange):
    store: _Store
    shape: _Shape
    entry: _Entry | None
    """The kept answer the call's condition names, `None` for an unconditional call."""

    def finish(self, exit_status: int, output: bytes) -> tuple[int, bytes]:
        """A 304 is the kept answer with exit 0 and a 200 is kept; any other end is the call's
        own."""
        try:
            text = output.decode("utf-8")
        except UnicodeDecodeError:
            return exit_status, output
        head, _body = github_paging.split_answer(text)
        code = github_paging.status(head)
        if code == HTTPStatus.NOT_MODIFIED and self.entry is not None:
            self.store.renew(self.shape.key)
            return 0, self._answer(self.entry.output)
        if exit_status != 0:
            return exit_status, output
        if code is None:
            raise forge.ForgeMalformedResponseError("GitHub returned an answer without a header")
        etag = github_paging.header(head, "etag")
        if code == HTTPStatus.OK and etag is not None:
            self.store.keep(self.shape.key, _Entry(etag, text))
        return 0, self._answer(text)


def _with_head(command: list[str]) -> list[str]:
    """`command` with `-i` after `api` when it is a `gh api` call that lacks it."""
    if command[1:2] != [_API_COMMAND] or _HEAD_OPTION in command:
        return command
    return [*command[:2], _HEAD_OPTION, *command[2:]]


def begin(command: list[str]) -> Exchange:
    """The exchange for `command`: kept when it is a plain REST read and the store is on, with
    the condition the last kept answer for its path gives. Every `gh api` call asks for the
    response head, once."""
    store = _Store.active
    shape = _shape(command)
    asks_head = _HEAD_OPTION in command
    unkept = Exchange(_with_head(command), asks_head)
    if store is None or shape is None:
        return unkept
    entry = None if shape.unconditional else store.read(shape.key)
    if not store.usable:
        return unkept
    condition = [] if entry is None else [_HEADER_OPTION, f"{_CONDITION_HEADER}: {entry.etag}"]
    uncached = [_HEADER_OPTION, github_paging.UNCACHED_HEADER] if shape.unconditional else []
    filter_ = [] if shape.jq is None else [_JQ_OPTION, shape.jq]
    sent = [command[0], _API_COMMAND, shape.path, _HEAD_OPTION, *condition, *uncached, *filter_]
    return _KeptExchange(sent, shape.asks_head, store, shape, entry)
