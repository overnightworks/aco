"""The state-ref adapter's single-item read, and the repair of a malformed item."""

import hashlib
from pathlib import Path

import pytest
from board_fixtures import block_body
from store_fixtures import item_record

from aco import forge, items, protocol, workboard
from aco.body import render_block
from aco.state_board import StateRefBoard

_ITEM_ID = "aco-000002"


class _ReadOnlyWriter:
    """An `ItemWriter` for a test that only reads: any write is the test's defect."""

    def write_item(self, item_id: str, **_arguments: object) -> protocol.ObjectId:
        raise AssertionError(f"unexpected write to item {item_id}")

    def close_item(self, item_id: str, **_arguments: object) -> protocol.ObjectId:
        raise AssertionError(f"unexpected close of item {item_id}")


def _item_file(title: str, parent: str | None = None, blocked_by: tuple[str, ...] = ()) -> bytes:
    block = {
        "version": 1,
        "now": "Build it.",
        "next": "Ship it.",
        "done_when": "It is shipped.",
        "record": item_record(
            title=title, state="open", kind="task", parent=parent, blocked_by=blocked_by
        ),
    }
    body = block_body(render_block(block).removesuffix("\n"), before="Prose.\n\n", after="")
    return body.encode()


def _board(item_files: dict[str, bytes]) -> StateRefBoard:
    return StateRefBoard(
        repository=forge.RepositoryId("file", ("acme",), "items"),
        default_branch="main",
        item_files=item_files,
        item_oids={
            name.removesuffix(".md"): protocol.ObjectId(hashlib.sha1(b"item").hexdigest())  # noqa: S324 - a git object id is SHA-1 by definition
            for name in item_files
        },
        writer=_ReadOnlyWriter(),
    )


def _board_with_one_open_task() -> StateRefBoard:
    return _board({f"{_ITEM_ID}.md": _item_file("Slice")})


def test_a_state_ref_item_reads_as_a_members_item() -> None:
    board = _board_with_one_open_task()

    reference = board.item_reference(items.item_number(_ITEM_ID))

    assert reference.author_is_member is True


def test_a_child_of_an_unreadable_item_reads_its_parent_with_the_kind_unknown() -> None:
    """A blank-title parent is unreadable; its child still reads as nested."""
    child_id = "aco-000003"
    board = _board(
        {f"{_ITEM_ID}.md": _item_file(""), f"{child_id}.md": _item_file("Child", _ITEM_ID)}
    )

    parent = board.parent_issue(items.item_number(child_id))

    assert parent is not None
    assert (parent.reference.number, parent.kind) == (items.item_number(_ITEM_ID), None)


def test_a_childs_item_reference_carries_its_parent_number() -> None:
    """ITEM-82."""
    child_id = "aco-000003"
    board = _board(
        {f"{_ITEM_ID}.md": _item_file("Slice"), f"{child_id}.md": _item_file("Child", _ITEM_ID)}
    )

    references = board.item_references([items.item_number(_ITEM_ID), items.item_number(child_id)])

    assert [reference.parent for reference in references.values()] == [
        None,
        items.item_number(_ITEM_ID),
    ]


def test_an_item_reference_of_a_child_whose_parent_is_missing_still_reads() -> None:
    """ITEM-82."""
    board = _board({f"{_ITEM_ID}.md": _item_file("Slice", "aco-ffffff")})

    reference = board.item_reference(items.item_number(_ITEM_ID))

    assert reference.parent == items.item_number("aco-ffffff")


def test_a_listed_child_names_its_parent_without_reading_it() -> None:
    """ABRD-194."""
    child_id = "aco-000003"
    board = _board(
        {f"{_ITEM_ID}.md": _item_file("Slice"), f"{child_id}.md": _item_file("Child", _ITEM_ID)}
    )

    listed = {issue.number: issue.parent for issue in board.list_open_board_issues()}

    assert listed == {
        items.item_number(_ITEM_ID): None,
        items.item_number(child_id): workboard.IssueReference(
            board.repository.path, items.item_number(_ITEM_ID)
        ),
    }


def test_a_state_ref_board_reads_no_file_at_a_commit() -> None:
    board = _board({})
    notes = Path("notes.txt")

    with pytest.raises(forge.ForgeUnsupportedError, match="no pull request landings"):
        board.file_at_commit(notes, "a" * 40)


def test_a_state_ref_number_is_no_pull_request_though_an_item_holds_it() -> None:
    board = _board_with_one_open_task()

    assert board.find_landing(items.item_number(_ITEM_ID)) is None


_OTHER_ID = "aco-000003"
_MISSING_ID = "aco-ffffff"
_DANGLING_PARENT = f"item {_MISSING_ID} is referenced as a parent but does not exist"
_DANGLING_BLOCKER = f"item {_ITEM_ID} lists blocker {_MISSING_ID}, which does not exist"


@pytest.mark.parametrize(
    ("parent", "blocked_by", "refusal_starts"),
    [
        pytest.param(_MISSING_ID, (), _DANGLING_PARENT, id="missing-parent"),
        pytest.param(None, (_MISSING_ID,), _DANGLING_BLOCKER, id="missing-blocker"),
        pytest.param(
            _OTHER_ID,
            (),
            f"item {_OTHER_ID} has a malformed aco block",
            id="another-malformed-item-as-parent",
        ),
        pytest.param(
            None,
            (_OTHER_ID,),
            f"item {_OTHER_ID} has a malformed aco block",
            id="another-malformed-item-as-blocker",
        ),
        pytest.param(
            _ITEM_ID,
            (),
            f"item {_ITEM_ID} has a malformed aco block",
            id="itself-as-parent",
        ),
        pytest.param(
            None,
            (_ITEM_ID,),
            f"item {_ITEM_ID} has a malformed aco block",
            id="itself-as-blocker",
        ),
    ],
)
def test_a_repair_naming_an_unresolved_relation_refuses_before_any_write(
    parent: str | None, blocked_by: tuple[str, ...], refusal_starts: str
) -> None:
    """ITEM-40: a repaired `[record]`'s `parent` or `blocked_by` naming a missing item refuses
    PIN-16/PIN-17's sentence, a malformed one or the item itself the malformed item's own
    refusal; the board's writer fails any write."""
    board = _board({f"{_ITEM_ID}.md": _item_file(""), f"{_OTHER_ID}.md": _item_file("")})
    repair = _item_file("Repaired", parent, blocked_by).decode()

    with pytest.raises(protocol.ClaimError) as refused:
        board.update_item_body(items.item_number(_ITEM_ID), repair, replacing="")

    assert str(refused.value).startswith(refusal_starts)
