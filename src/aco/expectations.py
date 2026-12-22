"""The expectation line model and its writes: the `[[expectation]]` entries
of a work-item body as `aco rulings` and `aco rule --line` see
them, and the byte-preserving edits that rule one. The entry grammar
is `expectation_grammar`'s; the block codec is `body`'s.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import ClassVar, TypeGuard, cast

from . import protocol
from .body import (
    BodyReadState,
    ContractDefect,
    Storage,
    block_expectation_dicts,
    body_defect_text,
    locate_block,
    parse_body,
    replace_block,
)
from .expectation_grammar import (
    ASKED_BY,
    ASKED_ON,
    ATTACHMENTS,
    OPTION_LETTERS,
    OTHER,
    RECORDING,
    RETURNED_NOTE,
    RETURNED_ON,
    ROLLBACK,
    WITHDRAWN_ON,
    DecisionKind,
    RulingVia,
    Undo,
    block_expectation_defects,
    card_entry,
    card_hash,
    is_open_line,
    is_option_line,
    is_withdrawn_line,
    shows_card,
)

EXPECTATION_LINE_TEXT_MAXIMUM = 100

# A default ruling stands in for an operator who stayed silent; these kinds are
# his to decide, whatever the recommended option's undo.
_OPERATOR_ONLY_DECISION_KINDS = frozenset(
    {DecisionKind.MONEY, DecisionKind.ACCESS, DecisionKind.DATA_RISK}
)


class LineForm(StrEnum):
    """Which of the three line forms an `[[expectation]]` entry takes."""

    YES_NO = "yes_no"
    OPTIONS = "options"
    WITHDRAWN = "withdrawn"


@dataclass(frozen=True)
class YesNoLine:
    """One ruled yes/no `[[expectation]]` entry as `rule --line`, `ask`, and
    `rulings` see it -- read-only history, since the grammar refuses an open
    one: `index` is its 1-based position in block order -- what `rule
    --line` accepts and what `rulings` prints -- `text` its full prose, and
    `ruling`/`ruled_on` its outcome and day. `question`/`example`/`picture`
    are the card's optional operator-language heading, illustration
    sentence, and inline SVG -- `None` when the line carries none,
    in which case a card falls back to `text`."""

    form: ClassVar[LineForm] = LineForm.YES_NO
    index: int
    text: str
    ruling: str
    ruled_on: date
    question: str | None = None
    example: str | None = None
    picture: str | None = None


@dataclass(frozen=True)
class ResultPicture:
    """An option's RESULT drawn as its own picture, with an optional caption."""

    picture: str
    caption: str | None


@dataclass(frozen=True)
class SameAsToday:
    """An option whose result is marked as the same as today."""


@dataclass(frozen=True)
class CardOption:
    """One option of an option line; `letter` is derived from its position,
    and `result` is `None` when the option gives neither a picture nor the
    same-as-today mark."""

    letter: str
    name: str
    effect: str
    result: ResultPicture | SameAsToday | None
    notice: str
    cost: str
    undo: Undo
    undo_how: str
    contract: str


@dataclass(frozen=True)
class OtherAnswer:
    """The operator's own answer to an option card, verbatim, where a letter
    would stand."""

    text: str


@dataclass(frozen=True)
class OptionRuling:
    """The decided state of a ruled option line: the chosen letter or the
    operator's own answer, its date, the card hash stored with the ruling and
    how the decision reached aco."""

    answer: str | OtherAnswer
    ruled_on: date
    card_hash: str
    via: RulingVia


@dataclass(frozen=True)
class ReturnedToHead:
    """An open option line the operator sent back to its head: the day, and
    the note he gave, if any, verbatim."""

    returned_on: date
    note: str | None


@dataclass(frozen=True)
class OptionLine:
    """One `[[expectation]]` entry that offers lettered options, as `rulings`
    sees it: the card's own fields, its options in order, `decision`
    `None` while the line is open, `returned` set while the open line is with
    its head, and `card_hash` the hash of the card it shows -- for a ruled
    line equal to the stored one, or the body would be malformed (BODY-87)."""

    form: ClassVar[LineForm] = LineForm.OPTIONS
    index: int
    text: str
    asked_on: date | None
    asked_by: str | None
    question: str
    problem: str
    picture: str | None
    caption: str | None
    decision_kind: DecisionKind
    area: str
    topic: str
    recommended: str
    reason: str
    recording: str | None
    rollback: str | None
    attachments: tuple[str, ...] | None
    options: tuple[CardOption, ...]
    decision: OptionRuling | None
    returned: ReturnedToHead | None
    card_hash: str

    @property
    def ruling(self) -> str | None:
        if self.decision is None:
            return None
        answer = self.decision.answer
        return OTHER if isinstance(answer, OtherAnswer) else answer

    @property
    def other_answer(self) -> str | None:
        """The operator's own answer, verbatim, when the line is ruled `other`."""
        answer = None if self.decision is None else self.decision.answer
        return answer.text if isinstance(answer, OtherAnswer) else None

    @property
    def ruled_on(self) -> date | None:
        return None if self.decision is None else self.decision.ruled_on

    @property
    def spoken_text(self) -> str:
        """What the line says now: the operator's own answer, else the note it
        went back with, else its text."""
        returned_note = None if self.returned is None else self.returned.note
        for words in (self.other_answer, returned_note):
            if words is not None:
                return words
        return self.text


@dataclass(frozen=True)
class WithdrawnLine:
    """A line its head took back before anyone ruled it: it keeps its index
    and its text, and carries no ruling, so no reader can take it for an
    open or a decided line."""

    form: ClassVar[LineForm] = LineForm.WITHDRAWN
    index: int
    text: str
    withdrawn_on: date


type ExpectationLine = YesNoLine | OptionLine | WithdrawnLine


def is_open(line: ExpectationLine) -> TypeGuard[OptionLine]:
    """Whether `line` still waits for a ruling: an option line without a decision."""
    return isinstance(line, OptionLine) and line.decision is None


def _card_option(position: int, option: dict[str, object]) -> CardOption:
    picture = option.get("picture")
    result: ResultPicture | SameAsToday | None = None
    if picture is not None:
        result = ResultPicture(cast(str, picture), cast(str | None, option.get("caption")))
    elif option.get("same_as_today") is True:
        result = SameAsToday()
    return CardOption(
        letter=OPTION_LETTERS[position],
        name=cast(str, option["name"]),
        effect=cast(str, option["effect"]),
        result=result,
        notice=cast(str, option["notice"]),
        cost=cast(str, option["cost"]),
        undo=Undo(cast(str, option["undo"])),
        undo_how=cast(str, option["undo_how"]),
        contract=cast(str, option["contract"]),
    )


def _option_ruling(entry: dict[str, object]) -> OptionRuling:
    ruling = cast(str, entry["ruling"])
    return OptionRuling(
        OtherAnswer(cast(str, entry[OTHER])) if ruling == OTHER else ruling,
        cast(date, entry["ruled_on"]),
        cast(str, entry["card_hash"]),
        RulingVia(cast(str, entry["via"])),
    )


def _with_its_head(entry: dict[str, object]) -> bool:
    return RETURNED_ON in entry


def _returned_to_head(entry: dict[str, object]) -> ReturnedToHead | None:
    if not _with_its_head(entry):
        return None
    return ReturnedToHead(
        cast(date, entry[RETURNED_ON]), cast(str | None, entry.get(RETURNED_NOTE))
    )


def _option_line(index: int, entry: dict[str, object]) -> OptionLine:
    options = cast(list[dict[str, object]], entry["option"])
    decision = _option_ruling(entry) if "ruling" in entry else None
    return OptionLine(
        index=index,
        text=cast(str, entry["text"]),
        asked_on=cast(date | None, entry.get(ASKED_ON)),
        asked_by=cast(str | None, entry.get(ASKED_BY)),
        question=cast(str, entry["question"]),
        problem=cast(str, entry["problem"]),
        picture=cast(str | None, entry.get("picture")),
        caption=cast(str | None, entry.get("caption")),
        decision_kind=DecisionKind(cast(str, entry["decision_kind"])),
        area=cast(str, entry["area"]),
        topic=cast(str, entry["topic"]),
        recommended=cast(str, entry["recommended"]),
        reason=cast(str, entry["reason"]),
        recording=cast(str | None, entry.get(RECORDING)),
        rollback=cast(str | None, entry.get(ROLLBACK)),
        attachments=tuple(cast("list[str]", entry[ATTACHMENTS])) if ATTACHMENTS in entry else None,
        options=tuple(_card_option(position, option) for position, option in enumerate(options)),
        decision=decision,
        returned=_returned_to_head(entry),
        card_hash=card_hash(entry),
    )


def _yes_no_line(index: int, entry: dict[str, object]) -> YesNoLine:
    return YesNoLine(
        index=index,
        text=cast(str, entry["text"]),
        ruling=cast(str, entry["ruling"]),
        ruled_on=cast(date, entry["ruled_on"]),
        question=cast(str | None, entry.get("question")),
        example=cast(str | None, entry.get("example")),
        picture=cast(str | None, entry.get("picture")),
    )


def _withdrawn_line(index: int, entry: dict[str, object]) -> WithdrawnLine:
    return WithdrawnLine(index, cast(str, entry["text"]), cast(date, entry[WITHDRAWN_ON]))


def _expectation_line(index: int, entry: dict[str, object]) -> ExpectationLine:
    if is_withdrawn_line(entry):
        return _withdrawn_line(index, entry)
    return _option_line(index, entry) if is_option_line(entry) else _yes_no_line(index, entry)


def expectation_lines(
    body: str, *, storage: Storage = Storage.GITHUB
) -> tuple[ExpectationLine, ...]:
    """Every `[[expectation]]` entry of `body`'s `aco` block, in
    block order -- the one projection `rulings`, `rule --line`, and `ask`'s
    fresh index all share, so a printed index always matches what `rule`
    accepts. Empty for a body with no block, no expectations, or one
    `parse_body` reads as MALFORMED -- a malformed body's lines are not
    addressable until it is fixed by hand. `storage` is forwarded to
    `parse_body` unchanged."""
    if parse_body(body, storage=storage).read_state is not BodyReadState.VALID:
        return ()
    entries = block_expectation_dicts(locate_block(body).data)
    return tuple(
        _expectation_line(position, entry) for position, entry in enumerate(entries, start=1)
    )


_BRIEFED_RULED_KEYS = ("text", "ruling", "ruled_on", "via", OTHER, "question")


def briefed_entry(entry: dict[str, object]) -> dict[str, object]:
    """A ruled option line cut to its binding sentence: its question and the
    chosen option's name and contract, or the operator's own answer; every
    other entry as stored. The one cut of `briefed_body` and of the quotes."""
    if not is_option_line(entry) or "ruling" not in entry:
        return entry
    briefed = {key: entry[key] for key in _BRIEFED_RULED_KEYS if key in entry}
    ruling = cast(str, entry["ruling"])
    if ruling != OTHER:
        chosen = cast(list[dict[str, object]], entry["option"])[OPTION_LETTERS.index(ruling)]
        briefed["option"] = [{"name": chosen["name"], "contract": chosen["contract"]}]
    return briefed


def briefed_body(body: str, *, storage: Storage = Storage.GITHUB) -> str:
    """`body` with each ruled option line cut to its binding sentence and
    every byte outside the block as stored -- `body` itself when it is not
    VALID or holds no ruled option line. The result is a reading aid, no
    valid body."""
    if parse_body(body, storage=storage).read_state is not BodyReadState.VALID:
        return body
    located = locate_block(body)
    entries = block_expectation_dicts(located.data)
    briefed = [briefed_entry(entry) for entry in entries]
    if all(new is old for new, old in zip(briefed, entries, strict=True)):
        return body
    return replace_block(body, located, {**located.data, "expectation": briefed})


type RuledLine = YesNoLine | OptionLine


def ruled_lines_briefed(
    body: str, *, storage: Storage = Storage.GITHUB
) -> tuple[tuple[RuledLine, dict[str, object]], ...]:
    """Every ruled line of `body`, a yes/no line or a ruled option line, with its
    stored entry as `briefed_body` cuts it; empty for a body `expectation_lines`
    cannot read. Open, returned and withdrawn lines are left out."""
    lines = expectation_lines(body, storage=storage)
    if not lines:
        return ()
    entries = block_expectation_dicts(locate_block(body).data)
    return tuple(
        (line, briefed_entry(entry))
        for line, entry in zip(lines, entries, strict=True)
        if isinstance(line, YesNoLine)
        or (isinstance(line, OptionLine) and line.decision is not None)
    )


def returned_line_indexes(body: str, *, storage: Storage = Storage.GITHUB) -> tuple[int, ...]:
    """The indexes of `body`'s option lines sent back to their head, in
    block order -- empty for a body `expectation_lines` cannot read."""
    return tuple(
        line.index
        for line in expectation_lines(body, storage=storage)
        if isinstance(line, OptionLine) and line.returned is not None
    )


def expectation_line_state(line: ExpectationLine) -> str:
    """`open`, `with head <returned_on>`, `ruled <ruling> <ruled_on>` or
    `withdrawn <withdrawn_on>` -- the one state text `rulings`' human form
    prints; `--json` carries the dates directly and does not call this."""
    if isinstance(line, WithdrawnLine):
        return f"withdrawn {line.withdrawn_on.isoformat()}"
    if isinstance(line, OptionLine) and line.returned is not None:
        return f"with head {line.returned.returned_on.isoformat()}"
    if is_open(line):
        return "open"
    ruled_on = cast(date, line.ruled_on)
    return f"ruled {line.ruling} {ruled_on.isoformat()}"


def expectation_line_summary(line: ExpectationLine) -> str:
    """`line.text` -- the operator's own answer for an option line ruled
    `other`, the note of one with its head -- on one line, truncated to
    `EXPECTATION_LINE_TEXT_MAXIMUM` characters -- `rulings`' human form;
    `--json` carries the full text."""
    words = line.spoken_text if isinstance(line, OptionLine) else line.text
    one_line = " ".join(words.split())
    maximum = EXPECTATION_LINE_TEXT_MAXIMUM
    return one_line if len(one_line) <= maximum else one_line[: maximum - 1] + "…"


class ExpectationAlreadyRuledError(protocol.ClaimError):
    """The already-ruled refusal -- a
    distinct type from `ExpectationOutOfRangeError` so a `--json`-emitting
    caller can choose `already_ruled` without parsing the refusal prose."""


class ExpectationOutOfRangeError(protocol.ClaimError):
    """The out-of-range `--line` refusal."""


class ExpectationWithdrawnError(protocol.ClaimError):
    """A ruling aimed at a line its head withdrew: nobody answers it."""


class ExpectationLineFormError(protocol.ClaimError):
    """A ruling aimed at a yes/no line: an option outcome on it would store
    a value the grammar refuses."""


class ExpectationCardChangedError(protocol.ClaimError):
    """`rule_option`'s refusal of a card that changed since it was shown."""


class ExpectationWithHeadError(protocol.ClaimError):
    """A send-back or a default ruling that a line already with its head
    refuses."""


class ExpectationCardDefectError(protocol.ClaimError):
    """A card to ask whose values the entry grammar refuses; its message holds every defect."""


class ExpectationOptionChoiceError(protocol.ClaimError):
    """`rule_option`'s refusal of a letter the card does not offer, or of a
    kept recommendation that names another letter."""


_OPTION_FLAG = "--option"
_OTHER_FLAG = "--other"
_UNCLEAR_FLAG = "--unclear"
_RETURNED_KEYS = (RETURNED_ON, RETURNED_NOTE)


def _standing_entry(entries: list[dict[str, object]], index: int) -> dict[str, object]:
    """Line `index` of `entries`, not withdrawn; refuses an out-of-range index,
    then a withdrawn line -- the checks every write of one line shares."""
    if not 1 <= index <= len(entries):
        raise ExpectationOutOfRangeError(
            f"line {index} out of range: this item has {len(entries)} expectation line(s)"
        )
    entry = entries[index - 1]
    if is_withdrawn_line(entry):
        raise ExpectationWithdrawnError(f"line {index} was withdrawn by its head")
    return entry


def _open_entry(
    entries: list[dict[str, object]], index: int, option_flag: str
) -> dict[str, object]:
    """Line `index` of `entries`, still open and an option line; refuses as
    `_standing_entry` does, then a yes/no line and an already-ruled line, in
    that order -- the checks both rulings share."""
    entry = _standing_entry(entries, index)
    if not is_option_line(entry):
        verb = "returns" if option_flag == _UNCLEAR_FLAG else "rules"
        raise ExpectationLineFormError(
            f"line {index} is a yes/no line; {option_flag} {verb} only an option line"
        )
    if "ruling" in entry:
        raise ExpectationAlreadyRuledError(
            f"line {index} is already ruled; a changed ruling is a new line"
        )
    return entry


type _Decide = Callable[[dict[str, object]], dict[str, object]]
type _Rewrite = Callable[[list[dict[str, object]]], dict[str, object]]


def _replaced_entry(body: str, index: int, rewrite: _Rewrite) -> str:
    """`body` with its line `index` replaced by the entry `rewrite` makes of
    the block's entries; bytes outside the block are preserved."""
    located = locate_block(body)
    entries = block_expectation_dicts(located.data)
    new_entries = [*entries[: index - 1], rewrite(entries), *entries[index:]]
    new_data = {**located.data, "expectation": new_entries}
    return replace_block(body, located, new_data)


def _rule_entry(body: str, index: int, decide: _Decide, option_flag: str = _OPTION_FLAG) -> str:
    """`body` with its open option line `index` replaced by `decide`'s
    ruled entry."""
    return _replaced_entry(
        body, index, lambda entries: decide(_open_entry(entries, index, option_flag))
    )


def ask_line(
    body: str, card: Mapping[str, object], asked_on: date, asked_by: str | None = None
) -> str:
    """`body` with the option line `card` -- `text`, the option-line keys and its
    `options` -- appended as the last line, dated `asked_on` and, when `asked_by`
    names a role, asked by it. The grammar judges
    every entry of the folded block before anything is rendered, so a value of
    the wrong type refuses with its sentence, naming every defect."""
    located = locate_block(body)
    entries = block_expectation_dicts(located.data)
    role = {} if asked_by is None else {ASKED_BY: asked_by}
    new_entries = [*entries, {**card_entry(card), ASKED_ON: asked_on, **role}]
    defects = block_expectation_defects(cast(list[object], new_entries))
    if defects:
        raise ExpectationCardDefectError(
            "; ".join(body_defect_text(ContractDefect(*defect)) for defect in defects)
        )
    return replace_block(body, located, {**located.data, "expectation": new_entries})


def withdraw_line(body: str, index: int, withdrawn_on: date) -> str:
    """Take back one line nobody has ruled, an open or a returned option line:
    it keeps only its `text` and gains `withdrawn_on`, at its index. Refuses as
    `_standing_entry` does, then a ruled line, before any write."""

    def withdrawn(entries: list[dict[str, object]]) -> dict[str, object]:
        entry = _standing_entry(entries, index)
        if not is_open_line(entry):
            raise ExpectationAlreadyRuledError(
                f"line {index} is already ruled; a ruled line stays as it is"
            )
        return {"text": entry["text"], WITHDRAWN_ON: withdrawn_on}

    return _replaced_entry(body, index, withdrawn)


@dataclass(frozen=True)
class OptionChoice:
    """What a decider picked on a shown option card: the `answer` -- a letter
    or the operator's own words -- how the decision reached aco, and the hash
    of the card that was shown."""

    answer: str | OtherAnswer
    via: RulingVia
    shown_card_hash: str


@dataclass(frozen=True)
class HeadReturn:
    """What the operator asked for on a shown option card he found unclear:
    the note he gave, if any, and the hash of the card that was shown. Nothing
    is decided, so it is never an `OptionChoice`."""

    note: str | None
    shown_card_hash: str


def _refuse_a_changed_card(index: int, entry: dict[str, object], shown_card_hash: str) -> None:
    """The card shown is the card now."""
    if not shows_card(entry, shown_card_hash):
        raise ExpectationCardChangedError(
            f"line {index} changed since its card was shown; show it again and rule what it "
            "shows now"
        )


def _refuse_an_asked_on_after_today(index: int, entry: dict[str, object], today: date) -> None:
    """A line asked after today's UTC date would be ruled before it was asked."""
    asked_on = entry.get(ASKED_ON)
    if isinstance(asked_on, date) and asked_on > today:
        raise ExpectationOptionChoiceError(
            f"line {index} has asked_on {asked_on}, after today's UTC date {today}; "
            "asked_on must be today's UTC date or earlier"
        )


def _refuse_a_wrong_choice(index: int, entry: dict[str, object], choice: OptionChoice) -> None:
    """The choice checks after the card's: a letter is on it and, kept as
    recommended, is the recommended one, in that order; a default ruling is then
    refused on an operator-only decision. An own answer needs no letter."""
    letter = choice.answer
    if isinstance(letter, OtherAnswer):
        return
    letters = tuple(OPTION_LETTERS[: len(cast(list[object], entry["option"]))])
    if letter not in letters:
        raise ExpectationOptionChoiceError(
            f"line {index} has no option {letter}; its options are {', '.join(letters)}"
        )
    recommended = entry["recommended"]
    if choice.via is RulingVia.DEFAULT and letter != recommended:
        raise ExpectationOptionChoiceError(
            f"--via default keeps only the recommended option {recommended}, not {letter}"
        )
    if choice.via is RulingVia.DEFAULT:
        _refuse_a_default_on_an_operator_decision(index, entry)


def _refuse_a_default_on_an_operator_decision(index: int, entry: dict[str, object]) -> None:
    """A default ruling never decides a final option, a money, access or
    data-risk line or a line that presents a recording: the operator rules it."""
    line = _option_line(index, entry)
    recommended = next(option for option in line.options if option.letter == line.recommended)
    if recommended.undo is Undo.FINAL:
        reason = f"its recommended option {recommended.letter} is final"
    elif line.decision_kind in _OPERATOR_ONLY_DECISION_KINDS:
        reason = f"its decision kind is {line.decision_kind.value}"
    elif line.recording is not None:
        reason = "it presents a recording"
    else:
        return
    raise ExpectationOptionChoiceError(
        f"line {index} cannot be ruled --via default: {reason}; the operator rules it"
    )


def rule_option(body: str, index: int, choice: OptionChoice, ruled_on: date) -> str:
    """Decide one open option line: it gains `ruling`, `ruled_on`,
    `card_hash` and `via` -- and `other` when the answer is the operator's
    own -- and keeps every other key, so its stored hash is the hash of the
    card it shows -- and drops `returned_on` and `returned_note` of a line that
    was with its head. Refuses as `_open_entry` does, then a default ruling of
    a line with its head, a changed card, and as `_refuse_a_wrong_choice` does, then an
    `asked_on` after `ruled_on`, before any write."""
    answer = choice.answer
    if isinstance(answer, OtherAnswer):
        ruling, own_answer, flag = OTHER, {OTHER: answer.text}, _OTHER_FLAG
    else:
        ruling, own_answer, flag = answer, {}, _OPTION_FLAG

    def decide(entry: dict[str, object]) -> dict[str, object]:
        if _with_its_head(entry) and choice.via is RulingVia.DEFAULT:
            raise ExpectationWithHeadError(
                f"line {index} was answered Unclear; --via default records no answer"
            )
        _refuse_a_changed_card(index, entry, choice.shown_card_hash)
        _refuse_a_wrong_choice(index, entry, choice)
        _refuse_an_asked_on_after_today(index, entry, ruled_on)
        return {
            **{key: value for key, value in entry.items() if key not in _RETURNED_KEYS},
            "ruling": ruling,
            "ruled_on": ruled_on,
            "card_hash": choice.shown_card_hash,
            "via": choice.via.value,
            **own_answer,
        }

    return _rule_entry(body, index, decide, flag)


def return_to_head(body: str, index: int, request: HeadReturn, returned_on: date) -> str:
    """Send one open option line back to its head: it gains `returned_on` and,
    with a note, `returned_note`, and keeps every other key. Refuses as
    `_open_entry` does, then a line already with its head, then a changed
    card, before any write."""

    def decide(entry: dict[str, object]) -> dict[str, object]:
        if _with_its_head(entry):
            raise ExpectationWithHeadError(
                f"line {index} is already with its head; it comes back once revised"
            )
        _refuse_a_changed_card(index, entry, request.shown_card_hash)
        note = {} if request.note is None else {RETURNED_NOTE: request.note}
        return {**entry, RETURNED_ON: returned_on, **note}

    return _rule_entry(body, index, decide, _UNCLEAR_FLAG)
