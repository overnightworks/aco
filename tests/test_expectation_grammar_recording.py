"""An option line names a stored recording and what is rolled back if it is rejected
(BODY-138..BODY-140): the two keys stand only together, `recording` is a content
hash, and both are covered by the card hash."""

import pytest
from cli_fixtures import run_cli
from option_cards import (
    GOLDEN_CARD_HASH,
    RECORDED_CARD_HASH,
    RECORDING_DIGEST,
    ROLLBACK_TEXT,
    RULED_KEYS,
    STALE_CARD_HASH,
    E,
    card,
    card_body,
    card_head,
    check_defects,
    malformed,
    recorded_card,
    recorded_keys,
    ruled_recorded_card,
    shown_hash,
)

DIGEST_FORM = "must be sha256: followed by 64 lowercase hex digits"
SWAPPED_KEYS = f'rollback = "{ROLLBACK_TEXT}"\nrecording = "{RECORDING_DIGEST}"\n'


@pytest.mark.usefixtures("clone")
class TestRecordedCardCheck:
    @pytest.mark.parametrize(
        "line",
        [
            pytest.param(recorded_card(), id="open"),
            pytest.param(recorded_card(keys=SWAPPED_KEYS), id="keys-in-the-other-order"),
            pytest.param(ruled_recorded_card(), id="ruled"),
            pytest.param(
                card(
                    card_head(("question = ", "returned_on = 2026-10-28\nquestion = "))
                    + recorded_keys()
                ),
                id="returned",
            ),
        ],
    )
    def test_a_card_with_both_keys_is_ok(
        self, capsys: pytest.CaptureFixture[str], line: str
    ) -> None:
        """Spec: BODY-138 -- both keys, in any order, on an open, returned or ruled line."""
        result = run_cli(["check", "-"], capsys, stdin=card_body(line))
        assert (result.status, result.stdout, result.stderr) == (0, "body ok\n", "")

    @pytest.mark.parametrize(
        ("keys", "defects"),
        [
            pytest.param(
                f'recording = "{RECORDING_DIGEST}"\n',
                [malformed(f"{E}.rollback", f"{E}.rollback is required beside recording")],
                id="recording-without-rollback",
            ),
            pytest.param(
                f'rollback = "{ROLLBACK_TEXT}"\n',
                [malformed(f"{E}.recording", f"{E}.recording is required beside rollback")],
                id="rollback-without-recording",
            ),
        ],
    )
    @pytest.mark.parametrize("decided", ["", RULED_KEYS], ids=["open", "ruled"])
    def test_one_key_without_the_other_is_refused_once(
        self, capsys: pytest.CaptureFixture[str], keys: str, defects: list[str], decided: str
    ) -> None:
        """Spec: BODY-139 -- the pair is a shape rule of every option line, ruled ones too."""
        line = card(card_head(("question = ", decided + "question = ")) + keys)
        assert check_defects(capsys, card_body(line)) == (2, defects)

    @pytest.mark.parametrize(
        "digest",
        [
            pytest.param("sha256:abc", id="too-short"),
            pytest.param(RECORDING_DIGEST.upper(), id="uppercase"),
            pytest.param(RECORDING_DIGEST.removeprefix("sha256:"), id="without-prefix"),
            pytest.param("md5:" + "0" * 64, id="another-algorithm"),
        ],
    )
    def test_a_recording_that_is_no_content_hash_is_refused(
        self, capsys: pytest.CaptureFixture[str], digest: str
    ) -> None:
        """Spec: BODY-140 -- `sha256:` and 64 lowercase hex digits."""
        line = recorded_card(keys=recorded_keys(digest))
        assert check_defects(capsys, card_body(line)) == (
            2,
            [malformed(f"{E}.recording", f"{E}.recording {DIGEST_FORM}")],
        )

    @pytest.mark.parametrize("key", ["recording", "rollback"])
    def test_a_yes_no_line_refuses_each_key_as_an_option_line_key(
        self, capsys: pytest.CaptureFixture[str], key: str
    ) -> None:
        """Spec: BODY-83 -- one sentence per key."""
        line = f'[[expectation]]\ntext = "T"\nruling = "no"\nruled_on = 2026-10-01\n{key} = "x"\n'
        assert check_defects(capsys, card_body(line)) == (
            2,
            [malformed(f"{E}.{key}", f"{E}.{key} belongs to an option line; this line has none")],
        )

    def test_an_edited_recording_of_a_ruled_card_is_a_changed_ruling(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Spec: BODY-87 -- the stored hash covers the recording."""
        line = ruled_recorded_card().replace(RECORDING_DIGEST, STALE_CARD_HASH)
        assert check_defects(capsys, card_body(line)) == (
            2,
            [
                malformed(
                    f"{E}.card_hash",
                    f"{E} was edited after its ruling; a changed ruling is a new line",
                )
            ],
        )


class TestRecordedCardHash:
    def test_the_hash_of_a_recorded_card_is_the_golden_one_whatever_the_key_order(self) -> None:
        """Spec: BODY-89 -- both keys are in the hash, which reads parsed values."""
        in_order = shown_hash(card_body(recorded_card()), 1)
        swapped = shown_hash(card_body(recorded_card(keys=SWAPPED_KEYS)), 1)
        assert (in_order, swapped) == (RECORDED_CARD_HASH, RECORDED_CARD_HASH)

    def test_a_card_without_the_keys_keeps_its_hash(self) -> None:
        """Spec: BODY-89 -- a covered key absent from a line leaves its hash as it was."""
        assert shown_hash(card_body(card()), 1) == GOLDEN_CARD_HASH
