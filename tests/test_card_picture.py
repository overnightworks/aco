"""Behavioral tests for the card picture rules `card_picture.py` owns."""

import pytest
from board_fixtures import block_body, ruled_expectation

from aco import card_picture
from aco.body import BodyReadState, ContractDefect, parse_body, render_block

pytestmark = pytest.mark.imports_adapter


@pytest.mark.parametrize(
    ("picture", "match"),
    [
        pytest.param("<div>not an svg</div>", "must be inline SVG rooted at <svg>", id="no-root"),
        pytest.param(
            "<svg><script>alert(1)</script></svg>", "must not contain <script>", id="script"
        ),
        pytest.param(
            "<svg><SCRIPT>alert(1)</SCRIPT></svg>",
            "must not contain <script>",
            id="script-uppercase",
        ),
        pytest.param(
            '<svg><foreignObject><body xmlns="http://www.w3.org/1999/xhtml">x</body>'
            "</foreignObject></svg>",
            "must not contain <foreignObject>",
            id="foreignobject",
        ),
        pytest.param(
            '<svg><circle onclick="alert(1)"/></svg>',
            "must not contain an event-handler attribute",
            id="event-handler",
        ),
        pytest.param(
            "<svg/onload=alert(1)>",
            "must not contain an event-handler attribute",
            id="event-handler-after-slash",
        ),
        pytest.param(
            '<svg><a href="javascript:alert(1)"></a></svg>',
            "must not contain a javascript: reference",
            id="javascript-scheme",
        ),
        pytest.param(
            '<svg><image href="data:image/png;base64,AAAA"/></svg>',
            "must not contain a data: reference",
            id="data-scheme",
        ),
        pytest.param(
            '<svg><a href="http://evil.example"/></svg>',
            "must not reference an href outside the document",
            id="external-href",
        ),
        pytest.param(
            "<svg><a href=http://evil.example></a></svg>",
            "must not reference an href outside the document",
            id="external-href-unquoted",
        ),
        pytest.param(
            '<svg><use xlink:href="http://evil.example/sprite.svg#x"/></svg>',
            "must not reference an href outside the document",
            id="external-xlink-href",
        ),
        pytest.param(
            "<svg><a/href=http://evil.example></a></svg>",
            "must not reference an href outside the document",
            id="external-href-after-slash",
        ),
        pytest.param(
            '<svg><animate attributeName="href" to="http://evil.example"/></svg>',
            "must not animate href to an external target",
            id="smil-animated-href",
        ),
        pytest.param(
            "<svg><animate attributeName=href to=http://evil.example/></svg>",
            "must not animate href to an external target",
            id="smil-animated-href-unquoted",
        ),
        pytest.param(
            '<svg><animate attributeName="xlink:href" to="http://evil.example"/></svg>',
            "must not animate href to an external target",
            id="smil-animated-xlink-href",
        ),
        pytest.param(
            '<svg><animate attributeName="href" values="#a;http://evil.example"/></svg>',
            "must not animate href to an external target",
            id="smil-animated-href-values-later-segment-external",
        ),
        pytest.param(
            "<svg><style>rect{fill:url(http://evil.example/x.png)}</style></svg>",
            "must not contain a url() reference",
            id="style-element-url",
        ),
        pytest.param(
            '<svg><rect style="fill:url(http://evil.example/x.png)"/></svg>',
            "must not contain a url() reference",
            id="style-attribute-url",
        ),
        pytest.param(
            '<svg><iframe src="http://evil.example"></iframe></svg>',
            "must not contain <iframe>",
            id="iframe",
        ),
        pytest.param(
            '<svg><embed src="http://evil.example"/></svg>',
            "must not contain <embed>",
            id="embed",
        ),
        pytest.param(
            '<svg><object data="http://evil.example"></object></svg>',
            "must not contain <object>",
            id="object",
        ),
        pytest.param(
            '<svg><a srcdoc="x"/></svg>',
            "must not contain srcdoc",
            id="srcdoc",
        ),
        pytest.param(
            f"<svg>{'x' * card_picture.EXPECTATION_PICTURE_MAXIMUM_BYTES}</svg>",
            f"must be at most {card_picture.EXPECTATION_PICTURE_MAXIMUM_BYTES} bytes",
            id="oversized",
        ),
    ],
)
def test_expectation_picture_is_refused_by_the_parser(picture: str, match: str) -> None:
    """Spec: BODY-37, BODY-38, BODY-39, BODY-40, BODY-41 -- a body carrying the bad
    picture reads MALFORMED at
    `expectation[0].picture`; `card_picture.picture_defect`
    is the one owner of the rule."""
    malformed_body = block_body(
        render_block(
            {
                "version": 1,
                "now": "N",
                "next": "X",
                "done_when": "D",
                "expectation": [ruled_expectation("E", picture=picture)],
            }
        ).rstrip("\n")
    )
    parsed = parse_body(malformed_body)
    assert parsed.read_state is BodyReadState.MALFORMED
    assert parsed.contract.defects == (
        ContractDefect("expectation[0].picture", f"expectation[0].picture {match}"),
    )


def test_expectation_picture_allows_an_internal_anchor_href_with_surrounding_spaces() -> None:
    """`href = "#x"` (space around `=`) targets the same document -- the
    external-href regex's final, unquoted-value alternative is a zero-width
    lookahead, so a greedy `\\s*` must not be free to backtrack onto that
    whitespace and misread it as an external value's first character."""
    picture = '<svg><a href = "#x"><circle cx="5" cy="5" r="4"/></a></svg>'
    assert card_picture.picture_defect(picture) is None


def test_expectation_picture_allows_an_unrelated_animation_to_an_external_url() -> None:
    """`attributeName` and `to` are bound to the same SMIL element:
    an `<animate>` that retargets `href` to an
    internal anchor and a *different* `<animate>` that points an unrelated
    attribute (`x`) at an external URL are two separate, independently
    harmless elements, not the href-hijack the rule refuses."""
    picture = (
        '<svg><animate attributeName="href" to="#ok"/>'
        '<animate attributeName="x" to="http://evil.example"/></svg>'
    )
    assert card_picture.picture_defect(picture) is None


def test_expectation_picture_allows_an_animated_href_with_every_values_segment_internal() -> None:
    """`values` lists every keyframe `;`-separated:
    two internal anchors are as harmless as one, so a picture must not be
    refused just because `values` contains a semicolon."""
    picture = '<svg><animate attributeName="href" values="#a;#b"/></svg>'
    assert card_picture.picture_defect(picture) is None


@pytest.mark.parametrize(
    ("picture", "named"),
    [
        pytest.param(
            '<svg><circle onclick="x"/><script>x</script></svg>', "<script>", id="script-first"
        ),
        pytest.param(
            '<svg><iframe src="http://evil.example"></iframe><circle onclick="x"/></svg>',
            "an event-handler attribute",
            id="event-handler-before-iframe",
        ),
        pytest.param(
            '<svg><object data="x"></object><embed src="x"/></svg>',
            "<embed>",
            id="embed-before-object",
        ),
    ],
)
def test_a_picture_matching_two_refused_contents_names_the_earlier_one(
    picture: str, named: str
) -> None:
    """Spec: BODY-42"""
    assert card_picture.picture_defect(picture) == f"must not contain {named}"
