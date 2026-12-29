"""`aco rescope`'s own checkout resolution against real repositories: which
checkout a `--add`/`--drop` path locates, and the sentence each path or
checkout no claim can ever cover is refused with (`docs/specs/rescope.spec.md`).
Also owns the real-repository arrangements these tests build -- linked
worktrees, nested worktrees, and a canonical-remote repository."""

import json
import os
from collections.abc import Callable
from pathlib import Path

import pytest
from board_fixtures import (
    REPOSITORY,
    complete_contract,
    standing_active_claim,
    write_repository_config,
)
from cli_fixtures import (
    hub_canonical_worktree_file,
    init_bare_repository,
    real_git,
    recorded_head_read,
    set_agent_identity_env,
    store_must_not_be_read,
    stub_one_git_call,
)
from fixed_answers import FixedAnswer
from github_fixtures import FakeForge
from rescope_fixtures import rescope_json_refusal, rescope_refusal

from aco import agent_identity, body, checkout, forge, github, protocol, store
from aco import cli as issue_claim
from aco.board_config import CONFIG_PATH

pytestmark = pytest.mark.integration


def _real_repository_with_worktree(
    tmp_path: Path,
    *,
    slug: str = "issue-72-widget",
    board_config: str = "",
    trunk_files: tuple[str, ...] = (),
) -> tuple[Path, Path]:
    """A real repository (`main`, reused across worktrees) with one linked,
    isolated worktree on a feature branch -- the same `git worktree add`
    recipe `checkout.ISOLATED_WORKTREE_RECIPE` documents. `main` carries a
    real, tracked (`git add -f`) `.aco/board.toml` holding
    `board_config`, empty by default, beside the `trunk_files` it tracks: every worktree shares
    `main`'s history, so
    `path_is_tracked` reads a real "tracked" answer for it from any of them.
    `main` also carries a real, resolvable `origin/HEAD`: every
    worktree's own feature branch reads a real default-branch name through
    it, rather than refusing "default branch unknown" -- a repository with
    no recorded `origin/HEAD` at all is its own dedicated proof."""
    main = tmp_path / "repo"
    if not main.exists():
        main.mkdir()
        real_git(main, "init", "-q", "-b", "main")
        real_git(main, "config", "user.name", "Test")
        real_git(main, "config", "user.email", "test@example.com")
        (main / "README.md").write_text("hello\n")
        write_repository_config(main, board_config)
        for trunk_file in trunk_files:
            (main / trunk_file).parent.mkdir(parents=True, exist_ok=True)
            (main / trunk_file).write_text("tracked\n")
        real_git(main, "add", "-f", "README.md", CONFIG_PATH.as_posix(), *trunk_files)
        real_git(main, "commit", "-q", "-m", "initial")
        real_git(main, "remote", "add", "origin", "https://example.invalid/example/repo.git")
        real_git(main, "update-ref", "refs/remotes/origin/main", "HEAD")
        real_git(main, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    worktree = tmp_path / "repo-worktrees" / slug
    worktree.parent.mkdir(parents=True, exist_ok=True)
    real_git(main, "worktree", "add", "-q", str(worktree), "-b", f"codex/{slug}")
    (worktree / "src").mkdir()
    (worktree / "docs").mkdir()
    return main, worktree


def _real_repository_with_nested_worktree(
    tmp_path: Path, *, slug: str = "issue-1-x"
) -> tuple[Path, Path]:
    """A real repository (`outer`) with one linked worktree nested *inside*
    its own working tree (`outer/nested-worktrees/<slug>`), unlike
    `_real_repository_with_worktree`'s sibling layout: the nested root's
    own parent directory sits inside `outer`'s checkout, so `git -C parent`
    resolves to `outer` rather than to nothing -- the shape in which a
    parent-first lookup would let `outer`'s own checkout silently answer for
    a path that is itself a different, nested checkout's own root."""
    outer = tmp_path / "outer-repo"
    outer.mkdir()
    real_git(outer, "init", "-q", "-b", "main")
    real_git(outer, "config", "user.name", "Test")
    real_git(outer, "config", "user.email", "test@example.com")
    (outer / "README.md").write_text("hello\n")
    write_repository_config(outer)
    real_git(outer, "add", "-f", "README.md", CONFIG_PATH.as_posix())
    real_git(outer, "commit", "-q", "-m", "initial")
    real_git(outer, "remote", "add", "origin", "https://example.invalid/example/repo.git")
    real_git(outer, "update-ref", "refs/remotes/origin/main", "HEAD")
    real_git(outer, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    nested = outer / "nested-worktrees" / slug
    nested.parent.mkdir(parents=True, exist_ok=True)
    real_git(outer, "worktree", "add", "-q", str(nested), "-b", f"codex/{slug}")
    return outer, nested


def _checkout_root_reason(root: Path) -> str:
    return f"{root} is the checkout root itself"


def _hook_in_a_bare_repository(tmp_path: Path) -> Path:
    """The shape of a forge-free canonical remote (README, "A workflow
    without a forge"): a bare repository has no `.git` entry at all, yet a
    path into its hooks is a path in a repository."""
    served = tmp_path / "served.git"
    init_bare_repository(served)
    return served / "hooks" / "pre-receive"


def _path_below_a_file(_main: Path, worktree: Path) -> tuple[Path, str]:
    path = worktree / "README.md" / "x.py"
    return path, f"{path} cannot exist: {worktree / 'README.md'} is a file"


def _path_below_a_dangling_symlink(_main: Path, worktree: Path) -> tuple[Path, str]:
    link = worktree / "dangling"
    link.symlink_to(worktree.parent / "nowhere", target_is_directory=True)
    path = link / "deep" / "x.py"
    return path, f"{path} cannot exist: {link} is a dangling symlink"


def _the_checkout_root(_main: Path, worktree: Path) -> tuple[Path, str]:
    return worktree, _checkout_root_reason(worktree)


def _path_with_a_newline_in_its_name(_main: Path, worktree: Path) -> tuple[Path, str]:
    path = worktree / "a\nb"
    return path, f"--add path {str(path)!r} is outside the resolved checkout {worktree.resolve()}"


def _path_in_a_bare_repository(main: Path, _worktree: Path) -> tuple[Path, str]:
    hook = _hook_in_a_bare_repository(main.parent)
    return hook, f"not a checkout: {hook.parent.parent.resolve()} is a git directory"


def _path_in_a_checkouts_git_directory(main: Path, _worktree: Path) -> tuple[Path, str]:
    git_directory = main / ".git"
    return (
        git_directory / "info" / "x",
        f"not a checkout: {git_directory.resolve()} is a git directory",
    )


def _serve_item_72_body(monkeypatch: pytest.MonkeyPatch) -> FakeForge:
    """Issue #72's own body, with the `aco` block a rescope keeps in
    step with its claim, on a GitHub fake the checkout's
    canonical remote names -- so no rescope here ever reaches a real forge."""
    client = FakeForge()
    client.issue_references[72] = forge.ItemReference(
        forge.ItemState.OPEN, "Widget", complete_contract("Build it.")
    )
    monkeypatch.setattr(github, "GitHubForge", FixedAnswer(client))
    monkeypatch.setattr(checkout, "remote_url", FixedAnswer(f"https://github.com/{REPOSITORY}.git"))
    return client


def _serve_the_claim_on_the_widget_branch(monkeypatch: pytest.MonkeyPatch) -> protocol.ActiveClaim:
    """A live builder claim of `Codex Sol` on issue #72 scoping `src/widget.py`,
    served as the store's state; a commit applies its transition in memory."""
    claimed = standing_active_claim(
        "Codex Sol", scope=("src/widget.py",), branch="codex/issue-72-widget"
    )
    state = protocol.ClaimState(
        tip=protocol.ObjectId(claimed.base),
        claims={protocol.claim_key(claimed.identity, claimed.branch): claimed},
    )
    monkeypatch.setattr(store, "fetch_state", FixedAnswer(state))

    def commit_in_memory(
        *,
        observed: store.Observation,
        subject: store.TransitionSubject,
        intent: protocol.ClaimTransitionIntent,
    ) -> protocol.ClaimState:
        return protocol.apply(observed.state, intent)

    monkeypatch.setattr(store, "commit_transition", commit_in_memory)
    return claimed


def _isolate_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    set_agent_identity_env(monkeypatch, {agent_identity.ACO_AGENT_ENV: "Codex Sol"})


@pytest.mark.parametrize(
    "cwd_kind", ["claimed_worktree", "foreign_tmp_dir", "foreign_main_checkout"]
)
def test_rescope_succeeds_from_every_cwd_when_the_add_path_is_absolute(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    cwd_kind: str,
) -> None:
    """Spec: RESC-12, RESC-22. The same
    absolute `--add` path locates the claimed worktree's own checkout from
    the worktree itself, an unrelated tmp directory outside every
    repository, and the shared main checkout alike -- the one location
    signal a dispatcher in the head's own shared environment (editing a
    linked worktree through a subagent) can give without knowing its cwd.
    The item body's scope moves with the claim."""
    _isolate_home(monkeypatch, tmp_path)
    main, worktree = _real_repository_with_worktree(tmp_path)
    add = str(worktree / "docs" / "widget.md")
    if cwd_kind == "claimed_worktree":
        cwd = worktree
    elif cwd_kind == "foreign_main_checkout":
        cwd = main
    else:
        cwd = tmp_path / "elsewhere"
        cwd.mkdir()
    monkeypatch.chdir(cwd)
    client = _serve_item_72_body(monkeypatch)
    claimed = _serve_the_claim_on_the_widget_branch(monkeypatch)

    status = issue_claim.main(["rescope", "72", "--add", add])

    assert status == 0
    assert capsys.readouterr().out == f"RESCOPED issue #72: {claimed.claim_id}\n"
    assert body.parse_body(client.item_bodies[72]).scope == ("docs/widget.md", "src/widget.py")


def test_rescope_admits_a_file_in_a_directory_not_created_yet(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: RESC-18. `rescope --add` of a file whose directories
    do not exist yet resolves the worktree from their nearest existing
    ancestor, so the claim can grow before the file is written."""
    _isolate_home(monkeypatch, tmp_path)
    _main, worktree = _real_repository_with_worktree(tmp_path)
    new_file = worktree / "neu" / "tief" / "x.py"
    client = _serve_item_72_body(monkeypatch)
    claimed = _serve_the_claim_on_the_widget_branch(monkeypatch)

    status = issue_claim.main(["rescope", "72", "--add", str(new_file)])

    assert status == 0
    assert capsys.readouterr().out == f"RESCOPED issue #72: {claimed.claim_id}\n"
    assert body.parse_body(client.item_bodies[72]).scope == ("neu/tief/x.py", "src/widget.py")


def test_rescope_rejects_a_wide_scope_from_a_foreign_cwd_via_the_resolved_checkout(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: RESC-10. The width guard's own
    directory classifier (`checkout.scope_directories`) must read the
    resolved checkout's own directory, never the calling process's cwd. From
    a foreign cwd -- which has no `docs` directory at all, and is not even a
    git checkout -- an absolute `--add` naming the claimed worktree's own
    `docs` directory still trips the same `--whole` refusal it would from
    inside that worktree, because `docs` is classified against the worktree
    via `-C`, not against the foreign cwd."""
    _isolate_home(monkeypatch, tmp_path)
    _main, worktree = _real_repository_with_worktree(tmp_path)
    foreign_cwd = tmp_path / "elsewhere"
    foreign_cwd.mkdir()
    monkeypatch.chdir(foreign_cwd)
    _serve_item_72_body(monkeypatch)
    _serve_the_claim_on_the_widget_branch(monkeypatch)

    status = issue_claim.main(["rescope", "72", "--add", str(worktree / "docs")])

    assert status == 2
    err = capsys.readouterr().err
    assert "scope is wide" in err
    assert "--whole" in err


def _rescope_args_mixed_absolute_and_relative(tmp_path: Path) -> list[str]:
    _main, worktree = _real_repository_with_worktree(tmp_path)
    return [
        "rescope",
        "72",
        "--add",
        str(worktree / "docs" / "widget.md"),
        "--drop",
        "src/widget.py",
    ]


def _rescope_args_add_path_outside_the_first_paths_checkout(tmp_path: Path) -> list[str]:
    _main, worktree = _real_repository_with_worktree(tmp_path)
    _main2, other_worktree = _real_repository_with_worktree(tmp_path, slug="issue-90-other")
    return [
        "rescope",
        "72",
        "--add",
        str(worktree / "docs" / "widget.md"),
        "--add",
        str(other_worktree / "src" / "other.py"),
    ]


def _rescope_args_add_path_outside_any_repository(tmp_path: Path) -> list[str]:
    outside = tmp_path / "outside"
    outside.mkdir()
    return ["rescope", "72", "--add", str(outside / "file.py")]


def _rescope_args_add_path_in_a_new_directory_outside_any_repository(
    tmp_path: Path,
) -> list[str]:
    return ["rescope", "72", "--add", str(tmp_path / "outside" / "neu" / "x.py")]


def _rescope_args_add_dotdot_path_through_a_missing_directory_out_of_the_worktree(
    tmp_path: Path,
) -> list[str]:
    _main, worktree = _real_repository_with_worktree(tmp_path)
    escape_to_outside = os.path.relpath(tmp_path / "outside", worktree)
    return ["rescope", "72", "--add", f"{worktree}/missing/../{escape_to_outside}/new/q.py"]


def _rescope_args_add_path_in_an_unborn_checkout(tmp_path: Path) -> list[str]:
    unborn = tmp_path / "unborn"
    unborn.mkdir()
    real_git(unborn, "init", "-q", "-b", "codex/issue-72-widget")
    return ["rescope", "72", "--add", str(unborn / "widget.py")]


@pytest.mark.parametrize(
    ("build_args", "expected_error_fragment"),
    [
        (
            _rescope_args_add_path_outside_the_first_paths_checkout,
            "is outside the resolved checkout",
        ),
        (_rescope_args_add_path_outside_any_repository, "not in a repository"),
        (
            _rescope_args_add_path_in_a_new_directory_outside_any_repository,
            "not in a repository",
        ),
        (
            _rescope_args_add_dotdot_path_through_a_missing_directory_out_of_the_worktree,
            "not in a repository",
        ),
        (_rescope_args_add_path_in_an_unborn_checkout, "no commit on this branch"),
        (
            _rescope_args_mixed_absolute_and_relative,
            "--drop path 'src/widget.py' is relative and {tmp_path} is not in a repository; "
            "pass it as an absolute path",
        ),
    ],
    ids=[
        "second-add-path-outside-checkout",
        "outside-any-repository",
        "new-directory-outside-any-repository",
        "dotdot-through-missing-directory-outside-any-repository",
        "checkout-has-no-commit",
        "mixed-absolute-and-relative",
    ],
)
def test_rescope_denies_before_touching_the_store(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    build_args: Callable[[Path], list[str]],
    expected_error_fragment: str,
) -> None:
    """Spec: RESC-01, RESC-05, RESC-26, RESC-28. `rescope`'s own
    checkout-resolution paths:
    a second `--add`/`--drop` path outside the first path's own checkout
    (`cmd_rescope._rescope_scope_entries`) refuses rather than silently
    mis-scoping; a location outside every repository, and a no-commit
    checkout (`cmd_rescope._rescope_checkout`); and a relative `--drop` entry
    beside an absolute `--add` that names a real checkout, run from a cwd
    outside every repository, which has no checkout to read it against --
    all refuse before the store is ever touched."""
    _isolate_home(monkeypatch, tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(store, "fetch_state", store_must_not_be_read)
    args = build_args(tmp_path)

    status = issue_claim.main(args)

    assert status == 2
    assert expected_error_fragment.format(tmp_path=tmp_path) in capsys.readouterr().err


def test_rescope_json_reports_a_dotdot_path_through_a_missing_directory_as_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: RESC-17. A `..` path that leaves the worktree through a missing
    directory is an unresolved checkout, so `--json` reports `unavailable`
    with the sentence stderr printed."""
    _isolate_home(monkeypatch, tmp_path)
    args = _rescope_args_add_dotdot_path_through_a_missing_directory_out_of_the_worktree(tmp_path)

    status = issue_claim.main([*args, "--json"])

    captured = capsys.readouterr()
    refusal = json.loads(captured.out)
    assert status == 2
    assert (refusal["ok"], refusal["reason"]) == (False, "unavailable")
    assert "not in a repository" in refusal["message"]
    assert captured.err == f"ERROR: {refusal['message']}\n"


@pytest.mark.parametrize(
    ("build_case", "reason"),
    [
        pytest.param(_path_below_a_file, "invalid_usage", id="below-a-file"),
        pytest.param(
            _path_below_a_dangling_symlink, "invalid_usage", id="below-a-dangling-symlink"
        ),
        pytest.param(_the_checkout_root, "invalid_usage", id="checkout-root"),
        pytest.param(_path_with_a_newline_in_its_name, "invalid_usage", id="newline-in-name"),
        pytest.param(_path_in_a_bare_repository, "unavailable", id="bare-repository"),
        pytest.param(_path_in_a_checkouts_git_directory, "unavailable", id="dot-git"),
    ],
)
@pytest.mark.parametrize("output_mode", ["text", "json"])
def test_rescope_refuses_a_path_no_claim_can_cover_with_one_sentence_and_its_json_reason(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    build_case: Callable[[Path, Path], tuple[Path, str]],
    reason: str,
    output_mode: str,
) -> None:
    """Spec: RESC-15, RESC-17, RESC-19, RESC-31. A path below a file or a
    dangling symlink, the checkout root itself, and a path no scope entry can
    spell (a newline in its name) are refused as a malformed `--add`; a path
    inside a git directory as an unresolved checkout -- each with one
    sentence before the store is read, in text and under `--json`."""
    _isolate_home(monkeypatch, tmp_path)
    main, worktree = _real_repository_with_worktree(tmp_path)
    path, sentence = build_case(main, worktree)
    monkeypatch.setattr(store, "fetch_state", store_must_not_be_read)

    if output_mode == "text":
        assert rescope_refusal(capsys, path) == (2, sentence)
    else:
        assert rescope_json_refusal(capsys, path) == (2, reason, sentence, f"ERROR: {sentence}\n")


_ROOT_FORMS: list[Callable[[Path], Path]] = [
    lambda root: root,
    lambda root: root / ".." / root.name,
    lambda root: root / ".",
]


@pytest.mark.parametrize(
    "root_form",
    _ROOT_FORMS,
    ids=["exact", "dot-dot", "dot"],
)
def test_rescope_judges_a_nested_checkouts_root_by_that_checkout(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    root_form: Callable[[Path], Path],
) -> None:
    """Spec: RESC-30. A linked worktree whose own root's *parent* directory
    sits inside another, outer git checkout is judged by its own checkout,
    resolved from the root itself before the outer checkout's parent-first
    lookup gets a say -- so adding it names that root rather than the outer
    checkout's scope judging it -- also for a lexically equivalent but
    unnormalized spelling of the same root."""
    _isolate_home(monkeypatch, tmp_path)
    outer, nested = _real_repository_with_nested_worktree(tmp_path)
    monkeypatch.chdir(outer)
    monkeypatch.setattr(store, "fetch_state", store_must_not_be_read)

    assert rescope_refusal(capsys, root_form(nested)) == (2, _checkout_root_reason(nested))
    assert rescope_json_refusal(capsys, root_form(nested))[:3] == (
        2,
        "invalid_usage",
        _checkout_root_reason(nested),
    )


@pytest.mark.usefixtures("isolated_global_git_config")
@pytest.mark.parametrize(
    ("canonical_head", "branch", "sentence"),
    [
        pytest.param(
            "trunk",
            "trunk",
            "build claims require an isolated non-main worktree branch; "
            "run this command from this claim's own worktree, not the primary checkout",
            id="rescope-hub-default",
        ),
        pytest.param(
            None,
            "codex/issue-72-widget",
            "default branch unknown; run git remote set-head hub --auto",
            id="rescope-hub-unrecorded",
        ),
    ],
)
def test_rescope_judges_the_canonical_remotes_recorded_default_branch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    canonical_head: str | None,
    branch: str,
    sentence: str,
) -> None:
    """Spec: RESC-04, RESC-20, RESC-29. With `hub` canonical and
    `origin/HEAD` naming `main`, a worktree on `hub`'s default branch is
    refused; without a recorded `hub/HEAD`, `rescope` refuses `default branch
    unknown` -- `origin/HEAD` never answers for `hub`."""
    _isolate_home(monkeypatch, tmp_path)
    path = hub_canonical_worktree_file(
        tmp_path, canonical="hub", canonical_head=canonical_head, branch=branch
    )
    monkeypatch.setattr(store, "fetch_state", store_must_not_be_read)

    assert rescope_refusal(capsys, path) == (2, sentence)


_UNCONFIGURED_UPSTREAM = "cannot determine the trunk: canonical remote 'upstream' is not configured"


@pytest.mark.usefixtures("isolated_global_git_config")
@pytest.mark.parametrize(
    "canonical_head",
    [
        pytest.param(None, id="rescope-canonical-remote-not-configured"),
        pytest.param("trunk", id="rescope-unconfigured-remote-left-a-recorded-head"),
    ],
)
def test_rescope_names_a_canonical_remote_the_clone_never_configured(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    canonical_head: str | None,
) -> None:
    """Spec: RESC-21. A canonical remote the clone never added is named in
    every command's own sentence, even where a `HEAD` it left behind still
    resolves."""
    _isolate_home(monkeypatch, tmp_path)
    path = hub_canonical_worktree_file(
        tmp_path,
        canonical="upstream",
        canonical_head=canonical_head,
        branch="codex/issue-72-widget",
    )
    monkeypatch.setattr(store, "fetch_state", store_must_not_be_read)

    assert rescope_refusal(capsys, path) == (2, _UNCONFIGURED_UPSTREAM)


@pytest.mark.usefixtures("isolated_global_git_config")
def test_rescope_names_a_canonical_remote_that_has_config_lines_but_no_url(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spec: RESC-21. A
    `remote.upstream.fetch` line without a URL, beside a `HEAD` the remote
    left behind, is still no configured canonical remote -- `rescope` names
    it rather than judging its branch."""
    _isolate_home(monkeypatch, tmp_path)
    path = hub_canonical_worktree_file(
        tmp_path, canonical="upstream", canonical_head="trunk", branch="codex/issue-72-widget"
    )
    real_git(
        path.parent, "config", "remote.upstream.fetch", "+refs/heads/*:refs/remotes/upstream/*"
    )
    monkeypatch.setattr(store, "fetch_state", store_must_not_be_read)

    assert rescope_refusal(capsys, path) == (2, _UNCONFIGURED_UPSTREAM)


@pytest.mark.usefixtures("isolated_global_git_config")
@pytest.mark.parametrize(
    "failing_read",
    [
        pytest.param(list(recorded_head_read("hub")), id="remote-head"),
        pytest.param(["rev-parse", "--verify", "--quiet", "HEAD"], id="commit"),
    ],
)
def test_rescope_refuses_with_gits_text_when_a_checkout_read_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    failing_read: list[str],
) -> None:
    """Spec: RESC-17. A git failure reading the canonical remote's `HEAD` or
    the checkout's commit, run against a real worktree, is neither a remote
    that recorded none nor a branch with no commit: it refuses with git's own
    text."""
    _isolate_home(monkeypatch, tmp_path)
    path = hub_canonical_worktree_file(
        tmp_path, canonical="hub", canonical_head="trunk", branch="codex/issue-72-widget"
    )
    monkeypatch.setattr(store, "fetch_state", store_must_not_be_read)
    stub_one_git_call(monkeypatch, failing_read, exit_status=128, stderr="fatal: broken")

    assert rescope_refusal(capsys, path) == (2, "fatal: broken")


@pytest.mark.usefixtures("isolated_global_git_config")
@pytest.mark.parametrize("variable", checkout.REPOSITORY_SELECTING_ENVIRONMENT_VARIABLES)
@pytest.mark.parametrize("value", ["", "{nowhere}"], ids=["empty", "set"])
def test_rescope_never_reads_a_git_failure_as_outside_while_the_environment_selects_a_repository(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    variable: str,
    value: str,
) -> None:
    """Spec: RESC-32. While `GIT_DIR`, `GIT_COMMON_DIR` or
    `GIT_OBJECT_DIRECTORY` is present, even empty, a failed git read in a
    directory outside every repository refuses with git's own text, never
    `not in a repository`."""
    _isolate_home(monkeypatch, tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setenv(variable, value.format(nowhere=tmp_path / "nowhere"))

    status, reason, message, _stderr = rescope_json_refusal(capsys, outside / "x.py")

    assert (status, reason) == (2, "unavailable")
    assert checkout.NOT_IN_A_REPOSITORY_REASON not in message
