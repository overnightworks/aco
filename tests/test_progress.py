"""The progress view's numbers (docs/specs/serve.spec.md, ABRD-131 to ABRD-137)."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace

import pytest
from board_fixtures import board_issue, complete_contract, container_with_children, slice_entries

from aco import body, forge, forge_records, lane_measure, progress
from aco.body import ItemKind, Size
from aco.lane_record import LaneOutcome, LaneRecord, RecordedLane

pytestmark = pytest.mark.integration


type Arranged = tuple[forge_records.Issue, forge_records.ChildList]

NO_LANE_RECORDS = lane_measure.lane_prices(())
NO_ACTUALS: Mapping[int, lane_measure.ItemActuals] = {}
CLOSED_CHILD = 1000
"""The number `container_with_children` gives a container's first closed child."""


def _container(
    number: int,
    *,
    closed: int,
    open_count: int = 0,
    uncut: int = 0,
    member: bool = True,
    parent_in: str | None = None,
    foreign_open: tuple[forge_records.IssueReference, ...] = (),
) -> Arranged:
    container, children = container_with_children(
        number,
        closed=closed,
        open_children=tuple(range(1, open_count + 1)),
        title=f"Container {number}",
        body=complete_contract("Build.", slice=slice_entries(*(f"S{n}" for n in range(uncut)))),
        foreign_open=foreign_open,
    )
    parent = None if parent_in is None else forge_records.IssueReference(parent_in, 1)
    return replace(container, author_is_member=member, parent=parent), children


def _read(
    arranged: list[Arranged],
    *,
    operator_steps: frozenset[int] = frozenset(),
    landed: frozenset[int] = frozenset(),
    relations_of: Callable[[Iterable[int]], Mapping[int, forge.ItemRelations]] | None = None,
    open_items: tuple[forge_records.Issue, ...] = (),
    prices: lane_measure.LanePrices | None = NO_LANE_RECORDS,
    actuals: Mapping[int, lane_measure.ItemActuals] | None = NO_ACTUALS,
) -> progress.Progress | progress.ProgressUnavailable:
    listed = {issue.number: children for issue, children in arranged}
    return progress.of(
        [*(issue for issue, _children in arranged), *open_items],
        storage=body.Storage.GITHUB,
        marks=progress.Marks(operator_steps, landed, prices, actuals),
        relations_of=relations_of or (lambda numbers: _listed_relations(listed, numbers)),
    )


def _listed_relations(
    listed: Mapping[int, forge_records.ChildList], numbers: Iterable[int]
) -> Mapping[int, forge.ItemRelations]:
    return {number: forge.ItemRelations(children=listed[number]) for number in numbers}


def _shown(read: progress.Progress | progress.ProgressUnavailable) -> progress.Progress:
    assert isinstance(read, progress.Progress)
    return read


@pytest.mark.parametrize(
    ("closed", "open_count", "uncut", "planned", "percent"),
    [
        pytest.param(7, 31, 10, 48, 14, id="closed-over-children-and-uncut-rows"),
        pytest.param(199, 1, 0, 200, 99, id="rounds-down-never-up-to-one-hundred"),
        pytest.param(5, 0, 0, 5, 100, id="one-hundred-when-nothing-is-open-or-uncut"),
        pytest.param(3, 0, 1, 4, 75, id="an-uncut-row-keeps-it-below-one-hundred"),
        pytest.param(0, 0, 0, 0, None, id="nothing-planned-has-no-percent"),
    ],
)
def test_a_container_shows_closed_over_planned_children_and_uncut_rows(
    closed: int, open_count: int, uncut: int, planned: int, percent: int | None
) -> None:
    arranged = [_container(10, closed=closed, open_count=open_count, uncut=uncut)]

    shown = _shown(_read(arranged))

    assert [(c.closed, c.planned, c.percent) for c in shown.containers] == [
        (closed, planned, percent)
    ]
    assert (shown.closed, shown.planned, shown.percent) == (closed, planned, percent)
    assert (shown.open, shown.uncut) == (open_count, uncut)


def test_the_repository_line_sums_its_top_level_containers() -> None:
    arranged = [
        _container(10, closed=1, open_count=2, uncut=1),
        _container(20, closed=4, open_count=0, uncut=3),
    ]

    shown = _shown(_read(arranged))

    assert (shown.closed, shown.planned, shown.open, shown.uncut, shown.percent) == (
        5,
        11,
        2,
        4,
        45,
    )


@pytest.mark.parametrize(
    "parent_in",
    [
        pytest.param("owner/repo", id="parent-in-this-repository"),
        pytest.param("owner/other", id="parent-in-another-repository"),
    ],
)
def test_a_container_with_a_parent_is_nested_and_not_on_the_top_level(parent_in: str) -> None:
    arranged = [_container(10, closed=1, open_count=1, parent_in=parent_in)]

    shown = _shown(_read(arranged))

    assert (shown.containers, shown.planned) == ((), 0)


def test_only_a_parentless_container_stays_top_level_beside_a_nested_one() -> None:

    arranged = [
        _container(10, closed=1, open_count=1),
        _container(20, closed=9, parent_in="owner/repo"),
    ]

    shown = _shown(_read(arranged))

    assert [container.number for container in shown.containers] == [10]


@pytest.mark.parametrize(
    "arranged",
    [
        pytest.param(_container(10, closed=1, member=False), id="not-a-member's"),
        pytest.param(
            (board_issue(10, "Plain", complete_contract("Build."), kind=ItemKind.TASK), ()),
            id="not-a-container",
        ),
        pytest.param(
            (
                replace(_container(10, closed=1)[0], children_total=None, children_closed=None),
                (),
            ),
            id="a-container-the-forge-gave-no-counts",
        ),
        pytest.param(
            (
                replace(_container(10, closed=1)[0], unreadable=body.ContractDefect("body", "x")),
                (),
            ),
            id="an-unreadable-container",
        ),
    ],
)
def test_only_a_members_counted_container_is_shown(arranged: Arranged) -> None:
    """ABRD-138."""
    shown = _shown(_read([arranged]))

    assert shown.containers == ()


def test_the_operator_waiting_count_is_carried_per_repository() -> None:
    shown = _shown(_read([], operator_steps=frozenset({4, 5, 6})))

    assert shown.waiting == 3


def test_a_container_counts_from_its_sub_issue_list_not_from_its_summary() -> None:
    """ABRD-138."""
    issue, children = _container(10, closed=2, open_count=1)

    shown = _shown(_read([(replace(issue, children_closed=0, children_total=9), children)]))

    assert [(c.closed, c.open) for c in shown.containers] == [(2, 1)]


def test_a_closed_child_a_trunk_commit_names_is_landed_apart_from_other_closes() -> None:
    """ABRD-136."""
    arranged = [_container(10, closed=3)]

    shown = _shown(_read(arranged, landed=frozenset({CLOSED_CHILD, CLOSED_CHILD + 2})))

    assert [(c.closed, c.landed) for c in shown.containers] == [(3, 2)]
    assert (shown.closed, shown.landed) == (3, 2)


def test_an_open_child_a_trunk_commit_names_is_not_landed() -> None:
    """ABRD-136."""
    arranged = [_container(10, closed=0, open_count=1)]

    shown = _shown(_read(arranged, landed=frozenset({1})))

    assert shown.landed == 0


def test_a_closed_child_in_another_repository_is_never_landed() -> None:
    """ABRD-136."""
    issue, _children = _container(10, closed=0)
    foreign = forge_records.ForeignChild(
        forge_records.IssueReference("owner/other", CLOSED_CHILD), forge_records.ChildState.CLOSED
    )

    shown = _shown(_read([(issue, (foreign,))], landed=frozenset({CLOSED_CHILD})))

    assert [(c.closed, c.landed) for c in shown.containers] == [(1, 0)]


def test_a_container_waits_with_its_open_children_that_wait_on_the_operator() -> None:
    arranged = [
        _container(10, closed=1, open_count=3),
        _container(20, closed=0, open_count=1),
    ]

    shown = _shown(_read(arranged, operator_steps=frozenset({1, 3, 9})))

    assert [(c.number, c.waiting) for c in shown.containers] == [(10, 2), (20, 1)]
    assert shown.waiting == 3


def test_a_closed_child_that_waits_is_not_counted_as_waiting() -> None:
    arranged = [_container(10, closed=1)]

    shown = _shown(_read(arranged, operator_steps=frozenset({CLOSED_CHILD})))

    assert [c.waiting for c in shown.containers] == [0]


def test_a_foreign_open_child_is_open_but_never_waiting() -> None:
    foreign = forge_records.IssueReference("owner/other", 1)
    arranged = [_container(10, closed=0, foreign_open=(foreign,))]

    shown = _shown(_read(arranged, operator_steps=frozenset({1})))

    assert [(c.open, c.waiting) for c in shown.containers] == [(1, 0)]


def test_a_nested_container_reads_no_children() -> None:
    reads: list[int] = []

    def relations_of(numbers: Iterable[int]) -> Mapping[int, forge.ItemRelations]:
        reads.extend(numbers)
        return {}

    _read([_container(10, closed=1, parent_in="owner/repo")], relations_of=relations_of)

    assert reads == []


def test_a_failed_child_read_is_a_visible_state_not_a_number() -> None:
    """ABRD-135."""

    def failing_relations(numbers: Iterable[int]) -> Mapping[int, forge.ItemRelations]:
        raise forge.ForgeTransientError(f"no children of #{next(iter(numbers))}")

    read = _read([_container(10, closed=1)], relations_of=failing_relations)

    assert read == progress.ProgressUnavailable("no children of #10")


def _item(
    number: int, size: Size | None = None, *, kind: ItemKind | None = None
) -> forge_records.Issue:
    contract = (
        complete_contract("Go.") if size is None else complete_contract("Go.", size=size.value)
    )
    return board_issue(number, f"Item {number}", contract, kind=kind)


def _history(sizes: Mapping[Size | None, list[int]]) -> lane_measure.LanePrices:
    """The prices of finished items: each size's wall seconds, one item per entry."""
    lanes = [
        RecordedLane(
            1_000_000 + number,
            LaneRecord(LaneOutcome.LANDED, wall_seconds=seconds, item_size=size),
            number,
        )
        for number, (size, seconds) in enumerate(
            (size, seconds) for size, listed in sizes.items() for seconds in listed
        )
    ]
    return lane_measure.lane_prices(lanes)


FIVE_SMALL: dict[Size | None, list[int]] = {Size.SMALL: [100, 200, 300, 400, 500]}


def _container_of(read: progress.Progress | progress.ProgressUnavailable) -> progress.Container:
    [only] = _shown(read).containers
    return only


def test_a_container_prices_each_open_child_at_its_declared_size_and_the_rest_pooled() -> None:
    """Spec: ABRD-141, ABRD-143."""
    arranged = [_container(10, closed=0, open_count=3, uncut=1)]
    open_items = (_item(1, Size.SMALL), _item(2, Size.SMALL), _item(3, None))

    container = _container_of(_read(arranged, open_items=open_items, prices=_history(FIVE_SMALL)))

    assert container.lanes_left == 4
    assert container.estimate == lane_measure.RemainingWork(
        low_seconds=4 * 300,
        high_seconds=4 * 400,
        items=5,
        classes=(
            lane_measure.PricedClass(Size.SMALL, 2, lane_measure.Basis.MEASURED, 5),
            lane_measure.PricedClass(None, 2, lane_measure.Basis.POOLED, 5),
        ),
    )


def test_an_open_child_that_waits_on_the_operator_is_no_lane_left() -> None:
    """Spec: ABRD-140."""
    arranged = [_container(10, closed=0, open_count=2)]
    open_items = (_item(1, Size.SMALL), _item(2, Size.SMALL))

    container = _container_of(
        _read(
            arranged,
            open_items=open_items,
            operator_steps=frozenset({2}),
            prices=_history(FIVE_SMALL),
        )
    )

    assert (container.lanes_left, container.waiting) == (1, 1)


def test_a_nested_container_and_a_foreign_child_each_count_as_one_pooled_lane() -> None:
    """Spec: ABRD-141."""
    foreign = forge_records.IssueReference("owner/other", 5)
    arranged = [_container(10, closed=0, open_count=1, foreign_open=(foreign,))]
    open_items = (_item(1, Size.SMALL, kind=ItemKind.CONTAINER),)

    container = _container_of(_read(arranged, open_items=open_items, prices=_history(FIVE_SMALL)))

    assert container.lanes_left == 2
    assert isinstance(container.estimate, lane_measure.RemainingWork)
    assert [(entry.size, entry.lanes) for entry in container.estimate.classes] == [(None, 2)]


def test_a_container_with_no_lane_left_has_no_estimate() -> None:
    """Spec: ABRD-140."""
    container = _container_of(_read([_container(10, closed=3)], prices=_history(FIVE_SMALL)))

    assert (container.lanes_left, container.estimate) == (0, None)


@pytest.mark.parametrize(
    ("prices", "sentence"),
    [
        pytest.param(NO_LANE_RECORDS, "no lane records", id="no-records"),
        pytest.param(_history({Size.SMALL: [1, 2]}), "not enough lane records yet", id="too-few"),
        pytest.param(None, "lane records unreadable", id="unreadable"),
    ],
)
def test_a_container_without_a_range_says_why_and_keeps_its_counts(
    prices: lane_measure.LanePrices | None, sentence: str
) -> None:
    """Spec: ABRD-144."""
    arranged = [_container(10, closed=2, open_count=1, uncut=1)]

    container = _container_of(_read(arranged, prices=prices))

    assert (str(container.estimate), container.lanes_left, container.planned) == (sentence, 2, 4)


def test_a_container_lists_its_closed_children_in_number_order_with_their_actuals() -> None:
    """Spec: ABRD-147, ABRD-148, ABRD-149."""
    issue, children = _container(10, closed=0)
    closed = tuple(
        forge_records.ChildItem(number, forge_records.ChildState.CLOSED, f"Child {number}")
        for number in (30, 20, 25)
    )
    actuals = {
        20: lane_measure.ItemActuals(3600, 2),
        25: lane_measure.ItemActuals(None, None),
    }

    shown = _container_of(_read([(issue, (*children, *closed))], actuals=actuals))

    assert shown.closed_children == (
        progress.ClosedChild(20, "Child 20", lane_measure.ItemActuals(3600, 2)),
        progress.ClosedChild(25, "Child 25", lane_measure.ItemActuals(None, None)),
        progress.ClosedChild(30, "Child 30", None),
    )


def test_an_open_child_and_a_foreign_child_are_no_closed_child() -> None:
    """Spec: ABRD-147."""
    issue, _children = _container(10, closed=0, open_count=1)
    foreign = forge_records.ForeignChild(
        forge_records.IssueReference("owner/other", 7), forge_records.ChildState.CLOSED
    )
    open_child = forge_records.ChildItem(1, forge_records.ChildState.OPEN, "Open")

    shown = _container_of(_read([(issue, (open_child, foreign))]))

    assert shown.closed_children == ()


def test_unreadable_lane_records_leave_the_actuals_of_every_closed_child_unknown() -> None:
    """Spec: ABRD-150."""
    arranged = [_container(10, closed=1)]

    shown = _container_of(_read(arranged, prices=None, actuals=None))

    assert [child.actuals for child in shown.closed_children] == [
        lane_measure.ItemActuals(None, None)
    ]
