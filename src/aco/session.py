"""One command run's static repository facts.

`session` owns the composition root: `run_context` and its forge builders.

A `RunContext` answers the questions every store and forge command asks
about the checkout it runs in -- its toplevel, its tracked board
configuration, the canonical remote and where that remote points, the forge
repository it names, the default branch, the trunk, the forge itself, and
its one observation of `refs/aco/state`. Each fact is
read the first time a command asks for it and held for the rest of that run,
never before: a command that refuses early, or never needs a fact, never
pays the git, filesystem, or `gh` read behind it.

One context stands for one directory. `for_directory` answers for another
checkout (`start`'s freshly created worktree, `rescope`'s checkout resolved
from its own paths); `fresh` re-reads the same
directory from scratch (`land`'s delegated release takes one rather than
reusing a context it already read from); `observed_afresh` drops exactly its state-ref
observation and the forge built from it, and keeps every other fact it read
-- toplevel, board configuration, remote, forge repository, default
branch, trunk -- so the next ask re-reads only the state ref.
"""

import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import cast

from . import (
    body,
    checkout,
    forge,
    github,
    github_probe,
    github_search,
    protocol,
    state_board,
    store,
    workboard,
)

ForgeBuilder = Callable[["RunContext"], forge.ForgeReader]


@dataclass(frozen=True)
class _StoreItemWriter:
    """`state_board.ItemWriter`, implemented over `store`: the
    one place this tool hashes an item's finished bytes into a blob and
    writes it through one CAS transition -- an `ItemWriteIntent`,
    or for a close an `ItemCloseIntent`.
    `state_board.py` itself may not import `store` (Layers contract), so
    this class owns both git steps of a state-ref item write: `_item_write`
    hashes the blob, `_commit` publishes it through the CAS transition.
    """

    context: RunContext

    def write_item(
        self,
        item_id: str,
        *,
        expected: protocol.ObjectId | None,
        content: bytes,
        store_expected: Mapping[str, protocol.ObjectId] | None,
        parent_pin: protocol.ItemPin | None,
    ) -> protocol.ObjectId:
        return self._commit(
            self._item_write(item_id, expected, content, store_expected, parent_pin)
        )

    def close_item(
        self,
        item_id: str,
        *,
        number: int,
        expected: protocol.ObjectId,
        content: bytes,
        store_expected: Mapping[str, protocol.ObjectId] | None,
    ) -> protocol.ObjectId:
        write = self._item_write(item_id, expected, content, store_expected, None)
        return self._commit(protocol.ItemCloseIntent(write, protocol.IssueIdentity(number)))

    def _item_write(
        self,
        item_id: str,
        expected: protocol.ObjectId | None,
        content: bytes,
        store_expected: Mapping[str, protocol.ObjectId] | None,
        parent_pin: protocol.ItemPin | None,
    ) -> protocol.ItemWriteIntent:
        return protocol.ItemWriteIntent(
            item_id=item_id,
            expected=expected,
            new_oid=store.hash_blob(self.context.toplevel, content),
            operation_id=uuid.uuid4().hex,
            store_expected=store_expected,
            parent_pin=parent_pin,
        )

    def _commit(
        self, intent: protocol.ItemWriteIntent | protocol.ItemCloseIntent
    ) -> protocol.ObjectId:
        """Publishes `intent`, then returns the blob this write itself
        submitted: after a lost response the confirmed state may already carry
        another writer's later blob for the item, which is not this write's."""
        self.context.transition(store.TransitionSubject(f"write item {intent.item_id}"), intent)
        written = intent.write if isinstance(intent, protocol.ItemCloseIntent) else intent
        return written.new_oid


def _state_ref_forge(context: RunContext) -> state_board.StateRefBoard:
    """The `state-ref` storage pin's forge: repository
    identity and default branch from `context` (host-neutral, the canonical
    remote's recorded `HEAD`),
    item content and blob oids read once through
    `store.read_item_files`/`ClaimState.items` of `context.observation` --
    the very snapshot the command's own checks read -- and a
    write port over that same `store` (`_StoreItemWriter`) -- this is the
    one place `state_board.StateRefBoard` is ever handed live data or a way
    to write it, since the Layers contract keeps that module from reaching
    `store` itself. It reads and writes through `context`'s own worktree:
    `start` hands it a context for the freshly
    created worktree, so the worktree-scoped claim never reads a
    caller-checkout snapshot observed before that worktree existed."""
    repository = context.repository_id
    default_branch = context.default_branch
    state = context.observation
    item_files = {} if state.tip is None else store.read_item_files(context.toplevel, state.tip)
    return state_board.StateRefBoard(
        repository=repository,
        default_branch=default_branch,
        item_files=item_files,
        item_oids=state.items,
        writer=_StoreItemWriter(context),
    )


def build_forge(context: RunContext) -> forge.ForgeReader:
    """The forge adapter for `context`'s own `storage` pin,
    never chosen by the canonical remote's host: `github` (the default)
    builds `github.GitHubForge`; `state-ref` builds
    `state_board.StateRefBoard` from the state ref's own `items/` tree."""
    if context.config.storage is body.Storage.STATE_REF:
        return _state_ref_forge(context)
    return github.GitHubForge(context.repository_id)


def utc_today() -> date:
    return datetime.now(UTC).date()


def utc_now() -> datetime:
    return datetime.now(UTC)


def run_context(repo: forge.RepositoryId | None) -> RunContext:
    """This run's root context, built once the command is known to need a
    repository at all."""
    return RunContext(
        repo,
        build_forge=build_forge,
        ruling_search=github_search.GitHubRulingSearch(github.bounded_command),
        board_probe=github_probe.GitHubBoardProbe(github.response_command),
    )


class RepoMeaninglessUnderStateRefError(protocol.ClaimUnavailableError):
    """`--repo` under `storage = "state-ref"`, typed so
    `aco brief`'s `--json` can report `invalid_usage` instead of its own
    generic `unavailable` bucket for every other forge-resolution refusal."""


def board_config(toplevel: Path) -> workboard.BoardConfig:
    """The repository's board configuration, refused before
    `workboard.load_config` ever runs when `.aco/board.toml` is not
    actually tracked by git: a `.gitignore` that ignores every
    dot-directory keeps a freshly written pin off every worktree unless it
    is force-added, and the prior silent `storage = github` default then
    surfaced as the unrelated "no forge adapter for host ..." the moment a
    forge command resolved a non-GitHub canonical remote. Reads `toplevel`
    explicitly, never the calling process's own cwd:
    `rescope` passes its own resolved checkout, so a foreign cwd can never
    wrongly deny a valid config or bless an untracked one. A file absent
    altogether is no repair `git add -f` could make:
    `_absent_board_config_refusal` names the repair instead."""
    if not checkout.path_is_tracked(workboard.CONFIG_PATH.as_posix(), directory=toplevel):
        if not (toplevel / workboard.CONFIG_PATH).exists():
            raise protocol.ClaimUnavailableError(_absent_board_config_refusal(toplevel))
        raise protocol.ClaimUnavailableError(
            f"{workboard.CONFIG_PATH} is not tracked in this checkout, so its "
            f"storage pin cannot be trusted: git add -f {workboard.CONFIG_PATH}"
        )
    return workboard.load_config(toplevel / workboard.CONFIG_PATH)


@dataclass(frozen=True)
class _TrunkBoardConfiguration:
    """The trunk's committed `board.toml` text, and the trunk it was read from."""

    trunk: str
    text: str

    def parsed(self) -> workboard.BoardConfig:
        return workboard.parse_config(self.text, Path(f"{self.trunk}:{workboard.CONFIG_PATH}"))


def _trunk_board_configuration(
    remote: str, toplevel: Path, revision: str | None
) -> _TrunkBoardConfiguration | None:
    """`remote`'s trunk's committed board configuration in the checkout at
    `toplevel` as the last fetch left it, the ref `RunContext.trunk_ref`
    resolves, or `revision`'s when one is named -- never the checkout's own copy.
    `None` when no trunk resolves or it holds none; a configuration git fails to
    read is a git failure."""
    trunk = revision
    if trunk is None:
        try:
            trunk = checkout.trunk_ref(remote, directory=toplevel)
        except checkout.TrunkUnknownError:
            return None
    text = checkout.file_at_revision(
        workboard.CONFIG_PATH.as_posix(), revision=trunk, directory=toplevel
    )
    if text is None:
        return None
    return _TrunkBoardConfiguration(trunk, text)


@dataclass(frozen=True)
class LaneSharedEntry:
    """One `lane_shared` entry, and whether it names a path the trunk tracks:
    a file it tracks, or a directory (an entry ending `/`) with a tracked path
    below it. A bare directory or a missing file grants nothing."""

    path: str
    tracked: bool


@dataclass(frozen=True)
class LaneSharedUnavailable:
    """The trunk's committed board configuration is defective:
    a newer aco's key, an invalid value. Only the lane-shared answer is lost."""

    defect: str


LaneSharedReading = tuple[LaneSharedEntry, ...] | LaneSharedUnavailable


def trunk_lane_shared_reading(
    remote: str, toplevel: Path, *, revision: str | None = None
) -> LaneSharedReading:
    """The lane-shared entries the trunk's committed
    board configuration names (`_trunk_board_configuration`), as `status` and
    `brief` show them: each entry beside whether the trunk
    tracks a path it names, or the defect that keeps the trunk's configuration
    from naming any -- reported by these orientation reads rather than
    stopping them. Only the trunk's copy is read, so a lane cannot change
    the list by editing its worktree's `board.toml`. A release reads the
    copy of the commit it merged onto, `revision`, as that trunk (PIN-66)."""
    configuration = _trunk_board_configuration(remote, toplevel, revision)
    if configuration is None:
        return ()
    try:
        entries = configuration.parsed().lane_shared
    except protocol.ClaimError as defect:
        return LaneSharedUnavailable(str(defect))
    return _lane_shared_entries(entries, trunk=configuration.trunk, toplevel=toplevel)


def lane_shared_covers(reading: LaneSharedReading, path: str) -> bool:
    """Whether a lane-shared `reading` grants `path`: a tracked file entry
    equals it or a tracked directory entry is its prefix; never when the
    trunk's configuration is unavailable."""
    if isinstance(reading, LaneSharedUnavailable):
        return False
    return any(
        entry.tracked and workboard.repository_path_entry_covers(entry.path, path)
        for entry in reading
    )


def _scope_covers(scope: tuple[str, ...], path: str) -> bool:
    parts = PurePosixPath(path).parts
    return any(
        parts[: len(PurePosixPath(entry).parts)] == PurePosixPath(entry).parts for entry in scope
    )


def paths_outside_claim(
    scope: tuple[str, ...], lane_shared: LaneSharedReading, paths: Iterable[str]
) -> tuple[str, ...]:
    """The `paths` neither a `scope` entry (equal, or an ancestor directory)
    nor a lane-shared entry covers, in the order given: the one decider of
    what a claim leaves uncovered, which `brief`, the landing check and a
    claim's held paths share."""
    return tuple(
        path
        for path in paths
        if not _scope_covers(scope, path) and not lane_shared_covers(lane_shared, path)
    )


def uncovered_paths(
    scope: tuple[str, ...], paths: Iterable[str], lane_shared: Callable[[], LaneSharedReading]
) -> tuple[str, ...]:
    """The `paths` a claim's `scope` and the trunk's lane-shared entries leave
    uncovered (LAND-88). The `lane_shared` reader runs only when the scope
    alone leaves a path uncovered."""
    outside = paths_outside_claim(scope, (), paths)
    return paths_outside_claim(scope, lane_shared(), outside) if outside else ()


def _lane_shared_entries(
    entries: tuple[str, ...], *, trunk: str, toplevel: Path
) -> tuple[LaneSharedEntry, ...]:
    """Each `lane_shared` entry beside whether `trunk` tracks a path it names
    in the checkout at `toplevel`, as `workboard.repository_path_entry_covers` decides."""
    if not entries:
        return ()
    trunk_files = checkout.versioned_paths(directory=toplevel, revision=trunk)
    return tuple(
        LaneSharedEntry(
            entry,
            any(workboard.repository_path_entry_covers(entry, tracked) for tracked in trunk_files),
        )
        for entry in entries
    )


def _absent_board_config_refusal(toplevel: Path) -> str:
    """The repair for a checkout at `toplevel` with no board configuration
    at all. With none to name it, the canonical remote is the default one:
    unconfigured, it refuses by name. When its trunk tracks the
    configuration, a branch whose merge base with that trunk tracks it too
    removed the file itself and restores it -- also after a
    newer trunk was fetched, which a merge could not restore, since the
    branch's own removal wins; any other branch was cut before
    the adoption and only needs the trunk merged in. Otherwise --
    including a trunk that does not resolve, which tracks nothing -- the
    repository was never adopted."""
    remote = workboard.BoardConfig().canonical_remote
    unconfigured = checkout.unconfigured_remote_refusal(remote, directory=toplevel)
    if unconfigured is not None:
        return unconfigured
    trunk = _trunk_tracking_board_config(remote, toplevel)
    if trunk is None:
        return (
            f"{workboard.CONFIG_PATH} does not exist in this checkout; merge a pull request "
            f"adding only {workboard.CONFIG_PATH} into the default branch first, without aco "
            "(fetch first if the default branch may already carry it)"
        )
    trunk_name = trunk.removeprefix("refs/remotes/")
    if _branch_removed_board_config(trunk, toplevel):
        return (
            f"{workboard.CONFIG_PATH} was removed on this branch; restore it with "
            f"git checkout {trunk_name} -- :/{workboard.CONFIG_PATH}"
        )
    return (
        f"{workboard.CONFIG_PATH} does not exist in this checkout, but {trunk_name} "
        f"tracks it; merge {trunk_name} into this branch"
    )


def _branch_removed_board_config(trunk: str, toplevel: Path) -> bool:
    """Whether the checkout's branch once held the board configuration from
    `trunk`: their merge base tracks it."""
    base = checkout.merge_base("HEAD", trunk, directory=toplevel)
    return base is not None and checkout.path_is_tracked(
        workboard.CONFIG_PATH.as_posix(), directory=toplevel, revision=base
    )


def _trunk_tracking_board_config(remote: str, toplevel: Path) -> str | None:
    """`remote`'s trunk as the last fetch left it, read without fetching,
    when it tracks the board configuration; `None` when it does not, or
    does not resolve and so tracks nothing."""
    try:
        trunk = checkout.trunk_ref(remote, directory=toplevel)
    except checkout.TrunkUnknownError:
        return None
    if checkout.path_is_tracked(
        workboard.CONFIG_PATH.as_posix(), directory=toplevel, revision=trunk
    ):
        return trunk
    return None


def refuse_unsupported_forge_host(location: checkout.RemoteLocation) -> None:
    """The GitHub-storage forge target's precondition beyond Erwartung 6:
    GitHub is the one forge adapter reached by host, so a canonical remote
    on any other host refuses by name here, before ever asking `gh`. Never
    reached under `storage = "state-ref"`, where a non-GitHub
    canonical remote is no error."""
    if location.host != github.GITHUB_HOST:
        raise protocol.ClaimUnavailableError(f"no forge adapter for host {location.host}")


def refuse_canonical_remote_mismatch(
    forge_target: forge.RepositoryId, location: checkout.RemoteLocation
) -> None:
    """Every GitHub forge target's shared refusal (Erwartung 6): `--repo`,
    or whatever `discover_repository` resolved, must name the same
    repository the canonical remote's own URL points at, or nothing is read
    or written."""
    if (forge_target.host, forge_target.path) != (location.host, location.path):
        raise protocol.ClaimUnavailableError(
            f"forge target {forge_target.path} does not match canonical remote "
            f"{location.path}; run aco from that repository's checkout"
        )


# The facts a `RunContext` holds that stand on its one state-ref
# observation rather than on the checkout: `observed_afresh` drops exactly
# these and keeps every other fact it read.
_OBSERVATION_BOUND_FACTS = frozenset({"observation", "forge"})

# The facts a `RunContext` resolves from the canonical remote's recorded
# `HEAD`: a fetch may record or move it, so `_fetch_canonical_remote_once`
# drops these once it fetched and never keeps one read before.
_RECORDED_HEAD_FACTS = frozenset({"trunk_ref", "recorded_default_branch"})


class RunContext:
    """The static facts of one command run in one directory, each read
    lazily and held once read (see the module docstring).

    `directory` is the checkout this context answers for, or `None` for
    the calling process's own cwd. `build_forge` turns this context's facts
    into the storage pin's forge adapter; the context holds what it builds.
    `today` is the run's clock; `rule` reads its one date from it. `now` is the run's
    timestamp clock; a release reads its wall time from it.
    `ruling_search` is the forge's search for rulings, which `ask` and `read_rulings` read.
    `board_probe` is the forge's cheap change check, which `aco wait` reads.
    """

    def __init__(  # noqa: PLR0913 - one port per reach of the forge; a record would only wrap them
        self,
        repo: forge.RepositoryId | None,
        *,
        build_forge: ForgeBuilder,
        ruling_search: forge.RulingSearch,
        board_probe: forge.BoardProbe,
        directory: Path | None = None,
        today: Callable[[], date] = utc_today,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self.repo = repo
        self.directory = directory
        self.today = today
        self.now = now
        self.ruling_search = ruling_search
        self.board_probe = board_probe
        self._forge_builder = build_forge
        self._fetched_trunk_remote: str | None = None

    def for_directory(self, directory: Path, *, is_toplevel: bool = False) -> RunContext:
        """A context for another checkout of the same run (`start`'s
        created worktree, `rescope`'s resolved checkout): nothing this
        context read carries over. `is_toplevel` says the caller already
        resolved `directory` as its checkout's toplevel (`rescope`), so the
        child holds it as read instead of asking git a second time."""
        child = RunContext(
            self.repo,
            build_forge=self._forge_builder,
            directory=directory,
            today=self.today,
            now=self.now,
            ruling_search=self.ruling_search,
            board_probe=self.board_probe,
        )
        if is_toplevel:
            child.toplevel = directory
        return child

    def fresh(self) -> RunContext:
        """The same directory with nothing read yet (`land`'s delegated
        release). The run's trunk fetch is no read and carries over with the
        remote it fetched, so
        the fresh context resolves the trunk anew without fetching that
        remote a second time, yet fetches the canonical remote its reread
        configuration names when that is another."""
        child = RunContext(
            self.repo,
            build_forge=self._forge_builder,
            directory=self.directory,
            today=self.today,
            now=self.now,
            ruling_search=self.ruling_search,
            board_probe=self.board_probe,
        )
        child._fetched_trunk_remote = self._fetched_trunk_remote
        return child

    def observed_afresh(self) -> RunContext:
        """The same directory still holding every static fact this context
        read, with its observation of `refs/aco/state` -- and the forge
        built from it -- dropped, so the next ask fetches the state ref
        again (`start` once its trunk fetch is done, CAS-55) without
        reading any static fact twice."""
        child = self.fresh()
        vars(child).update(
            (fact, value)
            for fact, value in vars(self).items()
            if fact not in _OBSERVATION_BOUND_FACTS
        )
        return child

    @cached_property
    def toplevel(self) -> Path:
        """The checkout's toplevel, and the directory every store read runs
        git in: git lists and archives a state tree relative to its own
        working directory, so a read from a subdirectory would see an empty
        tree. Without a working tree there is no configuration to
        read, so the command refuses rather than running on guessed
        defaults."""
        try:
            return Path(
                checkout.git_output(["rev-parse", "--show-toplevel"], directory=self.directory)
            )
        except protocol.ClaimError as error:
            raise protocol.ClaimUnavailableError(
                "this command reads the repository's configuration from "
                f"{workboard.CONFIG_PATH} and needs a checkout (a shallow one is "
                f"enough): {error}"
            ) from error

    @cached_property
    def config(self) -> workboard.BoardConfig:
        return board_config(self.toplevel)

    @property
    def canonical_remote(self) -> str:
        return self.config.canonical_remote

    @cached_property
    def remote_location(self) -> checkout.RemoteLocation:
        """The canonical remote's configured URL, parsed host-neutrally --
        read only when a forge target is resolved, so a
        forge-free command never errs on a non-GitHub canonical remote."""
        return checkout.parse_remote_location(self.canonical_remote_url)

    @cached_property
    def _unconfigured_canonical_remote_refusal(self) -> str | None:
        """`checkout.unconfigured_remote_refusal`'s answer for the canonical
        remote, asked once per context.
        `configured_canonical_remote` refuses on it before the remote's URL,
        state ref, trunk, fetch, `default_branch`, `claim`'s checkout check,
        `bootstrap` and `reset`; `recorded_default_branch`, the offline
        checks' read, answers `None` on it instead and leaves `None` to
        each check's own rule."""
        return checkout.unconfigured_remote_refusal(self.canonical_remote, directory=self.directory)

    @property
    def configured_canonical_remote(self) -> str:
        """The canonical remote's name, refused by name when the checkout
        does not configure it."""
        self.refuse_unconfigured_canonical_remote()
        return self.canonical_remote

    def refuse_unconfigured_canonical_remote(self) -> None:
        """Refuse by name when the checkout does not configure the
        canonical remote."""
        refusal = self._unconfigured_canonical_remote_refusal
        if refusal is not None:
            raise protocol.ClaimError(refusal)

    @cached_property
    def canonical_remote_url(self) -> str:
        """The canonical remote's configured URL, as git records it: the
        URL a forge target is compared against and discovered from."""
        return checkout.remote_url(self.configured_canonical_remote, directory=self.directory)

    @cached_property
    def remote_repository_id(self) -> forge.RepositoryId:
        """The repository the canonical remote's URL names, read without
        asking the forge: under `state-ref` its own host and path, under
        `github` the repository its GitHub URL names, refused by name when
        the host is not GitHub."""
        if self.config.storage is body.Storage.STATE_REF:
            return forge.RepositoryId(self.remote_location.host, (), self.remote_location.path)
        refuse_unsupported_forge_host(self.remote_location)
        return github.repository_id(self.remote_location.path)

    @cached_property
    def repository_id(self) -> forge.RepositoryId:
        """The repository this run's forge talks to, refused by name before
        any forge is built: under `state-ref` the
        canonical remote's own repository, with `--repo` meaningless;
        under `github` `--repo` or the discovered repository, which must
        match the canonical remote."""
        if self.config.storage is body.Storage.STATE_REF:
            if self.repo is not None:
                raise RepoMeaninglessUnderStateRefError(
                    "--repo is meaningless under storage = state-ref"
                )
            return self.remote_repository_id
        refuse_unsupported_forge_host(self.remote_location)
        target = (
            self.repo
            if self.repo is not None
            else github.discover_repository(
                remote_url=self.canonical_remote_url, directory=self.directory
            )
        )
        refuse_canonical_remote_mismatch(target, self.remote_location)
        return target

    @property
    def default_branch(self) -> str:
        """The default branch by provider: the canonical remote's recorded
        default branch under `state-ref`, where that remote is the forge,
        the forge's own answer under `github`. Under
        `state-ref` it holds nothing of its own, so the fetch that drops the
        recorded default branch drops this answer with it."""
        remote = self.configured_canonical_remote
        if self.config.storage is not body.Storage.STATE_REF:
            return self._forge_default_branch
        branch = self.recorded_default_branch
        if branch is None:
            raise protocol.ClaimUnavailableError(
                f"cannot resolve the default branch; run aco from a checkout with {remote}/HEAD set"
            )
        return branch

    @cached_property
    def _forge_default_branch(self) -> str:
        return self.forge.default_branch()

    @cached_property
    def recorded_default_branch(self) -> str | None:
        """The canonical remote's recorded default branch in this checkout,
        or `None` when none is recorded, it dangles, or the
        checkout does not configure that remote, whose leftover `HEAD`
        records nothing: the offline checks' default branch,
        each check keeping its own rule for `None` -- `rescope`'s names the
        unconfigured remote itself (RESC-21)."""
        if self._unconfigured_canonical_remote_refusal is not None:
            return None
        return checkout.recorded_default_branch(self.canonical_remote, directory=self.toplevel)

    @cached_property
    def trunk_ref(self) -> str:
        """The canonical remote's trunk ref in this checkout, as the last
        fetch left it, without fetching: the ref a command
        walks for landings or diffs a lane against."""
        return self._resolved_trunk_ref()

    def fetched_trunk_ref(self) -> str:
        """The canonical remote's trunk ref once this checkout fetched that
        remote -- at most once per run and remote: the ref `start` builds
        from and a `state-ref` landing's worktree cleanup judges. The
        recorded `HEAD` is read again after the fetch, never one held from
        before it, since a fetch may record or move it: the held trunk and
        recorded default branch are dropped before the resolution, so one
        that fails is asked again."""
        self._fetch_canonical_remote_once()
        return self.trunk_ref

    def fetched_default_branch_ref(self) -> str:
        """The default branch's tracking ref of the canonical remote once
        this checkout fetched that remote, sharing `fetched_trunk_ref`'s one
        fetch per run and remote: the ref `land` fast-forwards
        to and `release --merged` walks under `github`, named by the same
        `default_branch` their pull request checks compare against, so the
        forge's default branch counts even where the remote records no `HEAD`."""
        self._fetch_canonical_remote_once()
        return checkout.remote_tracking_ref(self.canonical_remote, self.default_branch)

    def _fetch_canonical_remote_once(self) -> None:
        remote = self.configured_canonical_remote
        if self._fetched_trunk_remote == remote:
            return
        checkout.fetch_remote(remote, directory=self.toplevel)
        self._fetched_trunk_remote = remote
        for fact in _RECORDED_HEAD_FACTS:
            self.__dict__.pop(fact, None)

    def _resolved_trunk_ref(self) -> str:
        return checkout.trunk_ref(self.configured_canonical_remote, directory=self.toplevel)

    @cached_property
    def forge(self) -> forge.ForgeReader:
        return self._forge_builder(self)

    @property
    def forge_writer(self) -> forge.ForgeWriter:
        """The same resolved forge, narrowed to its writing surface.
        The cast is honest, not a suppression: every adapter
        this tool builds -- `github.GitHubForge`, `state_board.StateRefBoard`
        (its `ItemWriter` injected by `_state_ref_forge`), and every test
        fake standing in for either -- already implements the full
        `ForgeWriter` surface, an unsupported operation as a method raising
        `forge.ForgeUnsupportedError`, never checked by `isinstance`."""
        return cast(forge.ForgeWriter, self.forge)

    @cached_property
    def observation(self) -> protocol.ClaimState:
        """This directory's one fetch of `refs/aco/state`, from
        its toplevel over the canonical remote: the state-ref board, every
        CLI check, and the run's first transition read this same snapshot. A
        failed fetch raises and is not held. After a transition it holds the
        state that transition wrote (`transition`); no command fetches again
        to judge its own write (`land` releases through `fresh`)."""
        return store.fetch_state(worktree=self.toplevel, remote=self.configured_canonical_remote)

    def for_lane_worktree(self, worktree: Path) -> RunContext:
        """A context for a lane worktree of this checkout that writes the
        claim store from there, so the lane's own fetch anchor and lineage
        stamp start at its claim (CAS-09): it holds `worktree` as its
        toplevel and this context's board configuration -- the main
        checkout's governs the store, never a lane's own -- and observes the
        state ref from the worktree itself."""
        child = self.for_directory(worktree, is_toplevel=True)
        child.config = self.config
        return child

    def transition(
        self,
        subject: store.TransitionSubject,
        intent: protocol.ClaimTransitionIntent,
    ) -> protocol.ClaimState:
        """Write one transition onto this run's observation of the state ref
        and hold the state it wrote as the new observation, so
        a second write of the same run (`cut`) applies to the first one's
        result instead of refusing against a snapshot it already moved."""
        written = store.commit_transition(
            observed=store.Observation(self.toplevel, self.canonical_remote, self.observation),
            subject=subject,
            intent=intent,
        )
        self.observation = written
        return written
