"""`claims/<key>.toml` codec: pure logic, no git subprocess."""

import pytest
from store_fixtures import CLAIM_BASE, TIP

from aco import protocol, state_files

_OTHER_TIP = protocol.ObjectId("b" * 40)


def _sample_claim(
    *,
    scope: tuple[str, ...] = ("src/aco/store.py",),
    whole_reason: str | None = None,
) -> protocol.ActiveClaim:
    return protocol.ActiveClaim(
        identity=protocol.IssueIdentity(42),
        claim_id=protocol.ClaimId("a1"),
        agent="Ada",
        role="builder",
        base=CLAIM_BASE,
        branch="claude/issue-42-cut",
        scope=scope,
        opened_commit=TIP,
        whole_reason=whole_reason,
    )


def test_serialize_and_parse_claim_toml_round_trips_the_minimal_claim() -> None:
    claim = _sample_claim()

    parsed = state_files.parse_claim_toml(
        state_files.serialize_claim_toml(claim), key="issue-42", tip=_OTHER_TIP
    )

    assert parsed == claim


def test_serialize_and_parse_claim_toml_round_trips_a_whole_reason() -> None:
    claim = _sample_claim(whole_reason="repo-wide rename")

    parsed = state_files.parse_claim_toml(
        state_files.serialize_claim_toml(claim), key="issue-42", tip=_OTHER_TIP
    )

    assert parsed == claim


def test_serialize_and_parse_claim_toml_round_trips_a_quote_in_a_scope_path() -> None:
    claim = _sample_claim(scope=('weird "quoted" path.py',))

    parsed = state_files.parse_claim_toml(
        state_files.serialize_claim_toml(claim), key="issue-42", tip=_OTHER_TIP
    )

    assert parsed.scope == ('weird "quoted" path.py',)


def test_parse_claim_toml_rejects_an_unknown_key() -> None:
    """Spec: CLAIM-06."""
    content = state_files.serialize_claim_toml(_sample_claim()) + 'comment = "stray"\n'

    with pytest.raises(protocol.MalformedStateTreeError, match="unknown keys"):
        state_files.parse_claim_toml(content, key="issue-42", tip=_OTHER_TIP)


def test_parse_claim_toml_rejects_a_missing_required_key() -> None:
    """Spec: CLAIM-07."""
    with pytest.raises(protocol.MalformedStateTreeError, match="is missing"):
        state_files.parse_claim_toml('claim_id = "a1"\n', key="issue-42", tip=_OTHER_TIP)


def test_parse_claim_toml_rejects_malformed_toml() -> None:
    """Spec: CLAIM-63."""
    with pytest.raises(protocol.MalformedStateTreeError, match="malformed claim file"):
        state_files.parse_claim_toml("not = valid = toml\n", key="issue-42", tip=_OTHER_TIP)


def _minimal_claim_toml_fields(**overrides: str) -> dict[str, str]:
    fields = {
        "claim_id": '"a1"',
        "agent": '"Ada"',
        "role": '"builder"',
        "base": f'"{CLAIM_BASE}"',
        "branch": '"claude/issue-42-cut"',
        "scope": '["README.md"]',
        "opened_commit": f'"{TIP}"',
    }
    fields.update(overrides)
    return fields


def _claim_toml_content(**overrides: str) -> str:
    fields = _minimal_claim_toml_fields(**overrides)
    return "\n".join(f"{key} = {value}" for key, value in fields.items()) + "\n"


def _refusal(field_sentence: str) -> str:
    return f"claim file issue-42.toml at {_OTHER_TIP} {field_sentence}"


@pytest.mark.parametrize("value", ["5", '""'], ids=["not-text", "empty"])
@pytest.mark.parametrize("field", ["agent", "role", "base", "branch", "opened_commit"])
def test_parse_claim_toml_rejects_a_text_field_that_is_empty_or_not_text(
    field: str, value: str
) -> None:
    """Codec logic of the claim file text-field rule."""
    content = _claim_toml_content(**{field: value})

    with pytest.raises(protocol.MalformedStateTreeError) as refusal:
        state_files.parse_claim_toml(content, key="issue-42", tip=_OTHER_TIP)

    assert str(refusal.value) == _refusal(f"field '{field}' must be non-empty text")


@pytest.mark.parametrize(
    ("overrides", "sentence"),
    [
        pytest.param(
            {"scope": "[]"}, "field 'scope' must be a non-empty list of text", id="scope-empty"
        ),
        pytest.param(
            {"scope": "[1]"},
            "field 'scope' must be a non-empty list of text",
            id="scope-holds-a-non-text-entry",
        ),
        pytest.param(
            {"claim_id": '"not valid!"'}, "has an invalid claim id", id="claim-id-invalid"
        ),
    ],
)
def test_parse_claim_toml_rejects_a_malformed_scope_or_claim_id(
    overrides: dict[str, str], sentence: str
) -> None:
    """Spec: CLAIM-60, CLAIM-61."""
    content = _claim_toml_content(**overrides)

    with pytest.raises(protocol.MalformedStateTreeError) as refusal:
        state_files.parse_claim_toml(content, key="issue-42", tip=_OTHER_TIP)

    assert str(refusal.value) == _refusal(sentence)


@pytest.mark.parametrize(
    "commit_id",
    ["not-a-sha", "A" * 40, "a" * 39, "a" * 41],
    ids=["not-hex", "uppercase", "one-short", "one-long"],
)
@pytest.mark.parametrize("field", ["base", "opened_commit"])
def test_parse_claim_toml_rejects_a_commit_id_that_is_not_forty_lowercase_characters(
    field: str, commit_id: str
) -> None:
    """Codec logic of the claim file commit id rule."""
    content = _claim_toml_content(**{field: f'"{commit_id}"'})

    with pytest.raises(protocol.MalformedStateTreeError) as refusal:
        state_files.parse_claim_toml(content, key="issue-42", tip=_OTHER_TIP)

    assert str(refusal.value) == _refusal("has a malformed commit id")


def test_parse_claim_toml_rejects_a_non_text_whole_reason() -> None:
    """Spec: CLAIM-63."""
    content = _claim_toml_content() + "whole_reason = 3\n"

    with pytest.raises(protocol.MalformedStateTreeError, match="must be text"):
        state_files.parse_claim_toml(content, key="issue-42", tip=_OTHER_TIP)
