"""The MCP server's replies (`docs/specs/mcp.spec.md`): one decoded JSON-RPC message
in, the line to answer with out. Free of I/O: the inbox read, the card write, the
answer write, the step write, the step answer write and the said-twice write are passed in.

Speaks the `initialize` era of the protocol: `initialize`, `ping`, `tools/list`
and `tools/call`, with the tools `read_inbox`, `ask`, `record_answer`, `step`,
`answer_step`, `record_said_twice`, `read_startable`, `read_attempts` and `read_rulings`.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Final, TextIO, cast

from . import (
    __version__,
    card_contract,
    card_rules,
    expectation_grammar,
    expectations,
    item_quote,
    item_said_twice,
    item_step,
    protocol,
)
from .mcp_tools import (
    ANSWER_STEP,
    ANSWER_STEP_KEYS,
    ASK,
    ENVELOPE_KEYS,
    FAILED,
    HEAD_ONLY,
    ITEM,
    OPTION,
    OTHER,
    QUESTION,
    READ_ATTEMPTS,
    READ_INBOX,
    READ_RULINGS,
    READ_STARTABLE,
    RECORD_ANSWER,
    RECORD_KEYS,
    RECORD_SAID_TWICE,
    REPOSITORY,
    RESULT,
    RESULT_KINDS,
    RULED_KEYS,
    SAID_TWICE_KEYS,
    SAID_TWICE_REQUIRED,
    STEP,
    STEP_CARD_PURPOSES,
    STEP_KEYS,
    SUCCEEDED,
    TEXT,
    TITLE,
    TOOLS,
)

SUPPORTED_PROTOCOL_VERSIONS: Final = ("2025-11-25", "2025-06-18")
"""Newest first: the first is the answer to a client that asks for another."""


type ReadInbox = Callable[[str | None], Mapping[str, object]]
"""The inbox as JSON, the repository named listed in full or, given None, the
session's own; raises `protocol.ClaimError` when it cannot be read."""

type ReadStartable = Callable[[], Mapping[str, object]]
"""What can start on every board, as JSON; raises `protocol.ClaimError` when no
repository can be found."""

type ReadAttempts = Callable[[], Mapping[str, object]]
"""What was tried on every board, as JSON; raises `protocol.ClaimError` when no
repository can be found."""

type ReadRulings = Callable[[str], Mapping[str, object]]
"""The operator's nearest rulings for a question, as JSON; raises
`protocol.ClaimError` when they cannot be read."""

type Ask = Callable[[str, int, Mapping[str, object]], Mapping[str, object]]
"""Puts a card on an item of a repository, named as `read_inbox` lists it, and
answers as JSON; raises `protocol.ClaimError` when it refuses."""

type RecordAnswer = Callable[
    [str, int, int, str, str | expectations.OtherAnswer], Mapping[str, object]
]
"""Records the operator's chat answer, a letter or his own words, on a line of an
item of a repository, named as `read_inbox` lists it, given the card's hash, and
answers as JSON; raises `protocol.ClaimError` when it refuses."""

type Step = Callable[[str, str, int | str, item_step.StepCard], Mapping[str, object]]
"""Marks a step only the operator can take, given as text and detailed by a card, in
a repository named as `read_inbox` lists it: on the item whose number is the third
argument, or, when that is a title, on the open item holding it or on a new one;
answers as JSON; raises `protocol.ClaimError` when it refuses."""

type AnswerStep = Callable[[str, int, str, item_step.StepResult], Mapping[str, object]]
"""Records the operator's chat answer to the step of an item of a repository, named as
`read_inbox` lists it, given the step line `read_inbox` showed; answers as JSON; raises
`protocol.ClaimError` when the step changed, the item holds none or the answer does not
fit it."""

type RecordSaidTwice = Callable[[str, item_said_twice.SaidTwice], Mapping[str, object]]
"""Records that the operator had to explain something again, as an item of a repository,
named as `read_inbox` lists it, that is labelled and closed; answers as JSON; raises
`protocol.ClaimError` when it refuses."""


@dataclass(frozen=True)
class Tools:
    """What each tool does, passed in by the process that serves them."""

    read_inbox: ReadInbox
    ask: Ask
    record_answer: RecordAnswer
    step: Step
    answer_step: AnswerStep
    record_said_twice: RecordSaidTwice
    read_startable: ReadStartable
    read_rulings: ReadRulings
    read_attempts: ReadAttempts


_PARSE_ERROR: Final = -32700
_INVALID_REQUEST: Final = -32600
_METHOD_NOT_FOUND: Final = -32601
_INTERNAL_ERROR: Final = -32603
_INVALID_PARAMS: Final = -32602

_INSTRUCTIONS: Final = (
    f"{HEAD_ONLY} The head reads the decisions and the steps waiting on the operator in its "
    f"own repository in full and as a count for every other repository on this machine with "
    f"{READ_INBOX}, and another one in full with its {REPOSITORY} argument. "
    f"The head also puts a decision card of its own on an item with {ASK}, "
    f"records the answer the operator gave in this chat with {RECORD_ANSWER}, and marks a step "
    f"only the operator can take with {STEP}; it records the operator's chat answer to such a "
    f"step with {ANSWER_STEP} and each time he had to explain something again with "
    f"{RECORD_SAID_TWICE}. Any session reads what can start on every board with "
    f"{READ_STARTABLE}, before planning something that may have been tried before what was "
    f"tried and how each attempt ended with {READ_ATTEMPTS}, and the operator's nearest "
    f"earlier rulings for a question with {READ_RULINGS}."
)


def answer_lines(
    requests: Iterable[bytes], replies: TextIO, answer: Callable[[bytes], str | None]
) -> None:
    """Write `answer` of each non-blank line of `requests` on `replies`, one line
    each and flushed, until the lines end; None is no answer (a notification)."""
    for request in requests:
        if not request.strip():
            continue
        text = answer(request)
        if text is not None:
            replies.write(text if text.endswith("\n") else text + "\n")
            replies.flush()


def reply(text: str, tools: Tools) -> str | None:
    """The line answering the message `text`, or None for a notification."""
    message, refusal = _parsed(text)
    if message is None:
        return refusal
    if "id" not in message:
        return None
    return _answer(message["id"], message["method"], message.get("params"), tools)


def unanswered_reply(text: str, reason: str) -> str | None:
    """The line answering the message `text` when no tool code could: a tool error
    with `reason` for a `tools/call`, error `-32603` for another request, and what
    `reply` gives for a message that is no request or a notification."""
    message, refusal = _parsed(text)
    if message is None:
        return refusal
    if "id" not in message:
        return None
    if message["method"] == "tools/call":
        return _result(message["id"], _tool_error(reason))
    return _error(message["id"], _INTERNAL_ERROR, reason)


def _parsed(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """The message `text` holds, or the line refusing it."""
    try:
        message = json.loads(text)
    except ValueError, RecursionError:
        # Past the parser's limits (digit count, nesting) it raises these, not JSONDecodeError.
        return None, unparsable_reply()
    invalid = _invalid_request(message)
    if invalid is not None:
        return None, _error(None, _INVALID_REQUEST, invalid)
    return message, None


def unparsable_reply() -> str:
    """The line answering a message that cannot be parsed as JSON."""
    return _error(None, _PARSE_ERROR, "invalid JSON")


def _invalid_request(message: object) -> str | None:
    """Why `message` is no JSON-RPC 2.0 request, or None when it is one."""
    if not isinstance(message, dict):
        return "a request is one JSON object"
    if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return "not a JSON-RPC 2.0 request"
    request_id = message.get("id")
    if "id" in message and (isinstance(request_id, bool) or not isinstance(request_id, int | str)):
        return "the id is a string or an integer"
    return None


def _answer(request_id: int | str, method: str, params: object, tools: Tools) -> str:
    arguments = params if isinstance(params, dict) else {}
    match method:
        case "initialize":
            return _result(request_id, _initialized(arguments))
        case "ping":
            return _result(request_id, {})
        case "tools/list":
            return _result(request_id, {"tools": list(TOOLS)})
        case "tools/call":
            return _call(request_id, arguments, tools)
        case _:
            return _error(request_id, _METHOD_NOT_FOUND, f"method not found: {method}")


def _initialized(params: Mapping[str, object]) -> dict[str, object]:
    asked = params.get("protocolVersion")
    version = asked if asked in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "aco", "version": __version__},
        "instructions": _INSTRUCTIONS,
    }


@dataclass(frozen=True)
class _Handler:
    """One tool: the defects of its arguments, which it judges before anything is
    read, and what it does with sound ones."""

    defects: Callable[[Mapping[str, object]], list[str]]
    run: Callable[[Mapping[str, object]], Mapping[str, object]]


def _handlers(tools: Tools) -> dict[str, _Handler]:
    return {
        READ_INBOX: _Handler(
            _read_inbox_defects,
            lambda arguments: tools.read_inbox(cast(str | None, arguments.get(REPOSITORY))),
        ),
        READ_STARTABLE: _Handler(
            _no_arguments(READ_STARTABLE), lambda arguments: tools.read_startable()
        ),
        READ_ATTEMPTS: _Handler(
            _no_arguments(READ_ATTEMPTS), lambda arguments: tools.read_attempts()
        ),
        RECORD_SAID_TWICE: _Handler(
            _record_said_twice_defects,
            lambda arguments: tools.record_said_twice(
                cast(str, arguments[REPOSITORY]), _said_twice(arguments)
            ),
        ),
        READ_RULINGS: _Handler(
            _read_rulings_defects,
            lambda arguments: tools.read_rulings(cast(str, arguments[QUESTION])),
        ),
        ASK: _Handler(_ask_defects, lambda arguments: _ask(tools.ask, arguments)),
        RECORD_ANSWER: _Handler(
            _record_answer_defects, lambda arguments: _record_answer(tools.record_answer, arguments)
        ),
        STEP: _Handler(_step_defects, lambda arguments: _step(tools.step, arguments)),
        ANSWER_STEP: _Handler(
            _answer_step_defects, lambda arguments: _answer_step(tools.answer_step, arguments)
        ),
    }


def _call(request_id: int | str, params: Mapping[str, object], tools: Tools) -> str:
    name = params.get("name")
    arguments = params.get("arguments", {})
    handler = _handlers(tools).get(name) if isinstance(name, str) else None
    if handler is None:
        return _error(request_id, _INVALID_PARAMS, f"unknown tool: {name}")
    if not isinstance(arguments, dict):
        return _error(request_id, _INVALID_PARAMS, f"{name} takes its arguments as an object")
    defects = handler.defects(arguments)
    if defects:
        return _result(request_id, _tool_error("; ".join(defects)))
    return _answered(request_id, lambda: handler.run(arguments))


def _ask(ask: Ask, arguments: Mapping[str, object]) -> Mapping[str, object]:
    card = {key: value for key, value in arguments.items() if key not in ENVELOPE_KEYS}
    return ask(cast(str, arguments["repository"]), cast(int, arguments["item"]), card)


def _record_answer(
    record_answer: RecordAnswer, arguments: Mapping[str, object]
) -> Mapping[str, object]:
    """The call of a writer with arguments whose defects were already refused."""
    answer = (
        expectations.OtherAnswer(cast(str, arguments[OTHER]))
        if OTHER in arguments
        else cast(str, arguments[OPTION])
    )
    return record_answer(
        cast(str, arguments["repository"]),
        cast(int, arguments["item"]),
        cast(int, arguments["line"]),
        cast(str, arguments["card_hash"]),
        answer,
    )


def _step(step: Step, arguments: Mapping[str, object]) -> Mapping[str, object]:
    """The call of the step writer with arguments whose defects were already refused;
    the item number, or the title stripped, is its target."""
    target = arguments[ITEM] if ITEM in arguments else cast(str, arguments[TITLE]).strip()
    return step(
        cast(str, arguments[REPOSITORY]),
        cast(str, arguments[STEP]).strip(),
        cast(int | str, target),
        _step_card(arguments),
    )


def _answer_step(answer_step: AnswerStep, arguments: Mapping[str, object]) -> Mapping[str, object]:
    """The call of the step answer writer with arguments whose defects were already
    refused."""
    text = cast(str, arguments[TEXT]).strip() if TEXT in arguments else ""
    result: item_step.StepResult = (
        item_step.StepFailed(text) if arguments[RESULT] == FAILED else item_step.StepSucceeded()
    )
    return answer_step(
        cast(str, arguments[REPOSITORY]),
        cast(int, arguments[ITEM]),
        cast(str, arguments[STEP]).strip(),
        result,
    )


def _said_twice(arguments: Mapping[str, object]) -> item_said_twice.SaidTwice:
    """What the said-twice arguments, whose defects were already refused, report: `title`,
    `concerns` and `source` stripped, `words` exactly as given."""
    return item_said_twice.SaidTwice(
        title=cast(str, arguments[TITLE]).strip(),
        cause=cast(str, arguments[item_said_twice.CAUSE_KEY]),
        concerns=cast(str, arguments[item_said_twice.CONCERNS_KEY]).strip(),
        words=cast(str, arguments[item_said_twice.WORDS_KEY]),
        source=cast(str, arguments[item_quote.SOURCE_KEY]).strip(),
        said_on=card_rules.written_day(arguments.get(item_said_twice.SAID_ON_KEY)),
    )


def _step_card(arguments: Mapping[str, object]) -> item_step.StepCard:
    """The card of `step` arguments whose defects were already refused."""
    purpose, paste, expected = (
        cast(str, arguments[key]).strip() for key in item_step.REQUIRED_KEYS
    )
    return item_step.StepCard(purpose, paste, expected)


def _is_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _no_arguments(tool: str) -> Callable[[Mapping[str, object]], list[str]]:
    """The defects of a call of `tool`, which takes none: any argument."""

    def defects(arguments: Mapping[str, object]) -> list[str]:
        return [f"{tool} takes no arguments"] if arguments else []

    return defects


def _read_inbox_defects(arguments: Mapping[str, object]) -> list[str]:
    """Every defect of `read_inbox`' arguments: an unknown key, a `repository` that
    is no string."""
    defects = [f"unknown argument: {key}" for key in arguments if key != REPOSITORY]
    if REPOSITORY in arguments and not isinstance(arguments[REPOSITORY], str):
        defects.append("repository must be a string")
    return defects


def _envelope_defects(arguments: Mapping[str, object], allowed: tuple[str, ...]) -> list[str]:
    """The defects both writing tools share: an unknown key, a `repository` that
    is no string, an `item` the card contract refuses."""
    defects = [f"unknown argument: {key}" for key in arguments if key not in allowed]
    defects.extend(card_contract.repository_defects(arguments.get("repository")))
    defects.extend(card_contract.item_defects(arguments.get("item")))
    return defects


def _read_rulings_defects(arguments: Mapping[str, object]) -> list[str]:
    """Every defect of `read_rulings`' arguments: an unknown key, a `question`
    that is missing, no string or blank. What it can search for is the search's
    to judge."""
    defects = [f"unknown argument: {key}" for key in arguments if key != QUESTION]
    if not isinstance(arguments.get(QUESTION), str):
        defects.append(f"{QUESTION} must be a string")
    elif _is_blank(arguments, QUESTION):
        defects.append(f"{QUESTION} must not be blank")
    return defects


def _ask_defects(arguments: Mapping[str, object]) -> list[str]:
    """Every defect of the envelope of `ask`'s arguments and a NUL character in the card.
    The card's other values are the grammar's to judge."""
    card = {key: value for key, value in arguments.items() if key not in ENVELOPE_KEYS}
    return [
        *_envelope_defects(arguments, (*ENVELOPE_KEYS, *expectation_grammar.CARD_KEYS)),
        *card_contract.card_nul_defects(card),
    ]


def _record_answer_defects(arguments: Mapping[str, object]) -> list[str]:
    """Every defect of `record_answer`'s arguments: the envelope's, a `line` that
    is no integer, a `card_hash` that is no string, not exactly one of `option`
    and `other`, either of them no string, a blank `other`. Whether the line,
    the hash and the letter fit the item is the ruling's to judge."""
    defects = _envelope_defects(arguments, RECORD_KEYS)
    if not _is_integer(arguments.get("line")):
        defects.append("line must be an integer")
    if not isinstance(arguments.get("card_hash"), str):
        defects.append("card_hash must be a string")
    given = [key for key in (OPTION, OTHER) if key in arguments]
    if len(given) != 1:
        defects.append(f"give exactly one of {OPTION} and {OTHER}")
    defects.extend(
        f"{key} must be a string" for key in given if not isinstance(arguments[key], str)
    )
    other = arguments.get(OTHER)
    if isinstance(other, str) and not other.strip():
        defects.append(f"{OTHER} must not be blank")
    return defects


def _step_defects(arguments: Mapping[str, object]) -> list[str]:
    """Every defect of `step`'s arguments: an unknown key, a `repository`, `step`
    or `title` that is no string, an `item` the card contract refuses, not exactly one of
    `item` and `title`, a blank `step` or `title`. Whether the item or the
    repository exists is the writer's to judge."""
    defects = [f"unknown argument: {key}" for key in arguments if key not in STEP_KEYS]
    given = [key for key in (ITEM, TITLE) if key in arguments]
    named = (STEP, *(key for key in given if key == TITLE))
    defects.extend(card_contract.repository_defects(arguments.get(REPOSITORY)))
    defects.extend(
        f"{key} must be a string" for key in named if not isinstance(arguments.get(key), str)
    )
    if ITEM in given:
        defects.extend(card_contract.item_defects(arguments[ITEM]))
    if len(given) != 1:
        defects.append(f"give exactly one of {ITEM} and {TITLE}")
    defects.extend(
        f"{key} must not be blank"
        for key in (STEP, *given, *STEP_CARD_PURPOSES)
        if _is_blank(arguments, key)
    )
    defects.extend(_step_card_defects(arguments))
    defects.extend(
        item_step.step_rule_defects(*(_stripped_text(arguments, key) for key in RULED_KEYS))
    )
    return defects


def _record_said_twice_defects(arguments: Mapping[str, object]) -> list[str]:
    """Every defect of `record_said_twice`'s arguments: an unknown key, a missing required
    key, a value that is no string or no UTF-8 text, a `said_on` that is no `YYYY-MM-DD`
    day, a blank or multi-line `title`. What the grammar refuses of the other values, and
    whether the repository exists, is the writer's to judge."""
    defects = [f"unknown argument: {key}" for key in arguments if key not in SAID_TWICE_KEYS]
    defects.extend(f"{key} is required" for key in SAID_TWICE_REQUIRED if key not in arguments)
    defects.extend(
        f"{key} must be a string"
        for key in SAID_TWICE_KEYS
        if key in arguments and not isinstance(arguments[key], str)
    )
    defects.extend(
        f"{key} must be text encodable as UTF-8"
        for key in SAID_TWICE_REQUIRED
        if _unencodable(arguments.get(key))
    )
    said_on = arguments.get(item_said_twice.SAID_ON_KEY)
    if isinstance(said_on, str) and card_rules.written_day(said_on) is None:
        defects.append(f"{item_said_twice.SAID_ON_KEY} must be a day written YYYY-MM-DD")
    title = _stripped_text(arguments, TITLE)
    if _is_blank(arguments, TITLE):
        defects.append(f"{TITLE} must not be blank")
    elif not card_rules.is_one_line(title):
        defects.append(f"{TITLE} must be one line")
    return defects


def _answer_step_defects(arguments: Mapping[str, object]) -> list[str]:
    """Every defect of `answer_step`'s arguments: the envelope's, a `step` that is no
    string or blank, a `result` that is neither of the two, a `text` that is no string,
    blank where `result` needs one, or given with Erfolgreich. Whether the step fits the
    item is the writer's to judge."""
    defects = _envelope_defects(arguments, ANSWER_STEP_KEYS)
    if not isinstance(arguments.get(STEP), str) or _is_blank(arguments, STEP):
        defects.append(f"{STEP} must be the non-blank step line read_inbox showed")
    kind = arguments.get(RESULT)
    if kind not in RESULT_KINDS:
        defects.append(f"{RESULT} must be one of {', '.join(RESULT_KINDS)}")
    text = arguments.get(TEXT)
    if TEXT in arguments and not isinstance(text, str):
        defects.append(f"{TEXT} must be a string")
    elif kind == SUCCEEDED and TEXT in arguments:
        defects.append(f"{TEXT} must not be given with {SUCCEEDED}")
    elif kind == FAILED and (text is None or _is_blank(arguments, TEXT)):
        defects.append(f"{TEXT} is required with {kind} and must not be blank")
    return defects


def _step_card_defects(arguments: Mapping[str, object]) -> list[str]:
    """The required card field that is missing, naming what it is for, and the card
    field that is no string."""
    defects = [
        f"{key} is required: {STEP_CARD_PURPOSES[key]}"
        for key in item_step.REQUIRED_KEYS
        if key not in arguments
    ]
    defects.extend(
        f"{key} must be a string"
        for key in STEP_CARD_PURPOSES
        if key in arguments and not isinstance(arguments[key], str)
    )
    return defects


def _stripped_text(arguments: Mapping[str, object], key: str) -> str:
    """The stripped string `key` holds, empty when it is none, which no rule refuses."""
    value = arguments.get(key)
    return value.strip() if isinstance(value, str) else ""


def _unencodable(value: object) -> bool:
    """Whether `value` is a string that cannot be written as UTF-8, a lone surrogate."""
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def _is_blank(arguments: Mapping[str, object], key: str) -> bool:
    value = arguments.get(key)
    return isinstance(value, str) and not value.strip()


def _answered(request_id: int | str, produce: Callable[[], Mapping[str, object]]) -> str:
    """The tool result of `produce`'s JSON, or the tool error of its refusal."""
    try:
        answer = dict(produce())
    except protocol.ClaimError as refusal:
        return _result(request_id, _tool_error(str(refusal)))
    except Exception as failure:
        return _result(request_id, _tool_error(f"{type(failure).__name__}: {failure}"))
    return _result(
        request_id,
        {
            "content": [{"type": "text", "text": json.dumps(answer)}],
            "structuredContent": answer,
            "isError": False,
        },
    )


def _tool_error(reason: str) -> dict[str, object]:
    return {"content": [{"type": "text", "text": reason}], "isError": True}


def _result(request_id: int | str, result: Mapping[str, object]) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result})


def _error(request_id: int | str | None, code: int, message: str) -> str:
    error = {"code": code, "message": message}
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "error": error})
