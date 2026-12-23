"""The GitHub adapter types a forge `gh` could not reach as transient."""

import pytest
from fake_gh import FakeGh, Resource

from aco import forge, github

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "gh_output",
    [
        pytest.param(
            "error connecting to api.github.com\ncheck your internet connection",
            id="dns-failure",
        ),
        pytest.param(
            'Get "https://api.github.com/repos/o/r": dial tcp 140.82.121.6:443: '
            "connect: connection refused",
            id="connect-failure",
        ),
    ],
)
def test_gh_failing_to_connect_is_a_transient_forge_error(
    gh_server: FakeGh, gh_output: str
) -> None:
    gh_server.serve("", Resource(failure=("", gh_output)))
    client = github.GitHubForge(github.repository_id("example/agent-coordination"))

    with pytest.raises(forge.ForgeTransientError) as excinfo:
        client.allowed_merge_methods()

    assert str(excinfo.value) == gh_output
