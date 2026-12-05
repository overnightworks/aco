"""The sentences `aco check -` prints for a defective `aco` block head or table
(docs/specs/body-block.spec.md), each case named for the defect it refuses."""

import pytest
from board_fixtures import MINIMAL_BLOCK_TOML, block_body
from cli_fixtures import run_cli
from option_cards import malformed

from aco import body

_LOCAL_DATE = "2026-09-06"


def _printed(text: str) -> list[str]:
    parsed = body.parse_body(text, storage=body.Storage.GITHUB)
    assert parsed.read_state is body.BodyReadState.MALFORMED
    return [body.body_defect_text(defect) for defect in parsed.contract.defects]


def _with_block(tail: str) -> str:
    return block_body(MINIMAL_BLOCK_TOML + tail)


@pytest.mark.parametrize(
    ("raw_body", "printed"),
    [
        pytest.param(
            "````md\n```aco\n" + MINIMAL_BLOCK_TOML + "```\n````\n",
            [malformed("aco", "no aco block")],
            id="aco-fence-quoted-in-a-documentation-fence",
        ),
        pytest.param(
            block_body('now = "N"\nnext = "X"\ndone_when = "D"\n'),
            [malformed("version", "version is required and must be 1")],
            id="version-missing",
        ),
        *(
            pytest.param(
                block_body(f"version = {value}\n" + MINIMAL_BLOCK_TOML.split("\n", 1)[1]),
                [malformed("version", "version must be exactly 1")],
                id=f"version-{name}-is-not-exactly-one",
            )
            for name, value in (("two", "2"), ("string", '"1"'), ("boolean", "true"))
        ),
        pytest.param(
            block_body("version = 1\n"),
            [
                malformed("now", "now is required"),
                malformed("next", "next is required"),
                malformed("done_when", "done_when is required"),
            ],
            id="every-key-missing",
        ),
        *(
            pytest.param(
                block_body(MINIMAL_BLOCK_TOML.replace(f'{key} = "', f"{key} = 1 #", 1)),
                [malformed(key, f"{key} must be a string")],
                id=f"{key}-not-a-string",
            )
            for key in ("now", "next", "done_when")
        ),
    ],
)
@pytest.mark.usefixtures("clone")
def test_check_prints_a_defective_block_head_and_exits_two(
    capsys: pytest.CaptureFixture[str], raw_body: str, printed: list[str]
) -> None:
    """Spec: BODY-05, BODY-08, BODY-10, BODY-11"""
    result = run_cli(["check", "-"], capsys, stdin=raw_body)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        "".join(f"{line}\n" for line in printed),
    )


_RULED_ENTRY = f'[[expectation]]\ntext = "T"\nruling = "yes"\nruled_on = {_LOCAL_DATE}\n'
_ROW = '[[slice]]\nindex = 1\ntitle = "A"\n'


@pytest.mark.parametrize(
    ("tail", "printed"),
    [
        pytest.param(
            'expectation = "x"\n',
            [malformed("expectation", "expectation must be an array of tables")],
            id="expectation-not-an-array",
        ),
        pytest.param(
            'expectation = ["x"]\n',
            [malformed("expectation[0]", "expectation[0] must be a table")],
            id="expectation-entry-not-a-table",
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
                id=f"example-{shape}",
            )
            for shape, value in (("blank", '" "'), ("number", "1"))
        ),
        pytest.param(
            'slice = "x"\n',
            [malformed("slice", "slice must be an array of tables")],
            id="slice-not-an-array",
        ),
        pytest.param(
            'slice = ["x"]\n',
            [malformed("slice[0]", "slice[0] must be a table")],
            id="slice-entry-not-a-table",
        ),
        *(
            pytest.param(
                f'[[slice]]\n{index}title = "A"\n',
                [malformed("slice[0].index", "slice[0].index must be a positive integer")],
                id=f"slice-index-{shape}",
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
            id="slice-index-duplicated",
        ),
        *(
            pytest.param(
                f"[[slice]]\nindex = 1\n{title}",
                [malformed("slice[0].title", "slice[0].title must be a non-empty string")],
                id=f"slice-title-{shape}",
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
            id="slice-unknown-key",
        ),
    ],
)
def test_a_defective_table_prints_its_sentence(tail: str, printed: list[str]) -> None:
    """Spec: BODY-25, BODY-26, BODY-36, BODY-43, BODY-44, BODY-45, BODY-46, BODY-47, BODY-48"""
    assert _printed(_with_block(tail)) == printed


@pytest.mark.usefixtures("clone")
@pytest.mark.parametrize(
    "version",
    [
        pytest.param("1.0", id="float"),
        pytest.param("2", id="two"),
        pytest.param('"1"', id="string"),
        pytest.param("true", id="boolean"),
    ],
)
def test_check_refuses_a_version_that_is_not_the_integer_one(
    capsys: pytest.CaptureFixture[str], version: str
) -> None:
    """Spec: BODY-09"""
    raw_body = block_body(f"version = {version}\n" + MINIMAL_BLOCK_TOML.split("\n", 1)[1])
    result = run_cli(["check", "-"], capsys, stdin=raw_body)
    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        "body malformed: version: version must be exactly 1\n",
    )


@pytest.mark.usefixtures("clone")
def test_check_accepts_a_block_without_size(capsys: pytest.CaptureFixture[str]) -> None:
    """Spec: BODY-57"""
    result = run_cli(["check", "-"], capsys, stdin=_with_block(""))

    assert (result.status, result.stdout, result.stderr) == (0, "body ok\n", "")


@pytest.mark.usefixtures("clone")
def test_check_accepts_a_block_scope_and_a_slice_row_scope(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: BODY-53"""
    tail = 'scope = ["README.md", "docs"]\n[[slice]]\nindex = 1\ntitle = "A"\nscope = ["docs"]\n'

    result = run_cli(["check", "-"], capsys, stdin=_with_block(tail))

    assert (result.status, result.stdout, result.stderr) == (0, "body ok\n", "")
