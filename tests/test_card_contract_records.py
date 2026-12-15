"""The `ask` arguments and answer records read from JSON (`docs/specs/card-contract.spec.md`)."""

from collections.abc import Callable, MutableMapping
from dataclasses import FrozenInstanceError
from datetime import date
from typing import cast

import pytest
from option_cards import GOLDEN_CARD_HASH, arguments_json, ask_card, option_changed

from aco.card_contract import AskAnswer, AskArguments, CardContractError

ASKED_BY_SENTENCE = "asked_by must be one unpadded non-empty line of at most 512 characters"
ASKED_ON_SENTENCE = "asked_on must be a date written YYYY-MM-DD"
REPOSITORY_SENTENCE = (
    "repository must be owner/name within GitHub's limits (owner 39, name 100 characters)"
)


def without(record: dict[str, object], key: str) -> dict[str, object]:
    return {name: value for name, value in record.items() if name != key}


def refused(read: Callable[[object], object], value: object) -> tuple[str, ...]:
    """The defects `read` refuses `value` with."""
    with pytest.raises(CardContractError) as refusal:
        read(value)
    return refusal.value.defects


def arguments_fields(arguments: AskArguments) -> tuple[object, ...]:
    return (
        arguments.repository,
        arguments.item,
        arguments.asked_by,
        arguments.asked_on,
        dict(arguments.card),
    )


def test_valid_arguments_read_into_their_fields() -> None:
    """Spec: CARD-09"""
    arguments = AskArguments.from_json(arguments_json())

    assert arguments_fields(arguments) == ("owner/a", 7, "head", date(2026, 12, 1), ask_card())


@pytest.mark.parametrize(
    ("value", "defects"),
    [
        pytest.param(
            arguments_json(omega=1, alpha=2),
            ("unknown key alpha", "unknown key omega"),
            id="unknown-keys-sorted",
        ),
        *(
            pytest.param(
                without(arguments_json(), key), (f"{key} is required",), id=f"{key}-missing"
            )
            for key in ("repository", "item", "asked_by", "asked_on", "card")
        ),
        pytest.param([arguments_json()], ("ask arguments must be an object",), id="a-list"),
        pytest.param(None, ("ask arguments must be an object",), id="null"),
    ],
)
def test_arguments_are_exactly_the_five_keys(value: object, defects: tuple[str, ...]) -> None:
    """Spec: CARD-09"""
    assert refused(AskArguments.from_json, value) == defects


@pytest.mark.parametrize(
    ("changes", "sentence"),
    [
        pytest.param({"repository": 7}, "repository must be a string", id="repository-a-number"),
        pytest.param({"item": True}, "item must be a positive integer", id="item-a-boolean"),
        pytest.param({"item": "7"}, "item must be a positive integer", id="item-a-string"),
        pytest.param({"item": 7.0}, "item must be a positive integer", id="item-a-float"),
        pytest.param({"item": 0}, "item must be a positive integer", id="item-zero"),
        pytest.param({"item": -1}, "item must be a positive integer", id="item-negative"),
        pytest.param({"item": 2**31}, "item must be at most 2147483647", id="item-above-bound"),
        pytest.param({"repository": "owner"}, REPOSITORY_SENTENCE, id="repository-no-slash"),
        pytest.param({"repository": "/repo"}, REPOSITORY_SENTENCE, id="repository-no-owner"),
        pytest.param({"repository": "owner/"}, REPOSITORY_SENTENCE, id="repository-no-name"),
        pytest.param({"repository": "a/b/c"}, REPOSITORY_SENTENCE, id="repository-two-slashes"),
        pytest.param(
            {"repository": f"{'o' * 40}/repo"}, REPOSITORY_SENTENCE, id="owner-of-40-characters"
        ),
        pytest.param(
            {"repository": f"owner/{'n' * 101}"}, REPOSITORY_SENTENCE, id="name-of-101-characters"
        ),
        pytest.param(
            {"repository": "owner/re\x00po"},
            "repository must not contain a NUL character",
            id="repository-with-nul",
        ),
        pytest.param({"asked_by": "he\x00ad"}, ASKED_BY_SENTENCE, id="role-with-nul"),
        pytest.param({"asked_on": "2026-12-1"}, ASKED_ON_SENTENCE, id="day-without-padding"),
        pytest.param({"asked_on": "20261201"}, ASKED_ON_SENTENCE, id="day-without-dashes"),
        pytest.param({"asked_on": "2026-W48-2"}, ASKED_ON_SENTENCE, id="day-as-a-week"),
        pytest.param({"asked_on": "2026-12-01T10:00:00"}, ASKED_ON_SENTENCE, id="a-datetime"),
        pytest.param({"asked_on": "2026-12-01\n"}, ASKED_ON_SENTENCE, id="day-with-a-newline"),
        pytest.param(
            {"asked_on": "\uff12\uff10\uff12\uff16-\uff11\uff12-\uff10\uff11"},
            ASKED_ON_SENTENCE,
            id="non-ascii-digits",
        ),
        pytest.param({"asked_on": "2026-13-01"}, ASKED_ON_SENTENCE, id="month-thirteen"),
        pytest.param({"asked_on": 20261201}, ASKED_ON_SENTENCE, id="day-a-number"),
        pytest.param({"asked_by": " head"}, ASKED_BY_SENTENCE, id="role-padded"),
        pytest.param({"asked_by": "a\nb"}, ASKED_BY_SENTENCE, id="role-of-two-lines"),
        pytest.param({"asked_by": ""}, ASKED_BY_SENTENCE, id="role-empty"),
        pytest.param({"asked_by": "h" * 513}, ASKED_BY_SENTENCE, id="role-over-512-characters"),
        pytest.param({"asked_by": 7}, ASKED_BY_SENTENCE, id="role-a-number"),
    ],
)
def test_a_wrong_value_is_refused_with_its_sentence(
    changes: dict[str, object], sentence: str
) -> None:
    """Spec: CARD-10, CARD-11, CARD-22, CARD-23, CARD-25"""
    assert refused(AskArguments.from_json, arguments_json(**changes)) == (sentence,)


@pytest.mark.parametrize(
    ("repository", "item"),
    [
        pytest.param(f"{'o' * 39}/{'n' * 100}", 1, id="longest-repository"),
        pytest.param("o/n", 2**31 - 1, id="highest-item"),
    ],
)
def test_arguments_at_the_limits_of_a_host_are_read(repository: str, item: int) -> None:
    """Spec: CARD-22, CARD-25"""
    arguments = AskArguments.from_json(arguments_json(repository=repository, item=item))

    assert (arguments.repository, arguments.item) == (repository, item)


def test_every_defect_is_named_at_once_unknown_keys_first_then_each_key_in_order() -> None:
    """Spec: CARD-12"""
    value = {"omega": 1, "repository": 7, "item": "x", "asked_by": "", "asked_on": "x", "card": 7}

    assert refused(AskArguments.from_json, value) == (
        "unknown key omega",
        "repository must be a string",
        "item must be a positive integer",
        ASKED_BY_SENTENCE,
        ASKED_ON_SENTENCE,
        "card must be an object",
    )


def test_a_card_with_a_state_key_or_a_bad_option_is_refused_with_the_card_contracts_sentences() -> (
    None
):
    """Spec: CARD-12. Example: E-CARD-02."""
    card = {**option_changed(0, extra="x"), "ruling": "A"}
    value = arguments_json(item=True, asked_by=" head", card=card)

    assert str(CardContractError(refused(AskArguments.from_json, value))) == (
        "item must be a positive integer; "
        f"{ASKED_BY_SENTENCE}; "
        "unknown key card.ruling; "
        "unknown key card.option[0].extra"
    )


def test_the_card_read_is_read_only_at_its_top_level() -> None:
    """Spec: CARD-13"""
    card = cast(MutableMapping[str, object], AskArguments.from_json(arguments_json()).card)

    with pytest.raises(TypeError):
        card["text"] = "changed"

    assert dict(card) == ask_card()


def test_the_card_read_shares_nothing_with_the_value_it_was_read_from() -> None:
    """Spec: CARD-13"""
    value = arguments_json()
    arguments = AskArguments.from_json(value)

    cast(list[dict[str, object]], cast(dict[str, object], value["card"])["options"])[0].clear()

    assert dict(arguments.card) == ask_card()


@pytest.mark.parametrize(
    ("record", "field"),
    [
        pytest.param(lambda: AskArguments.from_json(arguments_json()), "item", id="arguments"),
        pytest.param(
            lambda: AskAnswer(card_hash=GOLDEN_CARD_HASH, written=True), "written", id="answer"
        ),
    ],
)
def test_a_record_refuses_assigning_a_field(record: Callable[[], object], field: str) -> None:
    """Spec: CARD-13"""
    read = record()

    with pytest.raises(FrozenInstanceError):
        setattr(read, field, None)


def test_an_answer_is_written_as_its_hash_and_flag() -> None:
    """Spec: CARD-14"""
    answer = AskAnswer(card_hash=GOLDEN_CARD_HASH, written=True)

    assert answer.to_json() == {"card_hash": GOLDEN_CARD_HASH, "written": True}
