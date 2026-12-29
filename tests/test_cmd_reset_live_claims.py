"""Reset refuses live claims, touches nothing, and prints the release each claim needs."""

import re
import shlex
from pathlib import Path

import pytest
from board_fixtures import board_issue, complete_contract
from cli_fixtures import arguments_bash_hands_aco, fresh_observation, real_git, run_cli
from github_fixtures import FakeForge, serve_forge
from store_fixtures import claim_intent, lineage_observation, state_ref_tip

from aco import agent_identity, forge, protocol, store

pytestmark = pytest.mark.integration


CLAIMS = (
    (protocol.IssueIdentity(42), "Codex Sol", "codex/issue-42-reset", "claim-42"),
    (protocol.IssueIdentity(43), "Grok Ada", "codex/issue-43-reset", "claim-43"),
    (protocol.LaneIdentity(), "Grok Ada", "fix/reset-docs", "claim-lane"),
)
RELEASES = (
    "aco release 42 --branch codex/issue-42-reset --abandoned <reason>",
    "aco release 43 --branch codex/issue-43-reset --abandoned <reason>",
    "aco release --branch fix/reset-docs --abandoned <reason>",
)
HANDOVERS = (
    "aco handover 42 --from 'Codex Sol' --reason <text> && ",
    "aco handover 43 --from 'Grok Ada' --reason <text> && ",
    "aco handover --branch 'fix/reset-docs' --from 'Grok Ada' --reason <text> && ",
)


def _serve_the_claimed_items(monkeypatch: pytest.MonkeyPatch) -> None:
    contract = complete_contract("Build it.")
    numbers = (42, 43)
    serve_forge(
        monkeypatch,
        FakeForge(
            board_issues=tuple(board_issue(number, "Reset", contract) for number in numbers),
            issue_references={
                number: forge.ItemReference(forge.ItemState.OPEN, "Reset", contract)
                for number in numbers
            },
        ),
    )


def _claim_every_holder(clone: Path) -> None:
    for identity, agent, branch, claim_id in CLAIMS:
        store.commit_transition(
            observed=fresh_observation(clone, "origin"),
            subject=store.TransitionSubject("claim reset example"),
            intent=claim_intent(
                identity=identity,
                agent=agent,
                branch=branch,
                claim_id=claim_id,
                operation_id=f"op-{claim_id}",
            ),
        )


def _run_the_printed_advice(
    printed: list[str], clone: Path, capsys: pytest.CaptureFixture[str]
) -> list[tuple[int, list[str], int | str | None]]:
    """Each printed command's shell status, argv head and exit status, `&&` step by step."""
    results: list[tuple[int, list[str], int | str | None]] = []
    for command in printed:
        for step in command.split(" && "):
            filled = step.replace("<reason>", shlex.quote("a stuck state ref")).replace(
                "<text>", shlex.quote("restart order")
            )
            shell_status, arguments = arguments_bash_hands_aco(filled, clone.parent)
            ran = run_cli(arguments, capsys) if arguments else None
            results.append((shell_status, arguments[:1], ran.status if ran else None))
    return results


def _the_refusal(identity_lead: str, handovers: tuple[str, str, str]) -> str:
    releases = [
        f"{handover}{release}" for handover, release in zip(handovers, RELEASES, strict=True)
    ]
    return (
        f"ERROR: {identity_lead}refs/aco/state holds 3 live claim(s); release them first, "
        "or reset after they are gone: "
        "issue #42 by Codex Sol (builder) branch=codex/issue-42-reset claim=claim-42, "
        f"release: {releases[0]}; "
        "issue #43 by Grok Ada (builder) branch=codex/issue-43-reset claim=claim-43, "
        f"release: {releases[1]}; "
        "lane fix/reset-docs by Grok Ada (builder) branch=fix/reset-docs claim=claim-lane, "
        f"release: {releases[2]}\n"
    )


@pytest.mark.parametrize(
    "mode, identified",
    [
        pytest.param([], True, id="dry-run"),
        pytest.param(["--confirm"], True, id="confirm"),
        pytest.param(["--confirm", "--force-unreadable"], True, id="forced"),
        pytest.param([], False, id="no-identity"),
    ],
)
@pytest.mark.usefixtures("github_clone")
def test_reset_refuses_live_claims_and_touches_nothing(
    clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: list[str],
    identified: bool,
) -> None:
    """Spec: CAS-40, CAS-62, CAS-63, CAS-64, RESET-17 -- release every live claim first."""
    _serve_the_claimed_items(monkeypatch)
    store.bootstrap(worktree=clone, remote="origin")
    _claim_every_holder(clone)
    if identified:
        monkeypatch.setenv(agent_identity.ACO_AGENT_ENV, "Codex Sol")
        identity_lead, handovers = "", ("", HANDOVERS[1], HANDOVERS[2])
    else:
        monkeypatch.delenv(agent_identity.ACO_AGENT_ENV)
        order = agent_identity.IDENTITY_ENVIRONMENT_ORDER
        identity_lead = f"agent identity is required: set {order}; "
        handovers = HANDOVERS
    expected_advice_results = [
        (0, [command], 0)
        for handover in handovers
        for command in (("handover",) if handover else ()) + ("release",)
    ]
    tip = state_ref_tip(bare_remote)
    lineage_before = lineage_observation(clone)
    assert all(lineage_before)
    assert not store.local_state_ref_exists(clone)
    export_dir = clone.parent / "export"
    export_dir.mkdir()
    capsys.readouterr()

    result = run_cli(["reset", *mode, "--export-dir", str(export_dir)], capsys)
    untouched = (state_ref_tip(bare_remote), tuple(export_dir.iterdir()))
    local = store.local_state_ref_exists(clone)
    lineage = lineage_observation(clone)
    real_git(clone, "checkout", "-q", "--detach")
    if not identified:
        monkeypatch.setenv(agent_identity.ACO_AGENT_ENV, "Claude Fix")
    printed = re.findall(r", release: ([^;\n]+)", result.stderr)
    advice_results = _run_the_printed_advice(printed, clone, capsys)
    subsequent = run_cli(["reset"], capsys)

    assert (result.status, result.stdout, result.stderr) == (
        2,
        "",
        _the_refusal(identity_lead, handovers),
    )
    assert (untouched, local, lineage) == ((tip, ()), False, lineage_before)
    assert (advice_results, subsequent.status) == (expected_advice_results, 0)
