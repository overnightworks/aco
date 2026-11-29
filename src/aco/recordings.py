"""The recording store: a short recording of a real surface, kept on this machine under
the digest of its bytes (`specs/recording.spec.md`). The name of a stored file is always the
digest this module computed over the bytes, never text a caller gave."""

import os
import tempfile
from contextlib import suppress
from enum import StrEnum
from pathlib import Path

from .expectation_grammar import content_hash, hash_hex
from .protocol import ClaimError, terminal_text

STORE_DIRECTORY = "recordings"
# A recording is one card's short demonstration of a surface; a larger file is a different
# artifact, and the store keeps every file whole in memory while it checks and hashes it.
MAX_RECORDING_BYTES = 64 * 1024 * 1024

_DIRECTORY_MODE = 0o700
_WEBM_SIGNATURE = b"\x1a\x45\xdf\xa3"
_MP4_BOX_TYPE = b"ftyp"
_MP4_BOX_TYPE_OFFSET = 4


class RefusalReason(StrEnum):
    """Why a file is not stored; the `--json` `reason` of `aco recording add`'s refusals."""

    MISSING = "missing"
    NOT_A_FILE = "not_a_file"
    UNREADABLE = "unreadable"
    EMPTY = "empty"
    UNSUPPORTED_TYPE = "unsupported_type"
    TOO_LARGE = "too_large"
    STORE_UNWRITABLE = "store_unwritable"


class RecordingRefusedError(ClaimError):
    """RECORDING-03: a file the store does not take; nothing was written."""

    def __init__(self, reason: RefusalReason, sentence: str) -> None:
        super().__init__(sentence)
        self.reason = reason


def _is_a_recording(content: bytes) -> bool:
    """WebM opens with its EBML header, MP4 with an `ftyp` box."""
    is_webm = content.startswith(_WEBM_SIGNATURE)
    box_type = content[_MP4_BOX_TYPE_OFFSET : _MP4_BOX_TYPE_OFFSET + len(_MP4_BOX_TYPE)]
    return is_webm or box_type == _MP4_BOX_TYPE


def _read_candidate(source: Path) -> bytes:
    """The bytes of `source`, at most one past the cap so that an oversized file is told
    without being read whole."""
    shown = terminal_text(str(source))
    try:
        with source.open("rb") as handle:
            content = handle.read(MAX_RECORDING_BYTES + 1)
    except FileNotFoundError:
        raise RecordingRefusedError(RefusalReason.MISSING, f"{shown} does not exist") from None
    except IsADirectoryError:
        raise RecordingRefusedError(
            RefusalReason.NOT_A_FILE, f"{shown} is a directory, not a recording file"
        ) from None
    except OSError as error:
        raise RecordingRefusedError(
            RefusalReason.UNREADABLE, f"{shown} cannot be read: {error.strerror}"
        ) from error
    if not content:
        raise RecordingRefusedError(RefusalReason.EMPTY, f"{shown} is empty")
    if len(content) > MAX_RECORDING_BYTES:
        raise RecordingRefusedError(
            RefusalReason.TOO_LARGE,
            f"{shown} is larger than {MAX_RECORDING_BYTES // (1024 * 1024)} MiB, "
            "the most one recording may hold",
        )
    if not _is_a_recording(content):
        raise RecordingRefusedError(
            RefusalReason.UNSUPPORTED_TYPE, f"{shown} is neither a WebM nor an MP4 file"
        )
    return content


def _holds(stored: Path, content: bytes) -> bool:
    try:
        return stored.read_bytes() == content
    except OSError:
        return False


def _store(directory: Path, name: str, content: bytes) -> None:
    """`content` in `directory` as `name`: written whole to a temporary name (`mkstemp` makes it
    `0600`), then renamed into place, so that a reader never sees a part of it and a damaged
    file is replaced."""
    directory.parent.mkdir(mode=_DIRECTORY_MODE, parents=True, exist_ok=True)
    directory.mkdir(mode=_DIRECTORY_MODE, exist_ok=True)
    stored = directory / name
    if _holds(stored, content):
        return
    descriptor, temporary_name = tempfile.mkstemp(dir=directory, prefix=".incoming-")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
        os.replace(temporary_name, stored)
    except BaseException:
        with suppress(OSError):
            os.remove(temporary_name)
        raise


def add(state: Path, source: Path) -> str:
    """Stores the recording in `source` in `state`'s store and returns its digest,
    `sha256:<64 hex>`; the same bytes again change nothing, and a stored file whose bytes no
    longer match its name is restored."""
    content = _read_candidate(source)
    digest = content_hash(content)
    directory = state / STORE_DIRECTORY
    try:
        _store(directory, hash_hex(digest), content)
    except OSError as error:
        raise RecordingRefusedError(
            RefusalReason.STORE_UNWRITABLE,
            f"the recording store {terminal_text(str(directory))} cannot be written: "
            f"{error.strerror}",
        ) from error
    return digest


def is_stored(state: Path, digest: str) -> bool:
    """Whether `state`'s store holds the recording `digest` names: the file is read and hashed
    again, so a missing, unreadable or damaged file is reported as absent, never as present.
    `digest` is a `content_hash` the grammar already accepted."""
    try:
        with (state / STORE_DIRECTORY / hash_hex(digest)).open("rb") as handle:
            content = handle.read(MAX_RECORDING_BYTES + 1)
    except OSError:
        return False
    return content_hash(content) == digest
