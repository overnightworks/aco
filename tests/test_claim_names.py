"""Claim names and ages as a command prints them."""

from datetime import timedelta

from aco import claim_names


def test_claim_age_old_compares_real_age_against_the_threshold() -> None:
    just_over_an_hour = timedelta(seconds=3601)
    exactly_one_hour = timedelta(hours=1)
    sixty_one_minutes = timedelta(seconds=3660)

    assert claim_names.format_claim_age(just_over_an_hour) == "1h 0m"
    assert claim_names.claim_is_old(just_over_an_hour) is True
    assert claim_names.format_claim_age(sixty_one_minutes) == "1h 1m"
    assert claim_names.claim_is_old(sixty_one_minutes) is True
    assert claim_names.claim_is_old(exactly_one_hour) is False
