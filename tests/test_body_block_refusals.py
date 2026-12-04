"""The sentences `aco check -` prints for a defective `aco` block: each case is
one line of docs/specs/body-block.spec.md, its id naming the line it proves."""

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from option_cards import malformed

from aco import body

_LOCAL_DATE = "2026-09-06"
_RECORD_TOML = (
    '\n[record]\ntitle = "T"\nstate = "open"\nlabels = []\nblocked_by = []\n'
    'created_at = "2026-09-10T00:00:00Z"\nupdated_at = "2026-09-15T00:00:00Z"\n'
)


def _printed(text: str, storage: body.Storage = body.Storage.GITHUB) -> list[str]:
    parsed = body.parse_body(text, storage=storage)
    assert parsed.read_state is body.BodyReadState.MALFORMED
    return [body.body_defect_text(defect) for defect in parsed.contract.defects]


def _with_block(tail: str) -> str:
    return block_body(MINIMAL_BLOCK_TOML + tail)


def test_a_documentation_fence_quoting_an_aco_fence_is_no_block() -> None:
    """Spec: BODY-05"""
    quoted = "````md\n```aco\n" + MINIMAL_BLOCK_TOML + "```\n````\n"

    assert _printed(quoted) == [malformed("aco", "no aco block")]


@pytest.mark.parametrize(
    ("block", "printed"),
    [
        pytest.param(
            'now = "N"\nnext = "X"\ndone_when = "D"\n',
            [malformed("version", "version is required and must be 1")],
            id="BODY-08",
        ),
        *(
            pytest.param(
                f"version = {value}\n" + MINIMAL_BLOCK_TOML.split("\n", 1)[1],
                [malformed("version", "version must be exactly 1")],
                id=f"BODY-09-{name}",
            )
            for name, value in (("two", "2"), ("string", '"1"'), ("boolean", "true"))
        ),
        pytest.param(
            "version = 1\n",
            [
                malformed("now", "now is required"),
                malformed("next", "next is required"),
                malformed("done_when", "done_when is required"),
            ],
            id="BODY-10",
        ),
        *(
            pytest.param(
                MINIMAL_BLOCK_TOML.replace(f'{key} = "', f"{key} = 1 #", 1),
                [malformed(key, f"{key} must be a string")],
                id=f"BODY-11-{key}",
            )
            for key in ("now", "next", "done_when")
        ),
    ],
)
def test_a_defective_block_head_prints_its_sentence(block: str, printed: list[str]) -> None:
    """Spec: BODY-08, BODY-09, BODY-10, BODY-11"""
    assert _printed(block_body(block)) == printed


@pytest.mark.parametrize(
    ("tail", "printed"),
    [
        pytest.param(
            _RECORD_TOML.replace('"open"', '"paused"'),
            [malformed("record.state", "record.state must be open or closed")],
            id="BODY-17",
        ),
        pytest.param(
            _RECORD_TOML.replace('"open"', '"closed"'),
            [
                malformed(
                    "record.closed_at", "record.closed_at is required when record.state is closed"
                )
            ],
            id="BODY-18",
        ),
        pytest.param(
            _RECORD_TOML.replace("2026-09-10T00:00:00Z", "yesterday"),
            [malformed("record.created_at", "record.created_at must be an RFC 3339 UTC timestamp")],
            id="BODY-19",
        ),
        pytest.param(
            _RECORD_TOML + "colour = 1\n",
            [malformed("record.colour", "unknown key record.colour")],
            id="BODY-20",
        ),
    ],
)
def test_a_defective_record_prints_its_sentence(tail: str, printed: list[str]) -> None:
    """Spec: BODY-17, BODY-18, BODY-19, BODY-20"""
    assert _printed(_with_block(tail), body.Storage.STATE_REF) == printed


@pytest.mark.parametrize(
    ("wait", "printed"),
    [
        pytest.param('"not a table"', [malformed("wait", "wait must be a table")], id="BODY-21"),
        pytest.param(
            f"{{ since = {_LOCAL_DATE} }}",
            [malformed("wait", "wait must name exactly one of operator, until, trigger")],
            id="BODY-22-none",
        ),
        pytest.param(
            f'{{ operator = "O", trigger = "T", since = {_LOCAL_DATE} }}',
            [malformed("wait", "wait must name exactly one of operator, until, trigger")],
            id="BODY-22-two",
        ),
        pytest.param(
            '{ trigger = "T" }',
            [malformed("wait.since", "wait.since must be a TOML local date")],
            id="BODY-23-missing",
        ),
        pytest.param(
            f'{{ trigger = "T", since = {_LOCAL_DATE}, odd = 1 }}',
            [malformed("wait.odd", "unknown key wait.odd")],
            id="BODY-24",
        ),
        *(
            pytest.param(
                f"{{ {key} = {value}, since = {_LOCAL_DATE} }}",
                [malformed(f"wait.{key}", f"wait.{key} must be a non-empty string")],
                id=f"BODY-112-{key}-{shape}",
            )
            for key in ("operator", "trigger")
            for shape, value in (("blank", '"  "'), ("number", "1"))
        ),
        pytest.param(
            f'{{ until = "soon", since = {_LOCAL_DATE} }}',
            [malformed("wait.until", "wait.until must be a TOML local date")],
            id="BODY-113",
        ),
    ],
)
def test_a_defective_wait_prints_its_sentence(wait: str, printed: list[str]) -> None:
    """Spec: BODY-21, BODY-22, BODY-23, BODY-24, BODY-112, BODY-113"""
    assert _printed(_with_block(f"wait = {wait}\n")) == printed


_RULED_ENTRY = f'[[expectation]]\ntext = "T"\nruling = "yes"\nruled_on = {_LOCAL_DATE}\n'
_ROW = '[[slice]]\nindex = 1\ntitle = "A"\n'
_HANDOVER_ENTRIES = f'from = "a"\nto = "b"\nreason = "r"\non = {_LOCAL_DATE}\n'


@pytest.mark.parametrize(
    ("tail", "printed"),
    [
        pytest.param(
            'handover = "x"\n',
            [malformed("handover", "handover must be a table")],
            id="BODY-114",
        ),
        *(
            pytest.param(
                f"[handover]\n{_HANDOVER_ENTRIES}".replace(f'{key} = "', f"{key} = {value} #", 1),
                [
                    malformed(
                        f"handover.{key}",
                        f"handover.{key} must be a non-empty one-line string",
                    )
                ],
                id=f"BODY-115-{key}-{shape}",
            )
            for key in ("from", "to", "reason")
            for shape, value in (("blank", '" "'), ("number", "1"), ("multi-line", '"a\\nb"'))
        ),
        pytest.param(
            '[handover]\nfrom = "a"\nto = "b"\nreason = "r"\n',
            [malformed("handover.on", "handover.on must be a TOML local date")],
            id="BODY-116-missing",
        ),
        pytest.param(
            f"[handover]\n{_HANDOVER_ENTRIES}odd = 1\n",
            [malformed("handover.odd", "unknown key handover.odd")],
            id="BODY-117",
        ),
        pytest.param(
            'expectation = "x"\n',
            [malformed("expectation", "expectation must be an array of tables")],
            id="BODY-25",
        ),
        pytest.param(
            'expectation = ["x"]\n',
            [malformed("expectation[0]", "expectation[0] must be a table")],
            id="BODY-26",
        ),
        *(
            pytest.param(
                f"{_RULED_ENTRY}example = {value}\n",
                [
                    malformed(
                        "expectation[0].example",
                        "expectation[0].example must be a non-empty string",
                    )
                ],
                id=f"BODY-36-{shape}",
            )
            for shape, value in (("blank", '" "'), ("number", "1"))
        ),
        pytest.param(
            'slice = "x"\n', [malformed("slice", "slice must be an array of tables")], id="BODY-43"
        ),
        pytest.param(
            'slice = ["x"]\n', [malformed("slice[0]", "slice[0] must be a table")], id="BODY-44"
        ),
        *(
            pytest.param(
                f'[[slice]]\n{index}title = "A"\n',
                [malformed("slice[0].index", "slice[0].index must be a positive integer")],
                id=f"BODY-45-{shape}",
            )
            for shape, index in (
                ("missing", ""),
                ("zero", "index = 0\n"),
                ("negative", "index = -1\n"),
                ("string", 'index = "1"\n'),
            )
        ),
        pytest.param(
            '[[slice]]\nindex = 4\ntitle = "A"\n[[slice]]\nindex = 4\ntitle = "B"\n',
            [malformed("slice[1].index", "slice[1].index duplicates slice index 4")],
            id="BODY-46",
        ),
        *(
            pytest.param(
                f"[[slice]]\nindex = 1\n{title}",
                [malformed("slice[0].title", "slice[0].title must be a non-empty string")],
                id=f"BODY-47-{shape}",
            )
            for shape, title in (
                ("missing", ""),
                ("blank", 'title = " "\n'),
                ("number", "title = 1\n"),
            )
        ),
        pytest.param(
            f"{_ROW}odd = 1\n",
            [malformed("slice[0].odd", "unknown key slice[0].odd")],
            id="BODY-48",
        ),
    ],
)
def test_a_defective_table_prints_its_sentence(tail: str, printed: list[str]) -> None:
    """Spec: BODY-25, BODY-26, BODY-36, BODY-43, BODY-44, BODY-45, BODY-46, BODY-47, BODY-48,
    BODY-114, BODY-115, BODY-116, BODY-117"""
    assert _printed(_with_block(tail)) == printed
