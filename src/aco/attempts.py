"""What was tried on a repository's board (`docs/specs/mcp.spec.md`): the members' items that
carry an `attempt` table, each as one row, and the per-repository read that lists them
under either storage. The read writes nothing."""

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from typing import cast

from . import body, forge, forge_records, inbox, item_attempt, session

CLOSED_BOUND = 30
"""How many closed attempts a repository's answer lists, the newest."""

_TABLE_KEYS = (
    item_attempt.TRIED_KEY,
    item_attempt.BEFORE_KEY,
    item_attempt.OUTCOME_KEY,
    item_attempt.ENDED_ON_KEY,
    item_attempt.WHY_KEY,
    item_attempt.EVIDENCE_KEY,
    item_attempt.REOPENS_WHEN_KEY,
)
_BEGINNING = datetime(1970, 1, 1, tzinfo=UTC)


def _json_value(value: object) -> object:
    return value.isoformat() if isinstance(value, date) else value


def _row(
    listed: inbox.ListedIssue,
    table: Mapping[str, object],
    defects: list[str],
    *,
    repository: forge.RepositoryId,
    storage: body.Storage,
) -> dict[str, object]:
    issue = listed.issue
    return {
        "number": issue.number,
        "title": issue.title,
        "url": inbox.item_url(repository, issue.number, storage=storage),
        "state": (forge.ItemState.OPEN if listed.is_open else forge.ItemState.CLOSED).value,
        "defects": defects,
        **{key: _json_value(table.get(key)) for key in _TABLE_KEYS},
    }


def attempt_rows(
    listed: Iterable[inbox.ListedIssue], *, repository: forge.RepositoryId, storage: body.Storage
) -> list[dict[str, object]]:
    """A row for each of `listed` whose block holds an `attempt` table, and for each one
    labelled `attempt` whose block does not read, with its defects; newest first."""
    rows: list[dict[str, object]] = []
    for item in listed:
        data = inbox.valid_block_data(item.issue, storage=storage)
        if data is not None:
            table = item_attempt.attempt_table(data)
            if table is not None:
                rows.append(_row(item, table, [], repository=repository, storage=storage))
        elif forge_records.has_label(item.issue.labels, item_attempt.ATTEMPT_LABEL):
            parsed = body.parse_body(item.issue.body, storage=storage)
            defects = [body.body_defect_text(defect) for defect in parsed.contract.defects]
            rows.append(_row(item, {}, defects, repository=repository, storage=storage))
    return sorted(rows, key=lambda row: cast("int", row["number"]), reverse=True)


def attempts_json(rows: list[dict[str, object]]) -> dict[str, object]:
    """Every open row and the newest `CLOSED_BOUND` closed ones of `rows`, with `more`, the
    closed ones left out."""
    closed = [row for row in rows if row["state"] == forge.ItemState.CLOSED.value]
    kept_closed = closed[:CLOSED_BOUND]
    listed = [
        row for row in rows if row["state"] == forge.ItemState.OPEN.value or row in kept_closed
    ]
    return {"attempts": listed, "more": len(closed) - len(kept_closed)}


def _closed_issue(reader: forge.ForgeReader, found: forge.ClosedIssue) -> forge_records.Issue:
    reference = reader.item_reference(found.number)
    return forge_records.Issue(
        found.number,
        found.title,
        (),
        cast("str", reference.body),
        "",
        "",
        author_is_member=reference.author_is_member,
        is_open=False,
    )


def _listed_in_state_ref(context: session.RunContext) -> tuple[inbox.ListedIssue, ...]:
    """The open items and the closed ones the state ref's `items/` tree holds, read from the
    peeked state: no forge request."""
    inbox.peek_observation(context)
    reader = context.forge
    closed = [
        _closed_issue(reader, found) for found in reader.list_recently_closed_issues(_BEGINNING)
    ]
    return inbox.listed_members(reader.list_open_board_issues(), closed)


def attempts_reading(context: session.RunContext) -> dict[str, object]:
    """The attempts of the board `context` is bound to; raises `protocol.ClaimError` when
    that board cannot be read."""
    storage = context.config.storage
    listed = (
        _listed_in_state_ref(context)
        if storage is body.Storage.STATE_REF
        else inbox.labelled_or_open(context, item_attempt.ATTEMPT_LABEL)
    )
    return attempts_json(attempt_rows(listed, repository=context.forge.repository, storage=storage))
