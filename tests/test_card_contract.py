"""The card contract's schema, defects and hash (`docs/specs/card-contract.spec.md`)."""

import re
import subprocess
import sys
import tomllib
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any, cast

import pytest
from option_cards import (
    ATTACHED_CARD_HASH,
    GOLDEN_CARD_HASH,
    RECORDED_CARD_HASH,
    RECORDING_DIGEST,
    arguments_json,
    ask_card,
    asked_form,
    attached_card,
    card_body,
    open_options,
    option_changed,
    pictureless_card,
    recorded_card,
    shown_hash,
)

import aco
from aco import card_contract, expectation_grammar
from aco.card_contract import AskArguments, CardContractError
from aco.expectations import ExpectationCardDefectError, ask_line

ASKED_DAY = date(2026, 12, 1)
BODY_PREFIX = "body malformed: "


def body_defects_of(card: dict[str, object]) -> tuple[str, ...]:
    """The defects of `card` asked into an item body without lines, named `card`."""
    body = card_body("")
    with pytest.raises(ExpectationCardDefectError) as refusal:
        ask_line(body, card, ASKED_DAY, "head")
    parts = str(refusal.value).removeprefix(BODY_PREFIX).split(f"; {BODY_PREFIX}")
    return tuple(part.partition(": ")[2].replace("expectation[0]", "card") for part in parts)


def hash_in_body(card: dict[str, object], asked_by: str | None) -> str:
    """The `card_hash` an item body shows for `card` asked into it."""
    return shown_hash(ask_line(card_body(""), card, ASKED_DAY, asked_by), 1)


def test_the_contract_offers_the_names_its_spec_lists() -> None:
    """Spec: CARD-01, CARD-24"""
    offered = {
        name: hasattr(card_contract, name)
        for name in (
            "card_schema",
            "ask_arguments_schema",
            "card_defects",
            "card_hash",
            "AskArguments",
            "AskAnswer",
            "CardContractError",
            "card_nul_defects",
            "repository_defects",
            "item_defects",
            "MINIMUM_ITEM",
            "MAXIMUM_ITEM",
            "OWNER_MAXIMUM_LENGTH",
            "NAME_MAXIMUM_LENGTH",
        )
    }

    assert set(offered.values()) == {True}


def test_the_schema_holds_the_card_keys_and_requires_what_an_open_line_requires() -> None:
    """Spec: CARD-02"""
    grammar = expectation_grammar

    schema = cast(dict[str, Any], card_contract.card_schema())

    properties = schema["properties"]
    options = properties["options"]
    assert list(properties) == list(grammar.CARD_KEYS)
    assert schema["required"] == [
        key for key in grammar.CARD_KEYS if key not in grammar.OPTION_LINE_OPTIONAL_KEYS
    ]
    assert (options["minItems"], options["maxItems"]) == (
        grammar.OPTION_COUNT_MINIMUM,
        len(grammar.OPTION_LETTERS),
    )
    assert options["items"]["required"] == list(grammar.OPTION_REQUIRED_KEYS)
    assert list(options["items"]["properties"]) == list(grammar.OPTION_KEYS)
    assert (schema["additionalProperties"], options["items"]["additionalProperties"]) == (
        False,
        False,
    )


def test_the_schema_states_attachments_as_an_optional_array_of_at_least_one_string() -> None:
    """Spec: CARD-26"""
    schema = cast(dict[str, Any], card_contract.card_schema())

    assert schema["properties"]["attachments"] == {
        "type": "array",
        "minItems": 1,
        "items": {"type": "string"},
    }
    assert "attachments" not in schema["required"]


def valid_arguments() -> AskArguments:
    return AskArguments(
        repository="owner/a",
        item=7,
        asked_by="head",
        asked_on=date(2026, 12, 1),
        card=MappingProxyType(ask_card()),
    )


def test_the_ask_arguments_schema_requires_the_keys_the_arguments_read_and_no_others() -> None:
    """Spec: CARD-18"""
    arguments = arguments_json()

    schema = cast(dict[str, Any], card_contract.ask_arguments_schema())

    assert (schema["type"], schema["additionalProperties"]) == ("object", False)
    assert set(schema["required"]) == set(arguments)
    assert set(schema["properties"]) == set(arguments)
    assert AskArguments.from_json(arguments) == valid_arguments()
    with pytest.raises(CardContractError, match="unknown key extra"):
        AskArguments.from_json({**arguments, "extra": 1})


def test_the_card_of_the_ask_arguments_schema_is_the_card_schema() -> None:
    """Spec: CARD-19"""
    schema = cast(dict[str, Any], card_contract.ask_arguments_schema())

    assert schema["properties"]["card"] == card_contract.card_schema()


def scalar_schema(key: str) -> dict[str, Any]:
    return cast(dict[str, Any], card_contract.ask_arguments_schema())["properties"][key]


def schema_fits(schema: dict[str, Any], value: object) -> bool:
    """Whether `value` fits the scalar `schema` as a JSON Schema validator reads it."""
    if schema["type"] == "integer":
        whole = type(value) is int or (type(value) is float and value.is_integer())
        return whole and schema.get("minimum", float("-inf")) <= cast(float, value) <= schema.get(
            "maximum", float("inf")
        )
    if type(value) is not str:
        return False
    return (
        schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", len(value))
        # JSON Schema searches the pattern unanchored, and `$` there ends only the text.
        and re.search(schema.get("pattern", "").replace("$", r"\Z"), value) is not None
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        pytest.param("repository", 7, id="repository-a-number"),
        pytest.param("item", "7", id="item-a-string"),
        pytest.param("item", True, id="item-a-boolean"),
        pytest.param("item", 0, id="item-zero"),
        pytest.param("item", -1, id="item-negative"),
        pytest.param("item", card_contract.MAXIMUM_ITEM + 1, id="item-above-bound"),
        pytest.param("asked_by", "", id="asked-by-empty"),
        pytest.param("asked_by", "x" * 513, id="asked-by-too-long"),
        pytest.param("asked_by", " head", id="asked-by-padded-in-front"),
        pytest.param("asked_by", "head ", id="asked-by-padded-behind"),
        pytest.param("asked_by", "he\nad", id="asked-by-with-a-newline"),
        pytest.param("asked_by", "he\tad", id="asked-by-with-a-tab"),
        pytest.param("asked_on", "2026-12-1", id="day-without-padding"),
        pytest.param("asked_on", "x2026-12-01y", id="day-inside-other-text"),
        pytest.param("asked_on", "x2026-12-01", id="day-with-a-prefix"),
        pytest.param("asked_on", 20261201, id="day-a-number"),
        pytest.param(
            "asked_on",
            "\u0662\u0660\u0662\u0666-\u0661\u0662-\u0660\u0665",
            id="day-in-arabic-indic-digits",
        ),
    ],
)
def test_the_ask_arguments_schema_refuses_the_scalars_the_arguments_refuse(
    key: str, value: object
) -> None:
    """Spec: CARD-20"""
    wrong = {**arguments_json(), key: value}

    with pytest.raises(CardContractError):
        AskArguments.from_json(wrong)
    assert schema_fits(scalar_schema(key), value) is False


def test_the_ask_arguments_schema_fits_the_scalars_the_arguments_accept() -> None:
    """Spec: CARD-20"""
    arguments = arguments_json()

    assert {
        key: schema_fits(scalar_schema(key), arguments[key])
        for key in ("repository", "item", "asked_by", "asked_on")
    } == dict.fromkeys(("repository", "item", "asked_by", "asked_on"), True)


@pytest.mark.parametrize(
    "item",
    [card_contract.MINIMUM_ITEM, card_contract.MAXIMUM_ITEM],
    ids=["lowest-issue-number", "highest-issue-number"],
)
def test_the_issue_number_bounds_are_accepted_and_fit_the_ask_arguments_schema(item: int) -> None:
    """Spec: CARD-20"""
    arguments = {**arguments_json(), "item": item}

    assert AskArguments.from_json(arguments).item == item
    assert schema_fits(scalar_schema("item"), item) is True


@pytest.mark.parametrize(
    ("key", "value"),
    [
        pytest.param("asked_on", "2026-13-45", id="day-that-does-not-exist"),
        pytest.param("asked_by", "he\x0bad", id="line-with-a-vertical-tab"),
        pytest.param("item", 1.0, id="item-written-as-a-float"),
    ],
)
def test_the_arguments_refuse_what_the_ask_arguments_schema_cannot_state(
    key: str, value: object
) -> None:
    """Spec: CARD-21"""
    arguments = {**arguments_json(), key: value}

    assert schema_fits(scalar_schema(key), value) is True
    with pytest.raises(CardContractError):
        AskArguments.from_json(arguments)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        pytest.param("asked_on", "2026-12-01\n", id="day-with-a-trailing-line-break"),
        pytest.param("asked_by", "head\n", id="asked-by-with-a-trailing-line-break"),
    ],
)
def test_the_arguments_refuse_the_trailing_line_break_that_pythons_dollar_lets_through(
    key: str, value: str
) -> None:
    """Spec: CARD-21"""
    arguments = {**arguments_json(), key: value}

    assert re.search(scalar_schema(key)["pattern"], value) is not None
    with pytest.raises(CardContractError):
        AskArguments.from_json(arguments)


def test_the_schema_is_built_anew_on_every_call() -> None:
    first = card_contract.card_schema()

    first["required"] = []

    assert card_contract.card_schema()["required"] != []


@pytest.mark.parametrize(
    "card",
    [
        pytest.param(ask_card(text=["a", "b"]), id="text-a-list"),
        pytest.param(ask_card(problem="Behebt #123 endlich."), id="issue-number-in-the-problem"),
        pytest.param(ask_card(reason="Siehe src/aco/body.py dafür."), id="path-in-the-reason"),
        pytest.param(ask_card(area="`Song`"), id="backtick-in-the-area"),
        pytest.param(
            {key: value for key, value in ask_card().items() if key != "question"},
            id="question-missing",
        ),
        pytest.param(ask_card(decision_kind="nonsense"), id="decision-kind-outside-its-values"),
        pytest.param(ask_card(recommended="Z"), id="recommendation-outside-the-letters"),
        pytest.param(option_changed(0, undo="nonsense"), id="undo-outside-its-values"),
        pytest.param(option_changed(0, name="Offen"), id="option-name-of-one-word"),
        pytest.param(option_changed(1, extra="x"), id="unknown-key-in-an-option"),
        pytest.param(ask_card(options=open_options()[:1]), id="one-option"),
        pytest.param(ask_card(options="A"), id="options-a-string"),
        pytest.param(ask_card(options=[*open_options()[:1], "A"]), id="option-a-string"),
        pytest.param(ask_card(recording=RECORDING_DIGEST), id="recording-without-rollback"),
        pytest.param(ask_card(attachments=["abc"]), id="attachment-that-is-no-content-hash"),
        pytest.param(
            ask_card(picture="<svg>" + "<!--" + "x" * 17000 + "--></svg>"), id="picture-over-budget"
        ),
    ],
)
def test_a_card_has_the_defects_of_the_same_line_in_an_item_body(card: dict[str, object]) -> None:
    """Spec: CARD-03"""
    defects = card_contract.card_defects(card)

    assert defects == body_defects_of(card)
    assert defects != ()


def test_a_defect_names_the_option_by_its_place_in_options() -> None:
    """Spec: CARD-04"""
    card = option_changed(1, name="Offen")

    assert card_contract.card_defects(card) == ("card.option[1].name must be 2 to 5 words",)


@pytest.mark.parametrize(
    "card", [None, "text", ["text"], 7], ids=["null", "text", "list", "number"]
)
def test_a_card_that_is_no_object_has_the_one_defect(card: object) -> None:
    """Spec: CARD-05"""
    assert card_contract.card_defects(card) == ("card must be an object",)


@pytest.mark.parametrize(
    ("card", "path", "form_defects"),
    [
        pytest.param(ask_card(text="Fra\x00ge"), "card.text", (), id="card-text"),
        pytest.param(
            option_changed(1, name="Of\x00fen so"), "card.option[1].name", (), id="option-name"
        ),
        pytest.param(
            ask_card(attachments=[RECORDING_DIGEST + "\x00", RECORDING_DIGEST[:-1] + "\x00"]),
            "card.attachments",
            ("card.attachments entries must be sha256: followed by 64 lowercase hex digits",),
            id="attachment-entries",
        ),
    ],
)
def test_a_card_string_with_a_nul_character_has_the_defect_naming_its_field(
    card: dict[str, object], path: str, form_defects: tuple[str, ...]
) -> None:
    """Spec: CARD-23"""
    sentence = f"{path} must not contain a NUL character"

    assert card_contract.card_defects(card) == (*form_defects, sentence)
    assert card_contract.card_nul_defects(card) == (sentence,)


@pytest.mark.parametrize(
    ("card", "path"),
    [
        pytest.param(ask_card(decision_kind="product\x00"), "card.decision_kind", id="kind"),
        pytest.param(ask_card(recommended="A\x00"), "card.recommended", id="recommended"),
        pytest.param(option_changed(0, undo="final\x00"), "card.option[0].undo", id="undo"),
    ],
)
def test_a_nul_character_in_a_field_of_fixed_words_has_only_the_grammars_defect(
    card: dict[str, object], path: str
) -> None:
    """Spec: CARD-23"""
    [defect] = card_contract.card_defects(card)

    assert defect.startswith(f"{path} must be ")


def test_a_card_key_outside_the_card_keys_is_named_sorted_before_the_grammars_defects() -> None:
    """Spec: CARD-06. Example: E-CARD-02."""
    card = ask_card(ruling="A", asked_on="2026-12-01", card_hash=GOLDEN_CARD_HASH, text=7)

    assert card_contract.card_defects(card) == (
        "unknown key card.asked_on",
        "unknown key card.card_hash",
        "unknown key card.ruling",
        "card.text must be a non-empty string",
    )


@pytest.mark.parametrize(
    "card",
    [
        pytest.param(ask_card(), id="the-open-card"),
        pytest.param(asked_form(recorded_card()), id="a-recorded-card"),
        pytest.param(asked_form(attached_card()), id="an-attached-card"),
        pytest.param(asked_form(pictureless_card()), id="a-card-without-pictures"),
    ],
)
def test_a_cards_hash_is_the_hash_its_line_shows_in_a_body_asked_by_any_role(
    card: dict[str, object],
) -> None:
    """Spec: CARD-07"""
    assert card_contract.card_hash(card) == hash_in_body(card, None)
    assert card_contract.card_hash(card) == hash_in_body(card, "head")


@pytest.mark.parametrize(
    ("card", "published"),
    [
        pytest.param(ask_card(), GOLDEN_CARD_HASH, id="the-open-card"),
        pytest.param(asked_form(recorded_card()), RECORDED_CARD_HASH, id="a-recorded-card"),
        pytest.param(asked_form(attached_card()), ATTACHED_CARD_HASH, id="an-attached-card"),
    ],
)
def test_a_cards_hash_is_the_published_hash_of_its_example(
    card: dict[str, object], published: str
) -> None:
    """Spec: CARD-07. Example: E-CARD-01."""
    assert card_contract.card_defects(card) == ()
    assert card_contract.card_hash(card) == published


def test_a_hash_asked_of_a_card_with_defects_raises_them_all() -> None:
    """Spec: CARD-08. Example: E-CARD-03."""
    card = {**option_changed(0, name="Offen"), "text": ["a", "b"]}

    with pytest.raises(CardContractError) as refusal:
        card_contract.card_hash(card)

    defects = ("card.text must be a non-empty string", "card.option[0].name must be 2 to 5 words")
    assert refusal.value.defects == defects
    assert str(refusal.value) == "; ".join(defects)


def test_the_package_declares_no_runtime_dependency() -> None:
    """Spec: CARD-17"""
    pyproject = Path(aco.__file__).parents[2] / "pyproject.toml"

    project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]

    assert project.get("dependencies", []) == []


def test_importing_the_contract_adds_only_the_standard_library_and_the_card_grammar(
    tmp_path: Path,
) -> None:
    """Spec: CARD-16"""
    allowed = {
        "aco",
        "aco.agent_identity",
        "aco.card_contract",
        "aco.expectation_grammar",
        "aco.card_picture",
        "aco.card_rules",
        "aco.protocol",
        "aco.toml_text",
    }
    program = (
        "import sys\n"
        "before = set(sys.modules)\n"
        "import aco.card_contract\n"
        "print(*sorted(set(sys.modules) - before), sep='\\n')\n"
    )
    environment = {"PYTHONPATH": str(Path(aco.__file__).parents[1])}

    run = subprocess.run(
        [sys.executable, "-P", "-c", program],
        capture_output=True,
        check=True,
        cwd=tmp_path,
        env=environment,
        text=True,
    )

    added = run.stdout.split()
    outside = [
        name
        for name in added
        if name.partition(".")[0] not in sys.stdlib_module_names and name not in allowed
    ]
    assert "aco.card_contract" in added
    assert outside == []
