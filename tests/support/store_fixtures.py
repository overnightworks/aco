"""Git-state-ref tree builders and claim-intent values."""

import hashlib
import os
import shutil
import subprocess
import tempfile
import tomllib
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import TypedDict, Unpack
from unittest.mock import patch

import pytest
from board_fixtures import BASE, MINIMAL_BLOCK_TOML, block_body, write_repository_config
from cli_fixtures import (
    FROZEN_CLI_NOW,
    fresh_observation,
    head_sha,
    real_git,
    run_cli,
    stub_board_config_tracked,
)

from aco import body, forge, items, lineage_stamp, process, protocol, state_board, store
from aco.body import ItemKind
from aco.lane_record import LaneRecord

TIP = protocol.ObjectId("a" * 40)
CLAIM_BASE = protocol.ObjectId("c" * 40)
STATE_WITH_TIP = protocol.ClaimState(tip=TIP)
DEFAULT_IDENTITY = protocol.IssueIdentity(42)
# Syntactically valid but locally unresolvable object id, for failure paths where the
# actual value never reaches an assertion.
UNRESOLVABLE_OBJECT_ID = protocol.ObjectId("0" * 40)


def raw_tree(worktree: Path, entries: list[tuple[str, str, str, str]]) -> str:
    """Build a tree object directly from `(mode, kind, oid, name)` entries via
    `git mktree`, which does not itself verify that a referenced oid exists --
    letting tests build the dangling or wrong-kind trees `store`'s own write
    path can never produce."""
    mktree_input = "".join(f"{mode} {kind} {oid}\t{name}\n" for mode, kind, oid, name in entries)
    return (
        subprocess.run(
            ["git", "-C", str(worktree), "mktree"],
            input=mktree_input.encode(),
            check=True,
            capture_output=True,
        )
        .stdout.decode()
        .strip()
    )


def blob(worktree: Path, content: bytes) -> str:
    return (
        subprocess.run(
            ["git", "-C", str(worktree), "hash-object", "-w", "--stdin"],
            input=content,
            check=True,
            capture_output=True,
        )
        .stdout.decode()
        .strip()
    )


def bootstrap_shaped_tree(worktree: Path) -> str:
    """The tree `bootstrap` commits first: `schema.toml` alone."""
    schema_blob = blob(worktree, protocol.serialize_empty_schema_toml().encode())
    return raw_tree(worktree, [("100644", "blob", schema_blob, store.SCHEMA_TOML_FILENAME)])


def commit_tree(
    worktree: Path, *, tree: str, parent: protocol.ObjectId | None, message: str
) -> protocol.ObjectId:
    """One commit over `tree` with `parent` (a root commit when `None`), created by
    `git commit-tree` without moving any ref."""
    parents = [] if parent is None else ["-p", str(parent)]
    created = real_git(worktree, "commit-tree", tree, *parents, "-m", message)
    return protocol.ObjectId(created.stdout.strip())


def git_path(worktree: Path, name: str) -> Path:
    """Where git keeps `name` for `worktree`, in the shared or the per-worktree git dir."""
    return worktree / real_git(worktree, "rev-parse", "--git-path", name).stdout.strip()


def tree_listing(worktree: Path, tree_ish: str) -> dict[str, str]:
    """`{path: "<mode> <kind> <oid>"}` for every entry under `tree_ish` at every depth,
    intermediate trees included, as `git ls-tree -r -t` prints it."""
    listing = real_git(worktree, "ls-tree", "-r", "-t", tree_ish).stdout
    return {
        path: header for header, _, path in (line.partition("\t") for line in listing.splitlines())
    }


def push_raw_state_tree(
    remote: Path,
    worktree: Path,
    entries: list[tuple[str, str, str, str]],
    *,
    successor_of: str | None = None,
) -> str:
    """Push an arbitrary top-level tree (built via `raw_tree`) onto `STATE_REF`,
    for the malformed shapes `store`'s own write path can never produce. A
    `successor_of` commit keeps the history a reader has already fetched
    intact; without it the history is replaced by a parentless commit."""
    tree = raw_tree(worktree, entries)
    commit = commit_tree(
        worktree,
        tree=tree,
        parent=None if successor_of is None else protocol.ObjectId(successor_of),
        message="test fixture",
    )
    subprocess.run(
        ["git", "-C", str(worktree), "push", "--force", str(remote), f"{commit}:{store.STATE_REF}"],
        check=True,
        capture_output=True,
    )
    return commit


def push_custom_tree(
    remote: Path, worktree: Path, *, parent: str | None, files: dict[str, bytes]
) -> str:
    """Push an arbitrary tree onto `STATE_REF`, bypassing `store` entirely.

    Test scaffolding for constructing malformed or rewritten remote states
    that `store`'s own write path can never produce -- it never writes
    anything but a well-formed `schema.toml`-only tree.
    """
    entries = [("100644", "blob", blob(worktree, content), name) for name, content in files.items()]
    return push_raw_state_tree(remote, worktree, entries, successor_of=parent)


def lineage_observation(repository: Path) -> tuple[protocol.ObjectId | None, str | None]:
    """This worktree's lineage stamp and fetch anchor -- the two
    per-worktree values a reset dry run, a live-claim refusal, or a failed
    export must leave byte-identical to whatever `fetch_state` last wrote."""
    stamp = lineage_stamp.read(store.stamp_directory(repository))
    anchor = store.run_git(repository, ["rev-parse", store.FETCH_ANCHOR_REF])
    return stamp, anchor.stdout.decode().strip() if anchor.exit_status == 0 else None


def state_ref_tip(remote: Path) -> str | None:
    result = subprocess.run(
        ["git", "ls-remote", "--exit-code", str(remote), store.STATE_REF],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    return result.stdout.split("\t", 1)[0]


def release_commit_message(remote: Path) -> str:
    return real_git(remote, "log", "-1", "--format=%B", store.STATE_REF).stdout


def lane_trailers(remote: Path) -> tuple[str, ...]:
    """The lane record trailers of the release commit at the tip of `remote`'s state ref."""
    return tuple(
        line for line in release_commit_message(remote).splitlines() if line.startswith("lane_")
    )


def state_ref_listing(remote: Path) -> dict[bytes, bytes]:
    """`git ls-tree -r -z` of the state ref in `remote`, raw path -> raw
    `mode kind oid`."""
    listing = subprocess.run(
        ["git", "--git-dir", str(remote), "ls-tree", "-r", "-z", store.STATE_REF],
        check=True,
        capture_output=True,
    ).stdout
    records = (record.split(b"\t", 1) for record in listing.split(b"\0") if record)
    return {path: header for header, path in records}


def claim_intent(
    *,
    identity: protocol.ClaimIdentity = DEFAULT_IDENTITY,
    agent: str = "Ada",
    role: str = "builder",
    base: protocol.ObjectId = CLAIM_BASE,
    branch: str = "claude/issue-42-cut",
    scope: tuple[str, ...] = ("src/aco/store.py",),
    claim_id: str = "a1",
    operation_id: str = "op-1",
    whole_reason: str | None = None,
    exclusive_branch: bool = False,
) -> protocol.ClaimIntent:
    return protocol.ClaimIntent(
        identity=identity,
        agent=agent,
        role=role,
        base=base,
        branch=branch,
        scope=scope,
        claim_id=protocol.ClaimId(claim_id),
        operation_id=operation_id,
        whole_reason=whole_reason,
        exclusive_branch=exclusive_branch,
    )


class RaceOnceTransport:
    """A `store.PushTransport` that lets one other writer land on
    `refs/aco/state` between this transition's own read and its first real
    push attempt: `race` performs that genuine second
    `git push` -- not a monkeypatched rejection -- so the ordinary
    `commit_transition` retry loop meets a real non-fast-forward rejection
    and must actually refetch and reapply."""

    def __init__(self, race: Callable[[], object]) -> None:
        self._race: Callable[[], object] | None = race
        self._real = store.GitPushTransport()

    def push(self, *, worktree: Path, remote: str, ref: str, new_oid: protocol.ObjectId) -> None:
        if self._race is not None:
            race, self._race = self._race, None
            race()
        self._real.push(worktree=worktree, remote=remote, ref=ref, new_oid=new_oid)


def fail_every_state_ref_push(
    monkeypatch: pytest.MonkeyPatch, error: protocol.ClaimError, *, lands: bool = False
) -> None:
    """Every push of the state ref ends in `error`, the push itself made first
    when `lands` -- a lost answer after the remote advanced."""
    real_push = store.GitPushTransport.push

    def push_then_fail(
        transport: store.GitPushTransport,
        *,
        worktree: Path,
        remote: str,
        ref: str,
        new_oid: protocol.ObjectId,
    ) -> None:
        if lands:
            real_push(transport, worktree=worktree, remote=remote, ref=ref, new_oid=new_oid)
        raise error

    monkeypatch.setattr(store.GitPushTransport, "push", push_then_fail)


def refuse_every_state_write(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every transition the store would commit is refused before anything is written."""

    def refuse_the_write(**_arguments: object) -> protocol.ClaimState:
        raise protocol.ClaimUnavailableError("the store refuses")

    monkeypatch.setattr(store, "commit_transition", refuse_the_write)


def fail_git_subprocesses_carrying(
    monkeypatch: pytest.MonkeyPatch, *required_arguments: str, stderr: bytes
) -> None:
    """Every git subprocess runs for real except the ones whose arguments carry
    all of `required_arguments`, which exit 1 with `stderr`."""
    real_run_captured = process.run_captured

    def fake_run_captured(arguments: list[str]) -> process.CapturedResult:
        if all(argument in arguments for argument in required_arguments):
            return process.CapturedResult(exit_status=1, stdout=b"", stderr=stderr)
        return real_run_captured(arguments)

    monkeypatch.setattr(store.process, "run_captured", fake_run_captured)


def unrelated_racer_commit(worktree: Path, remote: Path) -> str:
    """Pushes one commit carrying the current state tree unchanged -- a
    writer whose own change is unrelated to the transition it races."""
    current = state_ref_tip(remote)
    if current is None:
        raise AssertionError(f"no state ref to race in {remote}")
    tree = real_git(worktree, "rev-parse", f"{current}^{{tree}}").stdout.strip()
    racer = commit_tree(
        worktree, tree=tree, parent=protocol.ObjectId(current), message="unrelated racer"
    )
    real_git(worktree, "push", str(remote), f"{racer}:{store.STATE_REF}")
    return racer


def publish_claims_from_a_second_clone(
    landing_clone: Path,
    remote: Path,
    intents: tuple[protocol.ClaimIntent, ...],
    *,
    claimed_at: str | None = None,
) -> protocol.ClaimState:
    """Publish fixture claims without stamping or anchoring the landing clone.

    `claimed_at` dates the claim commits, which `aco status` reads each claim's age from."""
    seed = Path(tempfile.mkdtemp(prefix="seed-", dir=landing_clone.parent))
    real_git(landing_clone.parent, "clone", "-q", str(remote), str(seed))
    observed = seed.resolve() != landing_clone.resolve()
    expected = True
    assert observed == expected
    observed = (
        real_git(seed, "rev-parse", "--absolute-git-dir").stdout
        != real_git(landing_clone, "rev-parse", "--absolute-git-dir").stdout
    )
    assert observed == expected
    store.bootstrap(worktree=seed, remote=str(remote))
    with patch.dict(os.environ, {"GIT_COMMITTER_DATE": claimed_at} if claimed_at else {}):
        for intent in intents:
            store.commit_transition(
                observed=fresh_observation(seed, remote),
                subject=store.transition_subject("claim", intent.identity, intent.branch),
                intent=intent,
            )
    return store.peek_state(worktree=seed, remote=str(remote))


def twin_claim_key(original: protocol.ClaimIntent) -> str:
    return f"{protocol.claim_key(original.identity, original.branch)}-twin"


def push_claim_record(
    remote: Path, worktree: Path, *, source_key: str, key: str, edit: Callable[[str], str]
) -> None:
    """Write `claims/<key>.toml` into the state ref as `edit` of `claims/<source_key>.toml`
    -- a state no command writes, such as a second record on one identity
    (`aco status` calls it a CONFLICT) or a claim opened outside the ref's history."""
    tip = state_ref_tip(remote)
    assert tip is not None
    real_git(worktree, "fetch", "-q", str(remote), store.STATE_REF)
    record = real_git(remote, "cat-file", "-p", f"{tip}:claims/{source_key}.toml").stdout
    edited = blob(worktree, edit(record).encode())
    entries = {
        line.split("\t")[1]: line.split()[2]
        for line in real_git(remote, "ls-tree", f"{tip}:claims").stdout.splitlines()
    }
    claims = raw_tree(
        worktree,
        [("100644", "blob", oid, name) for name, oid in {**entries, f"{key}.toml": edited}.items()],
    )
    top = [line.split(maxsplit=3) for line in real_git(remote, "ls-tree", tip).stdout.splitlines()]
    tree = raw_tree(
        worktree,
        [(mode, kind, claims if name == "claims" else oid, name) for mode, kind, oid, name in top],
    )
    commit = commit_tree(worktree, tree=tree, parent=protocol.ObjectId(tip), message="edited claim")
    real_git(worktree, "push", "-q", str(remote), f"{commit}:{store.STATE_REF}")


def fake_object_id(seed: str) -> protocol.ObjectId:
    """A well-formed 40-character git object id, deterministic in `seed`: only its shape,
    never its content-addressing, matters to a test that never pushes it through real git."""
    return protocol.ObjectId(hashlib.sha1(seed.encode(), usedforsecurity=False).hexdigest())


class UnusedItemWriter:
    """`ItemWriter` for a test that only ever reads: any write reaching it is
    the test's own defect, not a behaviour under test, so it fails loud by
    name rather than silently succeeding at plumbing nothing asked for."""

    def write_item(
        self,
        item_id: str,
        *,
        expected: protocol.ObjectId | None,
        content: bytes,
        store_expected: Mapping[str, protocol.ObjectId] | None,
        parent_pin: protocol.ItemPin | None,
    ) -> protocol.ObjectId:
        del expected, content, store_expected, parent_pin
        raise AssertionError(f"unexpected write to item {item_id}")

    def close_item(
        self,
        item_id: str,
        *,
        number: int,
        expected: protocol.ObjectId,
        content: bytes,
        store_expected: Mapping[str, protocol.ObjectId] | None,
    ) -> protocol.ObjectId:
        del number
        return self.write_item(
            item_id,
            expected=expected,
            content=content,
            store_expected=store_expected,
            parent_pin=None,
        )


def item_oids(item_files: Mapping[str, bytes]) -> dict[str, protocol.ObjectId]:
    """Fabricated oids keyed as `store` keys `ClaimState.items`: only the
    file names that name an item."""
    named = {filename: protocol.item_id_of_filename(filename) for filename in item_files}
    return {
        item_id: fake_object_id(filename)
        for filename, item_id in named.items()
        if item_id is not None
    }


class RecordFields(TypedDict, total=False):
    """The keywords of `item_record`, for a builder that forwards them."""

    title: str
    state: str
    kind: str
    parent: str | None
    labels: tuple[str, ...]
    blocked_by: tuple[str, ...]
    closed_at: str | None


def item_record(
    *,
    title: str = "Karte",
    state: str = "open",
    kind: str = "task",
    parent: str | None = None,
    labels: tuple[str, ...] = (),
    blocked_by: tuple[str, ...] = (),
    closed_at: str | None = None,
) -> dict[str, object]:
    record: dict[str, object] = {
        "title": title,
        "state": state,
        "kind": kind,
        "labels": list(labels),
        "blocked_by": list(blocked_by),
        "parent": parent,
        "created_at": "2026-09-10T00:00:00Z",
        "updated_at": "2026-09-15T00:00:00Z",
    }
    if closed_at is not None:
        record["closed_at"] = closed_at
    return record


def state_ref_body(
    prose: str,
    extra_toml: str = "",
    *,
    block_toml: str = MINIMAL_BLOCK_TOML,
    tables: dict[str, object] | None = None,
    **record: Unpack[RecordFields],
) -> str:
    """A valid state-ref item body whose prose line is `prose`, whose `[record]` is `record` over
    an open task's defaults and whose block is `block_toml` followed by `extra_toml`, then
    `tables`, the block's tables that hold dates, which TOML text cannot carry."""
    data = {
        **tomllib.loads(block_toml + extra_toml),
        **(tables or {}),
        "record": item_record(**record),
    }
    return block_body(body.render_block(data).removesuffix("\n"), before=f"{prose}\n\n")


def state_ref_item_file(
    *entries: dict[str, object], title: str = "Karte", **block_entries: object
) -> bytes:
    """A state-ref item file: `entries` as its lines, `block_entries` beside them and its
    `[record]` table of an open task."""
    data = {
        **tomllib.loads(MINIMAL_BLOCK_TOML),
        **block_entries,
        "expectation": list(entries),
        "record": item_record(title=title, state="open", kind="task"),
    }
    return block_body(body.render_block(data).removesuffix("\n")).encode()


def decoded_item_record(
    *, state: body.RecordState = body.RecordState.OPEN, closed_at: str | None = None
) -> items.ItemRecord:
    """Item 1's decoded `[record]`, titled `Karte`: what the state-ref store
    composes into a body it writes."""
    return items.ItemRecord(
        number=1,
        title="Karte",
        state=state,
        kind="task",
        labels=(),
        blocked_by=(),
        parent=None,
        origin=None,
        created_at="2026-10-01T00:00:00Z",
        updated_at="2026-10-03T00:00:00Z",
        closed_at=closed_at,
    )


def push_item_tree(remote: Path, worktree_path: Path, item_files: dict[str, bytes]) -> str:
    """Push a state tree carrying `schema.toml` and `items/`,
    built through the exact plumbing `store.py` itself uses -- one blob per
    file, one `items/` subtree, one top-level tree, one commit -- never a
    hand-crafted archive or a bypass of `store.read_item_files`'s own read
    path."""
    item_entries = [
        ("100644", "blob", blob(worktree_path, content), name)
        for name, content in item_files.items()
    ]
    items_tree = raw_tree(worktree_path, item_entries)
    schema_blob = blob(worktree_path, protocol.serialize_empty_schema_toml().encode())
    return push_raw_state_tree(
        remote,
        worktree_path,
        [
            ("100644", "blob", schema_blob, "schema.toml"),
            ("040000", "tree", items_tree, "items"),
        ],
    )


def path_without_gh(tmp_path: Path) -> str:
    """A `PATH` carrying a real `git` and `bash` and nothing else -- proof
    that a run never shells out to `gh` under `storage = state-ref` rather
    than an assertion resting on a fake that could never have called it
    anyway; `bash` runs printed advice as printed."""
    bin_directory = tmp_path / "bin"
    bin_directory.mkdir()
    for tool in ("git", "bash"):
        executable = shutil.which(tool)
        assert executable is not None, f"this test needs a real {tool} on PATH to symlink"
        (bin_directory / tool).symlink_to(executable)
    return str(bin_directory)


def seed_state_ref_checkout(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    bare_remote: Path,
    worktree_path: Path,
    item_files: dict[str, bytes],
) -> None:
    """Pin `worktree_path` to `storage = "state-ref"` over `bare_remote` with `item_files`
    seeded on the state ref and `origin/HEAD` set, make it this run's cwd, and leave no `gh` on
    `PATH`."""
    push_item_tree(bare_remote, worktree_path, item_files)
    real_git(worktree_path, "remote", "add", "origin", f"file://{bare_remote}")
    real_git(worktree_path, "push", "origin", "main")
    real_git(worktree_path, "remote", "set-head", "origin", "main")
    write_repository_config(worktree_path, 'storage = "state-ref"\ncanonical_remote = "origin"\n')
    stub_board_config_tracked(monkeypatch)
    monkeypatch.setenv("PATH", path_without_gh(tmp_path))
    monkeypatch.chdir(worktree_path)


SEEDED_ITEM_ID = "aco-000001"

type SeedItem = Callable[[bytes], None]


@pytest.fixture
def seed_item(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bare_remote: Path, worktree: Path
) -> SeedItem:
    """Pins the checkout to `storage = "state-ref"` over `bare_remote`, with no `gh` on `PATH`,
    and seeds the state ref with item `SEEDED_ITEM_ID` holding the given bytes."""

    def seed(content: bytes) -> None:
        seed_state_ref_checkout(
            monkeypatch, tmp_path, bare_remote, worktree, {f"{SEEDED_ITEM_ID}.md": content}
        )

    return seed


LANE_BRANCH = "codex/state-ref-claim"


def enter_claim_lane(
    monkeypatch: pytest.MonkeyPatch,
    worktree: Path,
    branch: str = LANE_BRANCH,
    *,
    name: str = "lane",
) -> str:
    """A real linked worktree on the new `branch` as this run's checkout and
    cwd, answering its head. The pin is committed first (an empty commit
    when it is), so the lane carries it and `claim` finds it clean."""
    real_git(worktree, "add", ".aco/board.toml")
    real_git(worktree, "commit", "-q", "--allow-empty", "-m", "pin state-ref storage")
    lane = worktree.parent / name
    real_git(worktree, "worktree", "add", "-q", "-b", branch, str(lane))
    monkeypatch.chdir(lane)
    return head_sha(lane)


def stored_item_file(remote: Path, worktree: Path, item_id: str) -> bytes:
    """The bytes of `item_id`'s file on the state ref `remote` holds, as `worktree` fetches it."""
    state = store.fetch_state(worktree=worktree, remote=f"file://{remote}")
    assert state.tip is not None
    return store.read_item_files(worktree, state.tip)[f"{item_id}.md"]


def at(moment: str) -> int:
    return int(datetime.fromisoformat(moment).replace(tzinfo=UTC).timestamp())


def push_release_commit(
    monkeypatch: pytest.MonkeyPatch, worktree: Path, remote: Path, message: str, committed_at: int
) -> None:
    """Append a commit of `message`, dated `committed_at` (Unix seconds), to the state ref of
    `remote`, on the tree its tip already holds."""
    tip = state_ref_tip(remote)
    assert tip is not None
    real_git(worktree, "fetch", "-q", str(remote), store.STATE_REF)
    monkeypatch.setenv("GIT_COMMITTER_DATE", f"@{committed_at} +0000")
    commit = commit_tree(
        worktree, tree=f"{tip}^{{tree}}", parent=protocol.ObjectId(tip), message=message
    )
    real_git(worktree, "push", "-q", str(remote), f"{commit}:{store.STATE_REF}")


def release_message(trailers: tuple[str, ...]) -> str:
    return "\n".join(["release lane", "", *trailers])


def push_release_commits(
    monkeypatch: pytest.MonkeyPatch,
    worktree: Path,
    remote: Path,
    lanes: Iterable[tuple[int, LaneRecord]],
) -> None:
    """Append one release commit per `(committed_at, record)` of `lanes` to the state ref."""
    for committed_at, lane in lanes:
        message = release_message(lane.trailers())
        push_release_commit(monkeypatch, worktree, remote, message, committed_at)


def stats(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int | str | None, str, str]:
    result = run_cli(["stats", *arguments], capsys)
    return result.status, result.stdout, result.stderr


def expected_reset_bundle(export_dir: Path, clone: Path, tip: str) -> Path:
    return export_dir / (
        f"aco-state-{clone.name}-{FROZEN_CLI_NOW.date().isoformat()}-{tip[:12]}.bundle"
    )


def total(value: int | None, n: int, unknown: int) -> dict[str, object]:
    """A figure of `aco stats --json`: a total over `n` lanes, `unknown` lanes stating none."""
    return {"total": value, "n": n, "unknown": unknown}


class StateRefOperation(StrEnum):
    """The `StateRefBoard` writes that compose a body's `[record]` table."""

    CREATE = "create"
    UPDATE = "update"
    CLOSE = "close"


STATE_REF_ITEM_ID = "aco-0a1b2c"


class _CapturingItemWriter:
    """An `ItemWriter` that keeps the bytes of the last item it was handed."""

    def __init__(self) -> None:
        self.content = b""

    def write_item(
        self, item_id: str, *, content: bytes, **_arguments: object
    ) -> protocol.ObjectId:
        self.content = content
        return protocol.ObjectId(BASE)

    def close_item(
        self, item_id: str, *, content: bytes, **_arguments: object
    ) -> protocol.ObjectId:
        self.content = content
        return protocol.ObjectId(BASE)


def written_state_ref_body(raw: str, operation: StateRefOperation) -> str:
    """The body `StateRefBoard` writes for `raw` under `operation`: `raw` is the new
    item's body for a create, else the stored body of the one item the board holds."""
    writer = _CapturingItemWriter()
    stored = (
        {} if operation is StateRefOperation.CREATE else {f"{STATE_REF_ITEM_ID}.md": raw.encode()}
    )
    board = state_board.StateRefBoard(
        repository=forge.RepositoryId("file", ("acme",), "items"),
        default_branch="main",
        item_files=stored,
        item_oids={STATE_REF_ITEM_ID: protocol.ObjectId(BASE)},
        writer=writer,
    )
    number = items.item_number(STATE_REF_ITEM_ID)
    match operation:
        case StateRefOperation.CREATE:
            board.create_item(
                board.compose_item(title="Karte", body=raw, kind=ItemKind.TASK, parent=None)
            )
        case StateRefOperation.UPDATE:
            board.update_item_body(number, raw, replacing=raw)
        case StateRefOperation.CLOSE:
            board.close_item(number)
    return writer.content.decode()
