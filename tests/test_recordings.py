"""The recording store (`docs/specs/recording.spec.md`, RECORDING-01 to RECORDING-09), written to a
temporary state directory with tiny made-up files that carry the right leading bytes."""

import hashlib
import os
import stat
from collections.abc import Callable
from pathlib import Path

import pytest

from aco import recordings

WEBM = b"\x1a\x45\xdf\xa3 made-up webm bytes"
MP4 = b"\x00\x00\x00\x18ftypmp42 made-up mp4 bytes"


def _stored_name(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _stored_names(state: Path) -> list[str]:
    store = state / recordings.STORE_DIRECTORY
    return sorted(path.name for path in store.iterdir()) if store.exists() else []


def _file(directory: Path, name: str, content: bytes) -> Path:
    path = directory / name
    path.write_bytes(content)
    return path


@pytest.mark.parametrize("content", [WEBM, MP4], ids=["webm", "mp4"])
def test_a_recording_is_stored_under_the_digest_of_its_bytes(
    tmp_path: Path, content: bytes
) -> None:
    """Spec: RECORDING-01, RECORDING-02."""
    state = tmp_path / "state"
    source = _file(tmp_path, "any name at all.webm", content)

    digest = recordings.add(state, source)

    stored = state / recordings.STORE_DIRECTORY / _stored_name(content)
    assert (digest, stored.read_bytes()) == (f"sha256:{_stored_name(content)}", content)
    assert _stored_names(state) == [stored.name]


def test_the_store_is_private_to_its_owner(tmp_path: Path) -> None:
    """Spec: RECORDING-02."""
    state = tmp_path / "state"
    source = _file(tmp_path, "demo.webm", WEBM)

    recordings.add(state, source)

    store = state / recordings.STORE_DIRECTORY
    stored = store / _stored_name(WEBM)
    assert (stat.S_IMODE(store.stat().st_mode), stat.S_IMODE(stored.stat().st_mode)) == (
        0o700,
        0o600,
    )


def test_the_same_bytes_again_store_nothing_new(tmp_path: Path) -> None:
    """Spec: RECORDING-05."""
    state = tmp_path / "state"
    first = _file(tmp_path, "first.webm", WEBM)
    second = _file(tmp_path, "second.webm", WEBM)
    digest = recordings.add(state, first)
    stored = state / recordings.STORE_DIRECTORY / _stored_name(WEBM)
    os.utime(stored, ns=(0, 0))

    again = recordings.add(state, second)

    assert (again, stored.stat().st_mtime_ns, _stored_names(state)) == (
        digest,
        0,
        [stored.name],
    )


def test_a_damaged_stored_file_is_restored(tmp_path: Path) -> None:
    """Spec: RECORDING-06."""
    state = tmp_path / "state"
    source = _file(tmp_path, "demo.webm", WEBM)
    digest = recordings.add(state, source)
    stored = state / recordings.STORE_DIRECTORY / _stored_name(WEBM)
    stored.write_bytes(b"damaged")

    again = recordings.add(state, source)

    assert (again, stored.read_bytes(), _stored_names(state)) == (digest, WEBM, [stored.name])


@pytest.mark.parametrize(
    ("reason", "content"),
    [
        pytest.param(recordings.RefusalReason.EMPTY, b"", id="empty"),
        pytest.param(recordings.RefusalReason.UNSUPPORTED_TYPE, b"just some text", id="other-type"),
        pytest.param(
            recordings.RefusalReason.UNSUPPORTED_TYPE, b"\x1a\x45", id="shorter-than-a-signature"
        ),
    ],
)
def test_a_file_that_is_not_a_recording_within_the_cap_is_refused_and_nothing_is_written(
    tmp_path: Path, reason: recordings.RefusalReason, content: bytes
) -> None:
    """Spec: RECORDING-03."""
    state = tmp_path / "state"
    source = _file(tmp_path, "candidate", content)

    with pytest.raises(recordings.RecordingRefusedError) as refusal:
        recordings.add(state, source)

    assert (refusal.value.reason, _stored_names(state)) == (reason, [])


def test_a_file_over_the_size_cap_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    """Spec: RECORDING-03."""
    state = tmp_path / "state"
    source = _file(tmp_path, "huge.webm", WEBM)
    with source.open("r+b") as handle:
        handle.seek(recordings.MAX_RECORDING_BYTES)
        handle.write(b"\0")

    with pytest.raises(recordings.RecordingRefusedError) as refusal:
        recordings.add(state, source)

    assert (refusal.value.reason, _stored_names(state)) == (
        recordings.RefusalReason.TOO_LARGE,
        [],
    )


def test_a_file_of_exactly_the_size_cap_is_stored(tmp_path: Path) -> None:
    """Spec: RECORDING-03."""
    state = tmp_path / "state"
    source = _file(tmp_path, "limit.webm", WEBM)
    with source.open("r+b") as handle:
        handle.truncate(recordings.MAX_RECORDING_BYTES)

    recordings.add(state, source)

    assert _stored_names(state) == [_stored_name(source.read_bytes())]


@pytest.mark.parametrize(
    ("reason", "relative"),
    [
        pytest.param(recordings.RefusalReason.MISSING, "absent.webm", id="missing"),
        pytest.param(recordings.RefusalReason.NOT_A_FILE, "folder", id="directory"),
        pytest.param(recordings.RefusalReason.UNREADABLE, "plain.txt/inside.webm", id="unreadable"),
    ],
)
def test_a_path_that_is_no_readable_file_is_refused_and_nothing_is_written(
    tmp_path: Path, reason: recordings.RefusalReason, relative: str
) -> None:
    """Spec: RECORDING-03."""
    state = tmp_path / "state"
    (tmp_path / "folder").mkdir()
    _file(tmp_path, "plain.txt", b"text")
    source = tmp_path / relative

    with pytest.raises(recordings.RecordingRefusedError) as refusal:
        recordings.add(state, source)

    assert (refusal.value.reason, _stored_names(state)) == (reason, [])


def test_a_store_that_cannot_be_written_refuses_and_leaves_no_file(tmp_path: Path) -> None:
    """Spec: RECORDING-03."""
    state = tmp_path / "state"
    state.mkdir()
    (state / recordings.STORE_DIRECTORY).write_bytes(b"in the way")
    source = _file(tmp_path, "demo.webm", WEBM)

    with pytest.raises(recordings.RecordingRefusedError) as refusal:
        recordings.add(state, source)

    assert (refusal.value.reason, sorted(path.name for path in state.iterdir())) == (
        recordings.RefusalReason.STORE_UNWRITABLE,
        [recordings.STORE_DIRECTORY],
    )


def test_a_write_that_fails_after_the_temporary_file_leaves_none_behind(
    tmp_path: Path,
) -> None:
    """Spec: RECORDING-03, the never-leave-a-part rule."""
    state = tmp_path / "state"
    source = _file(tmp_path, "demo.webm", WEBM)
    stored = state / recordings.STORE_DIRECTORY / _stored_name(WEBM)
    stored.mkdir(parents=True)

    with pytest.raises(recordings.RecordingRefusedError) as refusal:
        recordings.add(state, source)

    assert (refusal.value.reason, _stored_names(state)) == (
        recordings.RefusalReason.STORE_UNWRITABLE,
        [stored.name],
    )


def test_a_stored_recording_is_reported_present(tmp_path: Path) -> None:
    """Spec: RECORDING-08."""
    state = tmp_path / "state"
    digest = recordings.add(state, _file(tmp_path, "demo.webm", WEBM))

    assert recordings.is_stored(state, digest) is True


def _damaged(damage: Callable[[Path], object], *, id: str):
    return pytest.param(damage, id=id)


@pytest.mark.parametrize(
    "damage",
    [
        _damaged(lambda stored: stored.unlink(), id="missing"),
        _damaged(lambda stored: stored.write_bytes(WEBM + b"changed"), id="damaged"),
        _damaged(lambda stored: stored.write_bytes(b""), id="emptied"),
        _damaged(lambda stored: stored.chmod(0), id="unreadable"),
    ],
)
def test_a_missing_or_damaged_file_is_reported_absent(
    tmp_path: Path, damage: Callable[[Path], object]
) -> None:
    """Spec: RECORDING-09 -- a file whose bytes no longer hash to its name is not present."""
    state = tmp_path / "state"
    digest = recordings.add(state, _file(tmp_path, "demo.webm", WEBM))
    damage(state / recordings.STORE_DIRECTORY / _stored_name(WEBM))

    assert recordings.is_stored(state, digest) is False
    assert recordings.read_stored(state, digest) is None


def test_a_store_that_does_not_exist_holds_no_recording(tmp_path: Path) -> None:
    """Spec: RECORDING-09."""
    assert recordings.is_stored(tmp_path / "state", "sha256:" + _stored_name(WEBM)) is False


def test_a_stored_recording_is_read_back_whole(tmp_path: Path) -> None:
    """Spec: RECORDING-08."""
    state = tmp_path / "state"
    digest = recordings.add(state, _file(tmp_path, "demo.webm", WEBM))

    assert recordings.read_stored(state, digest) == WEBM


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("../x", id="traversal"),
        pytest.param("", id="empty"),
        pytest.param("sha256:" + "a" * 63, id="short-hex"),
        pytest.param("sha1:" + "a" * 40, id="wrong-prefix"),
        pytest.param("sha256:" + "A" * 64, id="uppercase-hex"),
    ],
)
def test_a_text_that_is_no_digest_is_reported_absent(tmp_path: Path, text: str) -> None:
    """Spec: RECORDING-09."""
    state = tmp_path / "state"
    recordings.add(state, _file(tmp_path, "demo.webm", WEBM))

    assert recordings.read_stored(state, text) is None
