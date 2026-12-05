"""The record of every `gh` call an aco process starts (`docs/specs/github-calls.spec.md`): one
JSON line per call in a file of aco's state directory, so the share of GitHub's quota that
aco spends can be counted across processes after the fact."""

import json
import os
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from http import HTTPStatus
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qsl

from . import file_lock, github_failure, github_head, github_paging, protocol, terminal

RECORD_FILE = "github-calls.jsonl"
ROTATED_FILE = "github-calls.1.jsonl"
_ROTATION_LOCK_FILE = "github-calls.lock"
ROTATION_BYTES = 32 * 1024 * 1024
_RECORD_MODE = 0o600
_DIRECTORY_MODE = 0o700
# A response head's status line sits at the very start of the output.
_STATUS_LINE_BYTES = 64
_PLACEHOLDER = "{}"
_API_SUBCOMMAND = ["api"]
_METHOD_OPTION = "--method"
_FIELD_OPTIONS = frozenset({"-f", "-F", "--field", "--raw-field"})
_BODY_OPTIONS = _FIELD_OPTIONS | {"--input"}
_VALUE_OPTIONS = _BODY_OPTIONS | {"-H", _METHOD_OPTION, "--jq"}
_RUN_OF_PLACEHOLDERS = re.compile(rf"{re.escape(_PLACEHOLDER)}(?:/{re.escape(_PLACEHOLDER)})+")
# Only these words of a request survive into a line; any other path segment or query
# parameter name may be a branch, a file, an owner, a label or a secret.
_PATH_WORDS = frozenset(
    {
        "actions",
        "blocked_by",
        "branches",
        "check-runs",
        "comments",
        "commits",
        "contents",
        "dependencies",
        "events",
        "files",
        "git",
        "graphql",
        "heads",
        "issues",
        "labels",
        "merge",
        "parent",
        "pulls",
        "refs",
        "repos",
        "repositories",
        "rules",
        "runs",
        "search",
        "status",
        "sub_issues",
    }
)
_PARAMETER_WORDS = frozenset(
    {"direction", "head_sha", "labels", "page", "per_page", "ref", "since", "sort", "state"}
)


class Outcome(StrEnum):
    ANSWERED = "answered"
    NOT_MODIFIED = "not_modified"
    RATE_LIMITED = "rate_limited"
    FAILED = "failed"


@dataclass(frozen=True)
class CallRecord:
    at: str
    command: str
    repository: str | None
    quota: github_failure.Quota
    outcome: Outcome
    pid: int
    started: str
    method: str | None
    url_template: str | None
    uncached: bool


def _now() -> str:
    return datetime.now(UTC).strftime(protocol.RFC3339_TIMESTAMP_FORMAT)


def outcome_of(exit_status: int | None, output: bytes) -> Outcome:
    """How a `gh` call ended: a 304 is `not_modified` whatever gh exits, `None` is a call that
    gave no answer within its bounds."""
    if exit_status is None:
        return Outcome.FAILED
    status_line = output[:_STATUS_LINE_BYTES].decode("utf-8", "replace").splitlines()
    if github_head.status(status_line) == HTTPStatus.NOT_MODIFIED:
        return Outcome.NOT_MODIFIED
    if exit_status == 0:
        return Outcome.ANSWERED
    # The closing message is ASCII, so a replaced byte elsewhere changes nothing it reads.
    decoded = github_head.without_head(output.decode("utf-8", "replace").strip())
    if github_failure.is_rate_limited(decoded):
        return Outcome.RATE_LIMITED
    return Outcome.FAILED


def _template(path: str) -> str:
    """`path` with every value reduced: a segment stays only as a path word, each run of other
    segments is one placeholder, and a query keeps only its parameter words, sorted."""
    route, _, query = path.partition("?")
    words = "/".join(
        segment if segment in _PATH_WORDS else _PLACEHOLDER for segment in route.split("/")
    )
    names = {name for name, _ in parse_qsl(query, keep_blank_values=True)}
    parameters = [f"{name}={_PLACEHOLDER}" for name in sorted(names & _PARAMETER_WORDS)]
    if names - _PARAMETER_WORDS:
        parameters.append(f"{_PLACEHOLDER}={_PLACEHOLDER}")
    template = _RUN_OF_PLACEHOLDERS.sub(_PLACEHOLDER, words)
    return f"{template}?{'&'.join(parameters)}" if parameters else template


def _method_and_path(arguments: list[str]) -> tuple[str, str]:
    """The HTTP method `gh api` sends and the path it requests, from its arguments after `api`:
    the path is the first one that is neither an option nor an option's value."""
    method = None
    has_body = False
    path = ""
    remaining = iter(arguments)
    for argument in remaining:
        if argument in _VALUE_OPTIONS:
            value = next(remaining, "")
            method = value if argument == _METHOD_OPTION else method
            has_body = has_body or argument in _BODY_OPTIONS
        elif not argument.startswith("-") and not path:
            path = argument
    return method or ("POST" if has_body else "GET"), path


def _shape(call: list[str]) -> tuple[str | None, str | None, bool]:
    """The method, the value-free URL template and whether the call bypasses the response
    cache; the first two are `None` for a call that is not `gh api`."""
    uncached = github_paging.UNCACHED_HEADER in call
    if call[1:2] != _API_SUBCOMMAND:
        return None, None, uncached
    method, path = _method_and_path(call[2:])
    return method, _template(path), uncached


class _Recorder:
    """The record of one process: appends its lines and warns once when one cannot be written."""

    active: ClassVar[_Recorder | None] = None

    def __init__(self, directory: Path, command: str) -> None:
        self._directory = directory
        self._command = command
        self._started = _now()
        self._failed = False
        self._lock = threading.Lock()

    def append(self, repository: str | None, call: list[str], outcome: Outcome) -> None:
        with self._lock:
            if self._failed:
                return
            method, url_template, uncached = _shape(call)
            line = CallRecord(
                _now(),
                self._command,
                repository,
                github_failure.quota_of(call),
                outcome,
                os.getpid(),
                self._started,
                method,
                url_template,
                uncached,
            )
            try:
                self._write(json.dumps(asdict(line), separators=(",", ":")) + "\n")
            except OSError as error:
                self._failed = True
                terminal.warn(
                    f"warning: GitHub calls not recorded: {error.strerror or error}",
                )

    def _write(self, line: str) -> None:
        self._make_directories()
        descriptor = os.open(
            self._directory / RECORD_FILE, os.O_WRONLY | os.O_APPEND | os.O_CREAT, _RECORD_MODE
        )
        try:
            os.write(descriptor, line.encode())
            size = os.fstat(descriptor).st_size
        finally:
            os.close(descriptor)
        if size > ROTATION_BYTES:
            self._rotate()

    def _make_directories(self) -> None:
        missing = [
            path for path in (self._directory, *self._directory.parents) if not path.exists()
        ]
        for path in reversed(missing):
            path.mkdir(mode=_DIRECTORY_MODE, exist_ok=True)

    def _rotate(self) -> None:
        """Moves the full record aside under a lock, so that two processes never rename one
        generation twice and lose the older one."""
        record = self._directory / RECORD_FILE
        with file_lock.held(self._directory / _ROTATION_LOCK_FILE):
            self._move_aside_if_full(record)

    def _move_aside_if_full(self, record: Path) -> None:
        with suppress(FileNotFoundError):
            if record.stat().st_size > ROTATION_BYTES:
                record.replace(self._directory / ROTATED_FILE)


@contextmanager
def recording(directory: Path, command: str) -> Iterator[None]:
    """Records every `gh` call made inside the block as a line of `command`'s in `directory`.
    One recorder serves the whole process: the board reads from worker threads."""
    _Recorder.active = _Recorder(directory, command)
    try:
        yield
    finally:
        _Recorder.active = None


def record(
    repository: str | None, call: list[str], exit_status: int | None, output: bytes = b""
) -> None:
    """Records one `gh` call that ended with `exit_status` and `output`, or with no exit status
    when it gave no answer; without `output` it is judged on its exit status alone. Does nothing
    outside `recording`."""
    if _Recorder.active is not None:
        _Recorder.active.append(repository, call, outcome_of(exit_status, output))
