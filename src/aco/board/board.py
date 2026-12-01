"""The decision board's own rules, free of any transport.

`Board` reads aco's rows afresh from its `DecisionPort` and
writes one whole option card at a time through it, checking the card on
that write's own read of its item, with no concurrency state of its own.
`Boards` composes one or more `Board`s under their repo labels: it reads
every repo in parallel, isolating a failing repo to its own `RepoUnavailable`
entry, and owns the one write turn and drain shared across all of them --
including the single-repo case, so that lock never exists twice.
"""

import hashlib
import json
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial

from .. import expectations, inbox, item_step, rulings
from ..progress import Progress, ProgressUnavailable
from .ports import (
    CardChanged,
    CardDecision,
    CardLine,
    DecisionPort,
    DecisionResult,
    DecisionSourceUnavailableError,
    DecisionStatus,
    PostedCard,
    StepPost,
)

LINE_CHANGED = "Diese Zeile hat sich geändert, bitte neu laden"
STEP_CHANGED = "This step changed; reload."
SHUTTING_DOWN = "board is shutting down"


def wire_fingerprint(repo: str, item: int, line: expectations.OptionLine) -> str:
    """The fingerprint an option line carries across the wire (ABRD-35): it
    follows the item, the line's index and its card hash, which already covers
    every field the card shows, and binds the `repo` label it was read under
    (ABRD-21). The JSON API and `checked_card` share this one function, so a
    card identical in two configured repos never satisfies the other repo's
    check, even with the two labels swapped."""
    shown = json.dumps([repo, item, line.index, line.card_hash], ensure_ascii=False)
    return hashlib.sha256(shown.encode("utf-8", "surrogatepass")).hexdigest()


def step_fingerprint(repo: str, item: int, step: inbox.Step) -> str:
    """The fingerprint a step carries across the wire (ABRD-163): it follows the
    item, the step's text, its `since` and every stored field of its card, and binds the `repo`
    label it was read under, as `wire_fingerprint` does for a line. The JSON API
    and `checked_step` share this one function."""
    card = step.card
    shown = json.dumps(
        [
            repo,
            item,
            step.wait_text,
            step.since.isoformat(),
            card and item_step.step_table(card),
        ],
        ensure_ascii=False,
    )
    return hashlib.sha256(shown.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass(frozen=True)
class RepoSnapshot:
    name: str
    rows: tuple[rulings.Row, ...]
    """This repo's open items with expectation lines, in RUL-03's order."""
    progress: Progress | ProgressUnavailable | None = None
    """This repo's progress view; `None` when the source gave none."""
    steps: tuple[inbox.Step, ...] = ()
    """The members' steps waiting on the operator, newest `since` first, then by
    descending number."""


@dataclass(frozen=True)
class RepoUnavailable:
    name: str
    reason: str
    """The one sentence `DecisionSourceUnavailableError` carried for this repo."""


RepoReading = RepoSnapshot | RepoUnavailable


@dataclass(frozen=True)
class BoardReading:
    root: str
    """Where the repositories were looked for."""
    repos: tuple[RepoReading, ...]


class RepositoriesUnavailableError(Exception):
    """A scan found no usable repo set, or none holding the one a decision names."""


def all_repos_unavailable(readings: Sequence[RepoReading]) -> bool:
    """True once every configured repo's read failed and the board has nothing to show."""
    return all(isinstance(reading, RepoUnavailable) for reading in readings)


class Board:
    def __init__(self, decisions: DecisionPort) -> None:
        self._decisions = decisions

    def snapshot(self) -> inbox.Reading:
        """A fresh read of the source; raises `DecisionSourceUnavailableError`."""
        return self._decisions.reading()

    def recording(self, digest: str) -> bytes | None:
        """The stored recording `digest` names, or None."""
        return self._decisions.recording(digest)

    def decide_card(self, posted: PostedCard, repo: str) -> DecisionResult:
        """Write `posted` with one call unless it no longer reads as the card shown.

        The source reads the posted item once and runs `checked_card` on that
        read before it writes, so each hash written is the one the check
        compared. Callers serialize writes across every repo (`Boards`); this
        method itself holds no lock, so it must never run concurrently with
        another call on the same `Board`.
        """
        written = self._decisions.rule_card(posted.item, partial(checked_card, posted, repo))
        if isinstance(written, CardChanged):
            return DecisionResult(DecisionStatus.FAILED, LINE_CHANGED)
        return written

    def answer_step(self, posted: StepPost, repo: str) -> DecisionResult:
        """Write the answer `posted` carries unless the step no longer reads as
        shown: the source reads the item once and runs `checked_step` on that read
        before it writes. Callers serialize writes as for `decide_card`."""
        answered = self._decisions.answer_step(
            posted.item, posted.result, partial(checked_step, posted, repo)
        )
        if isinstance(answered, CardChanged):
            return DecisionResult(DecisionStatus.FAILED, STEP_CHANGED)
        return answered


def checked_card(
    posted: PostedCard, repo: str, lines: Sequence[expectations.ExpectationLine]
) -> CardDecision | None:
    """The posted card as a decision on the lines of its item just read, or None
    when it no longer reads as shown: every posted line must be an option line,
    each open one with its posted fingerprint. Open lines not posted stay open.
    A withdrawn line is no option line (ABRD-41). A posted line that is no
    longer open is the source's own refusal to make."""
    options = {line.index: line for line in lines if isinstance(line, expectations.OptionLine)}
    checked: list[CardLine] = []
    for posted_line in posted.lines:
        shown = options.get(posted_line.index)
        if shown is None or (
            expectations.is_open(shown)
            and wire_fingerprint(repo, posted.item, shown) != posted_line.fingerprint
        ):
            return None
        checked.append(CardLine(posted_line.index, shown.card_hash, posted_line.letter))
    return CardDecision(posted.item, tuple(checked), posted.answer)


def checked_step(posted: StepPost, repo: str, step: inbox.Step) -> bool:
    """Whether the step just read is the one shown: its fingerprint is the posted one."""
    return step_fingerprint(repo, posted.item, step) == posted.fingerprint


@dataclass(frozen=True)
class Found:
    """What one scan found: its root, each repo's board under its label, and
    the directories that could not be read, as unavailable entries."""

    root: str
    boards: Mapping[str, Board]
    unavailable: tuple[RepoUnavailable, ...] = ()


class Boards:
    """The `Board`s of the repos a scan finds, sharing one write turn.

    Every read and every write scans afresh through `discover`, so a repo
    added or removed since the last call shows at once. A ruling rewrites a
    whole item body, so two writes at once -- even in different repos, since
    nothing here needs that to be safe -- could each leave the outcome of a
    stopped write unknown; this is the single owner of that rule, always, even
    when only one repo is found.
    """

    def __init__(self, discover: Callable[[], Found]) -> None:
        self._discover = discover
        self._turn = threading.Condition()
        self._writing = False
        self._closed = False

    def snapshot(self) -> BoardReading:
        """Every found repo read in parallel in label order, then each
        unavailable directory; `discover` raises `RepositoriesUnavailableError`
        when nothing is found.

        A repo whose read raises becomes its own `RepoUnavailable` entry; the
        others' readings are unaffected.
        """
        found = self._discover()
        unavailable = found.unavailable
        if not found.boards:
            return BoardReading(found.root, unavailable)
        with ThreadPoolExecutor(max_workers=len(found.boards)) as executor:
            futures = {
                label: executor.submit(board.snapshot) for label, board in found.boards.items()
            }
            read = tuple(_reading(label, futures[label]) for label in found.boards)
        return BoardReading(found.root, (*read, *unavailable))

    def recording(self, digest: str) -> bytes | None:
        """The stored recording `digest` names, or None. The store belongs to the machine, so
        the first found repo's board reads the one every board reads; `discover` raises
        `RepositoriesUnavailableError` when nothing is found."""
        boards = self._discover().boards
        return next((board.recording(digest) for board in boards.values()), None)

    def decide_card(self, repo: str, posted: PostedCard) -> DecisionResult:
        """Write a whole card through `repo`'s board in the one write turn;
        `repo` must be one of the repos this turn's scan finds, else
        `RepositoriesUnavailableError`."""
        return self._written(repo, lambda board: board.decide_card(posted, repo))

    def answer_step(self, repo: str, posted: StepPost) -> DecisionResult:
        """Write the answer to a step through `repo`'s board in the one write turn,
        as `decide_card` does a card."""
        return self._written(repo, lambda board: board.answer_step(posted, repo))

    def _written(self, repo: str, write: Callable[[Board], DecisionResult]) -> DecisionResult:
        if not self._take_turn():
            return DecisionResult(DecisionStatus.FAILED, SHUTTING_DOWN)
        try:
            boards = self._discover().boards
            if repo not in boards:
                raise RepositoriesUnavailableError(f"{repo} is not among the repositories found")
            return write(boards[repo])
        finally:
            self._end_turn()

    def close_writes(self) -> None:
        """Refuse every decision not yet being written, then wait for the one that is.

        A caller stopping the process calls this first, so a ruling inside a
        repo's write is never cut off with its outcome unknown. Refusing comes
        first so a decision still waiting for its turn cannot slip in behind
        the running write once stopping began.
        """
        with self._turn:
            self._closed = True
            self._turn.notify_all()
            self._turn.wait_for(lambda: not self._writing)

    def _take_turn(self) -> bool:
        """Wait until no decision is being written; False once writes closed."""
        with self._turn:
            self._turn.wait_for(lambda: self._closed or not self._writing)
            if self._closed:
                return False
            self._writing = True
            return True

    def _end_turn(self) -> None:
        with self._turn:
            self._writing = False
            self._turn.notify_all()


def _reading(label: str, future: Future[inbox.Reading]) -> RepoReading:
    try:
        reading = future.result()
        return RepoSnapshot(label, reading.rows, reading.progress, reading.steps)
    except DecisionSourceUnavailableError as error:
        return RepoUnavailable(label, str(error))
