"""The TOML text `render_block` writes for a picture reads back byte-exact."""

import tomllib

import pytest
from board_fixtures import ruled_expectation

from aco.body import render_block

pytestmark = pytest.mark.integration


def test_render_block_round_trips_question_example_and_a_multiline_picture() -> None:
    """The picture round trip needs its own case: a multi-line
    SVG with embedded quotes and a backslash, a literal `\"\"\"` run that
    must not be mistaken for the closing delimiter, and a value ending in a
    trailing `"` right before the writer's own closing `\"\"\"` -- only a
    TOML multi-line basic string (`toml_text.toml_multiline_string`), not the
    single-line `toml_string` every other field uses, can carry this
    byte-exact."""
    picture = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">\n'
        '  <!-- a "quoted" comment with a back\\slash -->\n'
        '  <!-- a literal triple quote: """ -->\n'
        '  <circle cx="5" cy="5" r="4"/>\n'
        '</svg>"'
    )
    data = {
        "version": 1,
        "now": "N",
        "next": "X",
        "done_when": "D",
        "expectation": [
            ruled_expectation("Ruled", question="Ship it?", example="An example.", picture=picture)
        ],
    }

    reparsed = tomllib.loads(render_block(data))

    assert reparsed == data


@pytest.mark.parametrize(
    "control_character",
    [chr(code) for code in (*range(0x20), 0x7F)],
    ids=lambda character: f"U+{ord(character):04X}",
)
def test_render_block_round_trips_a_picture_carrying_any_control_character(
    control_character: str,
) -> None:
    """The picture writer escapes every control character the
    reader forbids literal in a multi-line basic string, so a picture the
    reader accepted -- an escaped U+000B, say -- is written back readable
    rather than as TOML `tomllib.loads` refuses."""
    data = {
        "version": 1,
        "now": "N",
        "next": "X",
        "done_when": "D",
        "expectation": [
            ruled_expectation("Ruled", picture=f"<svg>\n  before{control_character}after\n</svg>")
        ],
    }

    assert tomllib.loads(render_block(data)) == data
