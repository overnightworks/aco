"""Land entry and readiness through a real GitHub checkout, before any claim exists."""

from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from cli_fixtures import CliRun, run_cli, track_board_config
from github_fixtures import (
    MERGE_COMMIT_SHA,
    FakeForge,
    LandingWorld,
    assert_github_world,
    landing_pull_request,
    landing_readiness,
    landing_world,
    serve_forge,
)
from landing_refusals import ParserExit, RefusalLength, refusal_observations
from store_fixtures import publish_claims_from_a_second_clone

from aco import cli, cmd_land, forge, protocol

HEAD_REQUIRED = "aco land needs --head <sha>, the head the reviewers saw: it merges only that state"
OVERRIDE = ("--coordinator-override",)
OVERRIDE_ROLE = "a coordinator override requires --role coordinator"


@dataclass(frozen=True)
class LandingCase:
    readiness: forge.LandingReadiness
    sentence: str
    arguments: tuple[str, ...] = ()
    head_omitted: bool = False
    state_ref: bool = False
    seeded_state: bool = True
    merged: bool = False
    body: str = "Work-Item: #72\n\nCloses #72"
    quality_config: str | None = None
    head_config: str | None = None
    default_branch: str = "main"
    default_branch_error: forge.ForgeError | None = None
    quality_config_error: forge.ForgeError | None = None
    length: RefusalLength = RefusalLength.UNCHECKED
    requests: int | None = None
    requests_positive: bool = False
    quality_reads: tuple[str, ...] | None = None
    parser_exit: bool = False
    usage_prefix: str = "usage: aco land "
    later_readiness: tuple[forge.LandingReadiness, ...] = ()
    expected_pauses: tuple[float, ...] = ()


@dataclass
class LandingScenario(LandingWorld):
    case: LandingCase
    pauses: list[float] = field(default_factory=list)


@pytest.fixture
def world(
    request: pytest.FixtureRequest,
    github_clone: Path,
    bare_remote: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> LandingScenario:
    case: LandingCase = request.param
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("GIT_DISCOVERY_ACROSS_FILESYSTEM", "1")
    assert_github_world(github_clone, bare_remote)
    state_tip = (
        publish_claims_from_a_second_clone(github_clone, bare_remote, ()).tip
        if case.seeded_state
        else None
    )
    if case.state_ref:
        track_board_config(github_clone, 'storage = "state-ref"\n')
    client = serve_forge(
        monkeypatch,
        FakeForge(
            landings={12: landing_pull_request(body=case.body, merged=case.merged)},
            readiness_by_number={12: case.readiness},
            later_readiness_by_number={12: case.later_readiness},
            quality_config=case.quality_config,
            quality_config_at_other_refs=case.head_config,
            default_branch_name=case.default_branch,
            default_branch_error=case.default_branch_error,
            quality_config_error=case.quality_config_error,
        ),
    )
    shared = landing_world(github_clone, bare_remote, client, remote_tip=state_tip)
    unchanged = shared.unchanged
    result = LandingScenario(github_clone, bare_remote, client, unchanged, case)
    monkeypatch.setattr(cmd_land, "pause_between_reads", result.pauses.append)
    return result


def land(world: LandingScenario, capsys: pytest.CaptureFixture[str]) -> CliRun:
    pinned = world.case.head_omitted or "--head" in world.case.arguments
    head = () if pinned else ("--head", MERGE_COMMIT_SHA)
    return run_cli(["land", "12", *head, *world.case.arguments], capsys)


class TestLandReadiness:
    @pytest.mark.parametrize(
        "world",
        [
            pytest.param(
                LandingCase(
                    replace(landing_readiness(checks=()), open=False),
                    "pull request #12 is not open; it cannot be landed",
                    length=RefusalLength.WITHIN_LIMIT,
                ),
                id="not-open",
            ),
            pytest.param(
                LandingCase(
                    replace(landing_readiness(), draft=True),
                    protocol.MISSING_STATE_REF,
                    seeded_state=False,
                ),
                id="a-missing-state-ref-refuses-before-the-draft",
            ),
            pytest.param(
                LandingCase(
                    replace(landing_readiness(mergeable_state="dirty", checks=()), draft=True),
                    "pull request #12 is a draft; mark it ready with gh pr ready 12",
                ),
                id="draft-before-mergeable",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="dirty", checks=()),
                    "pull request #12 is not mergeable (dirty)",
                    length=RefusalLength.WITHIN_LIMIT,
                ),
                id="not-mergeable-dirty",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=()),
                    "pull request #12 exposes no CI checks; cannot verify green CI",
                    length=RefusalLength.WITHIN_LIMIT,
                ),
                id="no-checks",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=(forge.CheckRun("build", None),)),
                    "pull request #12 has checks still running: build; wait for every check to "
                    "succeed",
                    length=RefusalLength.WITHIN_LIMIT,
                ),
                id="check-running",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=(forge.CheckRun("build", "failure"),)),
                    "pull request #12 has non-successful checks: build (failure); land only "
                    "after every check succeeds",
                    length=RefusalLength.WITHIN_LIMIT,
                ),
                id="check-failed",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        checks=tuple(forge.CheckRun(f"check-{index}", None) for index in range(5))
                    ),
                    "pull request #12 has checks still running: check-0, check-1, check-2, and "
                    "2 more; wait for every check to succeed",
                    length=RefusalLength.WITHIN_LIMIT,
                ),
                id="running-list-capped",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=(forge.CheckRun("x" * 300, None),)),
                    "pull request #12 has checks still running: "
                    + "x" * 39
                    + "…; wait for every check to succeed",
                    length=RefusalLength.WITHIN_LIMIT,
                ),
                id="running-name-truncated",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        checks=tuple(forge.CheckRun("x" * 300, None) for _ in range(5))
                    ),
                    "pull request #12 has checks still running: "
                    + ", ".join(["x" * 39 + "…"] * 3)
                    + ", and 2 more; wait for ev…",
                    length=RefusalLength.EXACTLY_LIMIT,
                ),
                id="running-many-long-names-bounded",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="behind"),
                    "pull request #12 is not mergeable (behind)",
                ),
                id="not-mergeable-behind",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=(forge.CheckRun("build\n\x1b[31m", None),)),
                    "pull request #12 has checks still running: build\\n\\x1b[31m; wait for "
                    "every check to succeed",
                ),
                id="running-name-display-controls",
            ),
            pytest.param(
                LandingCase(
                    replace(landing_readiness(mergeable_state="dirty"), open=False),
                    "pull request #12 is not open; it cannot be landed",
                ),
                id="not-open-and-dirty",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="dirty", checks=()),
                    "pull request #12 is not mergeable (dirty)",
                ),
                id="dirty-and-no-checks",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        checks=(forge.CheckRun("build", None), forge.CheckRun("lint", "failure"))
                    ),
                    "pull request #12 has checks still running: build; wait for every check to "
                    "succeed",
                ),
                id="running-and-failed",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="unknown"),
                    "pull request #12 is not mergeable (unknown)",
                    expected_pauses=(3.0,) * 10,
                ),
                id="unknown-for-good",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="unknown"),
                    "pull request #12 is not mergeable (dirty)",
                    later_readiness=(landing_readiness(mergeable_state="dirty"),),
                    expected_pauses=(3.0,),
                ),
                id="unknown-settles-to-dirty",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="unknown"),
                    "pull request #12 carries no `Work-Item:` or `No-Item:` line",
                    body="Advances #72",
                    later_readiness=(
                        landing_readiness(mergeable_state="unknown"),
                        landing_readiness(),
                    ),
                    expected_pauses=(3.0, 3.0),
                ),
                id="unknown-settles-to-clean",
            ),
            pytest.param(
                LandingCase(
                    replace(landing_readiness(mergeable_state="unknown"), open=False),
                    "pull request #12 is not open; it cannot be landed",
                ),
                id="not-open-is-judged-without-waiting",
            ),
        ],
        indirect=True,
    )
    def test_refusal(self, world: LandingScenario, capsys: pytest.CaptureFixture[str]) -> None:
        """Spec: LANDCMD-02, LANDCMD-74, LANDCMD-03, LANDCMD-04, LANDCMD-05, LANDCMD-06, LANDCMD-45.
        Exact refusal and no writes; GitHub's transient `unknown` is waited out first.
        """
        capsys.readouterr()
        observed, expected = refusal_observations(
            world,
            land(world, capsys),
            world.case.sentence,
            length=world.case.length,
        )
        assert observed == expected
        assert tuple(world.pauses) == world.case.expected_pauses


class TestSettledReadiness:
    @pytest.mark.parametrize(
        ("states", "settled_state", "pauses"),
        [
            pytest.param(("unknown", "unknown", "clean"), "clean", (3.0, 3.0), id="settles"),
            pytest.param(("dirty",), "dirty", (), id="dirty-needs-no-pause"),
            pytest.param(("clean",), "clean", (), id="clean-needs-no-pause"),
            pytest.param(("unknown",), "unknown", (3.0,) * 10, id="unknown-for-good"),
        ],
    )
    def test_waits_only_while_the_state_is_unknown(
        self, states: tuple[str, ...], settled_state: str, pauses: tuple[float, ...]
    ) -> None:
        readings = iter(states)
        last = states[-1]
        observed_pauses: list[float] = []

        def read() -> forge.LandingReadiness:
            return landing_readiness(mergeable_state=next(readings, last))

        settled = cmd_land.settled_readiness(read, observed_pauses.append)

        assert (settled.mergeable_state, tuple(observed_pauses)) == (settled_state, pauses)

    def test_judges_a_pull_request_that_is_not_open_without_waiting(self) -> None:
        closed = replace(landing_readiness(mergeable_state="unknown"), open=False)
        observed_pauses: list[float] = []

        settled = cmd_land.settled_readiness(lambda: closed, observed_pauses.append)

        assert (settled, observed_pauses) == (closed, [])


class TestLandQualityGate:
    gate_config = '[gate]\nmandatory_jobs = ["checks"]\n'

    @pytest.mark.parametrize(
        "world",
        [
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "pull request #12 has no quality / verdict check; main adopts the quality "
                    "gate (quality/config.toml)",
                    quality_config=gate_config,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="adopted-without-verdict",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=()),
                    "pull request #12 has no quality / verdict check; main adopts the quality "
                    "gate (quality/config.toml)",
                    quality_config=gate_config,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="adopted-without-any-check",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        checks=(forge.CheckRun("quality / verdict (push)", "success"),)
                    ),
                    "pull request #12 has no quality / verdict check; main adopts the quality "
                    "gate (quality/config.toml)",
                    quality_config=gate_config,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="adopted-with-a-differently-named-verdict",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="blocked", checks=()),
                    "pull request #12 has no quality / verdict check; main adopts the quality "
                    "gate (quality/config.toml)",
                    quality_config=gate_config,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="adopted-blocked-without-verdict",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        mergeable_state="blocked",
                        checks=(forge.CheckRun("quality / verdict", "success"),),
                    ),
                    "pull request #12 is not mergeable (blocked)",
                    quality_config=gate_config,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="adopted-blocked-with-verdict",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="blocked", checks=()),
                    "pull request #12 is not mergeable (blocked)",
                    quality_config=None,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="unadopted-blocked-without-verdict",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="blocked", checks=()),
                    "pull request #12 is not mergeable (blocked)",
                    quality_config='[[root.allow]]\nrule = "python-print"\npath = "src/a.py"\n',
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="root-entries-only-is-unadopted",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="blocked", checks=()),
                    "pull request #12 is not mergeable (blocked)",
                    quality_config="",
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="empty-config-is-unadopted",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "pull request #12 has no quality / verdict check; main adopts the quality "
                    "gate (quality/config.toml)",
                    quality_config="gate = 1\n",
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="gate-key-of-scalar-value-adopts",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "pull request #12 has no quality / verdict check; main adopts the quality "
                    "gate (quality/config.toml)",
                    quality_config="[gate.loosened]\n",
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="gate-key-of-nested-table-adopts",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "pull request #12 was not merged: reading its landing preconditions failed "
                    "(quality/config.toml is not valid TOML: Invalid value (at end of document)); "
                    "re-run aco land 12 --head <sha>",
                    quality_config="gate =",
                    quality_reads=("main",),
                ),
                id="invalid-toml-config",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=(forge.CheckRun("build", None),)),
                    "pull request #12 has checks still running: build; wait for every check to "
                    "succeed",
                    quality_config=gate_config,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="running-defers",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=(forge.CheckRun("quality / verdict", "failure"),)),
                    "pull request #12 has non-successful checks: quality / verdict (failure); "
                    "land only after every check succeeds",
                    quality_config=None,
                    quality_reads=("main",),
                ),
                id="red-verdict-where-the-gate-is-not-adopted",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        checks=(
                            forge.CheckRun("build", "failure"),
                            forge.CheckRun("quality / verdict", "failure"),
                        )
                    ),
                    "pull request #12 has non-successful checks: build (failure); "
                    "land only after every check succeeds",
                    quality_config=gate_config,
                    quality_reads=("main",),
                ),
                id="red-verdict-beside-another-red-check",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        checks=(
                            forge.CheckRun("quality / verdict", "success"),
                            forge.CheckRun("quality / sonar", "failure"),
                        )
                    ),
                    "pull request #12 has non-successful checks: quality / sonar (failure); "
                    "land only after every check succeeds",
                    quality_config=gate_config,
                    quality_reads=("main",),
                ),
                id="red-sonar-alone-is-not-the-door",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        checks=(
                            forge.CheckRun("quality / verdict", "failure"),
                            forge.CheckRun("build", None),
                        )
                    ),
                    "pull request #12 has checks still running: build; wait for every check to "
                    "succeed",
                    quality_config=gate_config,
                    quality_reads=("main",),
                ),
                id="red-verdict-beside-a-running-check",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        mergeable_state="blocked",
                        checks=(forge.CheckRun("quality / verdict", "success"),),
                    ),
                    "pull request #12 is not mergeable (blocked)",
                    quality_config=gate_config,
                    quality_reads=("main",),
                ),
                id="blocked-with-every-check-green-is-not-the-door",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        mergeable_state="dirty",
                        checks=(forge.CheckRun("quality / verdict", "failure"),),
                    ),
                    "pull request #12 is not mergeable (dirty)",
                    quality_config=gate_config,
                    quality_reads=("main",),
                ),
                id="the-door-accepts-no-state-but-clean-or-blocked",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(
                        mergeable_state="blocked",
                        checks=(
                            forge.CheckRun("quality / verdict", "failure"),
                            forge.CheckRun("quality / sonar", "failure"),
                        ),
                    ),
                    "pull request #12 carries no `Work-Item:` or `No-Item:` line",
                    quality_config=gate_config,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="the-door-path-goes-on-to-classification",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(checks=(forge.CheckRun("quality / verdict", "success"),)),
                    "pull request #12 carries no `Work-Item:` or `No-Item:` line",
                    quality_config=gate_config,
                    quality_reads=("main",),
                    body="Advances #72",
                ),
                id="verdict-passes-to-classification",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "pull request #12 has no quality / verdict check; " + "b" * 143 + "…",
                    quality_config=gate_config,
                    default_branch="b" * 255,
                    length=RefusalLength.EXACTLY_LIMIT,
                    quality_reads=("b" * 255,),
                ),
                id="long-default-branch-name",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="blocked", checks=()),
                    "pull request #12 has no quality / verdict check; main adopts the quality "
                    "gate (quality/config.toml)",
                    quality_config=gate_config,
                    head_config=None,
                    quality_reads=("main",),
                ),
                id="head-deleting-the-config",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(mergeable_state="blocked", checks=()),
                    "pull request #12 is not mergeable (blocked)",
                    quality_config=None,
                    head_config=gate_config,
                    quality_reads=("main",),
                ),
                id="adoption-pull-request-adding-the-config",
            ),
            pytest.param(
                LandingCase(
                    replace(landing_readiness(checks=()), open=False),
                    "pull request #12 is not open; it cannot be landed",
                    quality_config=gate_config,
                    quality_reads=(),
                ),
                id="closed-reads-nothing",
            ),
            pytest.param(
                LandingCase(
                    replace(landing_readiness(checks=()), open=False),
                    "pull request #12 is not open; it cannot be landed",
                    default_branch_error=forge.ForgeError("GitHub returned HTTP 500"),
                    quality_reads=(),
                ),
                id="closed-default-branch-unreadable",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "pull request #12 was not merged: reading its landing preconditions failed "
                    "(GitHub returned HTTP 500); re-run aco land 12 --head <sha>",
                    quality_config_error=forge.ForgeError("GitHub returned HTTP 500"),
                    quality_reads=("main",),
                ),
                id="config-unreadable",
            ),
        ],
        indirect=True,
    )
    def test_refusal(self, world: LandingScenario, capsys: pytest.CaptureFixture[str]) -> None:
        """Spec: LANDCMD-02, LANDCMD-43, LANDCMD-46 -- exact refusal and no writes."""
        capsys.readouterr()
        observed, expected = refusal_observations(
            world,
            land(world, capsys),
            world.case.sentence,
            length=world.case.length,
        )
        observed["quality reads"] = tuple(world.forge.quality_config_reads)
        expected["quality reads"] = world.case.quality_reads
        assert observed == expected


class TestLandEntry:
    @pytest.mark.parametrize(
        "world",
        [
            *(
                pytest.param(
                    LandingCase(
                        landing_readiness(),
                        sentence,
                        arguments=arguments,
                        head_omitted=head_omitted,
                        merged=merged,
                        requests=0,
                    ),
                    id=("rerun-" if merged else "") + name,
                )
                for merged in (False, True)
                for name, sentence, arguments, head_omitted in (
                    ("head-omitted", HEAD_REQUIRED, (), True),
                    ("override-omitted-role", OVERRIDE_ROLE, OVERRIDE, False),
                    ("override-wrong-role", OVERRIDE_ROLE, (*OVERRIDE, "--role", "builder"), False),
                )
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "aco land is a github command; storage = state-ref has no pull requests to "
                    "land",
                    state_ref=True,
                    requests=0,
                ),
                id="state-ref",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "pull request #12 head is "
                    + MERGE_COMMIT_SHA
                    + ", not the reviewed 0000000; review the new head before landing",
                    arguments=("--head", "0000000"),
                    requests_positive=True,
                ),
                id="moved-head",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "pull request #12 head is "
                    + MERGE_COMMIT_SHA
                    + ", not the reviewed d4e5f6a; review the new head before landing",
                    arguments=("--head", "d4e5f6a"),
                ),
                id="reviewed-inside-but-not-a-prefix",
            ),
            pytest.param(
                LandingCase(
                    replace(landing_readiness(checks=()), open=False),
                    "pull request #12 head is "
                    + MERGE_COMMIT_SHA
                    + ", not the reviewed 0000000; review the new head before landing",
                    arguments=("--head", "0000000"),
                ),
                id="moved-head-and-not-open",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "aco land is a github command; storage = state-ref has no pull requests to "
                    "land",
                    state_ref=True,
                    arguments=("--coordinator-override",),
                    requests=0,
                ),
                id="state-ref-and-override",
            ),
            pytest.param(
                LandingCase(
                    landing_readiness(),
                    "a coordinator override requires --role coordinator",
                    arguments=("--coordinator-override", "--head", "0000000"),
                    requests=0,
                ),
                id="override-and-moved-head",
            ),
        ],
        indirect=True,
    )
    def test_refusal(self, world: LandingScenario, capsys: pytest.CaptureFixture[str]) -> None:
        """Spec: LANDCMD-01, LANDCMD-19, LANDCMD-31 -- exact refusal and no writes."""
        capsys.readouterr()
        observed, expected = refusal_observations(
            world,
            land(world, capsys),
            world.case.sentence,
            length=world.case.length,
        )
        if world.case.requests is not None:
            observed["requests"] = world.forge.requests
            expected["requests"] = world.case.requests
        if world.case.requests_positive:
            observed["requests-positive"] = world.forge.requests > 0
            expected["requests-positive"] = True
        assert observed == expected


@pytest.mark.parametrize(
    "world",
    [
        pytest.param(
            LandingCase(
                landing_readiness(),
                "--head must be 7 to 40 hex digits",
                arguments=("--head", "main"),
            ),
            id="head-not-hex",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "--head must be 7 to 40 hex digits",
                arguments=("--head", "a1b2c3"),
            ),
            id="head-shorter-than-7",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "--head must be 7 to 40 hex digits",
                arguments=("--head", MERGE_COMMIT_SHA + "0"),
            ),
            id="head-longer-than-40",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "--head must be 7 to 40 hex digits",
                arguments=("--head", "main"),
                state_ref=True,
            ),
            id="head-state-ref-pin",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "--head must be 7 to 40 hex digits",
                arguments=("--head", "main"),
                merged=True,
            ),
            id="head-on-a-rerun",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "aco land: error: argument pull_request: 0 is not a positive number",
                arguments=("0",),
                merged=True,
                parser_exit=True,
            ),
            id="number-zero",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "aco land: error: argument pull_request: -1 is not a positive number",
                arguments=("-1",),
                merged=True,
                parser_exit=True,
            ),
            id="number-negative",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "aco land: error: argument pull_request: invalid int value: 'abc'",
                arguments=("abc",),
                merged=True,
                parser_exit=True,
            ),
            id="number-text",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "aco land: error: argument pull_request: invalid int value: '1.5'",
                arguments=("1.5",),
                merged=True,
                parser_exit=True,
            ),
            id="number-fraction",
        ),
        pytest.param(
            LandingCase(
                landing_readiness(),
                "aco: error: unrecognized arguments: --json",
                arguments=("12", "--json"),
                parser_exit=True,
                usage_prefix="usage: aco ",
            ),
            id="no-json-flag",
        ),
    ],
    indirect=True,
)
def test_parser_refusal(
    world: LandingScenario, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec: LANDCMD-33, LANDCMD-44 -- parser refusal, no command entry or forge request."""

    def forbidden(*_args: object, **_kwargs: object) -> int:
        pytest.fail("land command dispatched despite parser refusal")

    monkeypatch.setitem(cli._COMMANDS, "land", replace(cli._COMMANDS["land"], run=forbidden))
    arguments = (
        ["land", *world.case.arguments]
        if world.case.parser_exit
        else ["land", "12", *world.case.arguments]
    )
    capsys.readouterr()
    exited = False
    try:
        status = cli.main(arguments)
    except SystemExit as error:
        status = error.code
        exited = True
    captured = capsys.readouterr()
    observed, expected = refusal_observations(
        world,
        CliRun(status, captured.out, captured.err),
        world.case.sentence,
        parser_exit=ParserExit(exited, world.case.usage_prefix) if world.case.parser_exit else None,
    )
    observed["requests"] = world.forge.requests
    expected["requests"] = 0
    assert observed == expected
