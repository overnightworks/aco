"""`aco start --pr` judges the pull request's file listing only when the pull request read
before it and the one read after it name the same head and changed-file count."""

import pytest
from adoption_world import AdoptionWorld, adopt
from cli_fixtures import ADOPTED_PULL_REQUEST

pytestmark = pytest.mark.integration


def test_adopt_refuses_a_listing_whose_head_moved_while_the_files_were_listed(
    world: AdoptionWorld, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: ADOPT-07, LAND-75, LAND-76"""
    world.move_the_head_while_listing()
    before = world.effects()

    result = adopt(capsys)

    refusal = f"pull request #{ADOPTED_PULL_REQUEST} changed while aco listed its files; "
    assert (result.status, result.stdout, result.stderr, world.effects()) == (
        2,
        "",
        f"ERROR: {refusal}run the command again\n",
        before,
    )
